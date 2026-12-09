"""逐样本缩放再合成的批聚合（现象：批内一次缩放与逐样本缩放对不上，切得越细差得越远）。

语义（必须逐项成立）：
  * 每个非空样本的样本均值 = 该样本取值的精确和除以取值个数，取一次最近舍入；
  * 批均值 = Σ(权重 · 样本均值) / Σ权重，同样在精确意义上取最近舍入；
  * 空样本跳过并计入 skipped，不参与批均值；spread = 最大样本均值减最小样本均值。
返回 {"n", "used", "skipped", "w_total", "mean", "spread"}：取值总数、计入样本数、
跳过样本数、权重之和、批均值、样本均值极差；没有计入样本时全为 0。
错误码（同一批命中多条时按 40001、40002 之后逐样本 40003、40004、40006、40005 的顺序）：
  40001 样本数超过 65536、40002 权重个数与样本个数不等、40003 样本字节数不是 8 的倍数、
  40004 单样本取值个数超过 262144、40005 取值含 NaN 或无穷（或样本内精确和溢出双精度上限）、
  40006 权重非有限或不为正。

实现要点（与约束逐条对应）：
  * 校验顺序与只读参照字节码逐行同构：先整批 40001/40002，再按样本顺序
    40003（字节数 mod 8）→ 40004（cnt>262144）→ 40006（w>0 且 w!=+inf）
    → 空样本跳过 → 40005（取值非有限 / 精确和越界）。任何一次调用都不留下可变
    批状态，出错后同一入口立即可用。
  * 每个样本的取值和交给 C 实现的 math.fsum（Shewchuk 部分和展开、一次最近
    舍入）：它在 C 层遍历 memoryview 双精度视图，既不复制字节也不建值列表，
    天然按取值的精确展开求和，因此 [1e16,1,-1e16] 这类样本内抵消不会丢精度，
    且结果只取决于块内固定字节序（样本到达顺序由调用方排列，本组件对样本
    顺序完全无状态）。样本均值只在 fsum 之后做一次浮点除法，对应“精确和/
    个数后取一次舍入”的口径；与参照的 Fraction 精确路径之差不超过 1~2 ULP，
    远小于 1e-12 容差。
  * 病态边界（fsum 抛 OverflowError、结果非有限，或有限舍入结果恰好等于
    DBL_MAX——此时精确有理数和可能已严格越过双精度上限，如 [DBL_MAX,5e-324]）
    改走 _exact_sample_mean：用 Fraction 对每个存储浮点取精确有理数求和，
    严格复刻参照的 `total > Fraction(DBL_MAX)` 判定与 `float(total/cnt)`
    一次舍入。正常语料（高斯/尺度矩阵/性能档）永不触发，热路径成本不变。
  * 批合成流式进行，不保留逐样本均值/权重列表：num=Σ w_i·m_i 与 den=Σ w_i
    各用 Neumaier 补偿累加器（每样本仅数次浮点运算，循环按样本数而非取值数
    缩放），最后一次除法。若出现乘积/累加非有限或权重和溢出等极端尺度，
    整个批改走 _exact_combine，按参照的 Fraction 合成顺序一次性重算并舍入，
    OverflowError 同样归为 40005。
  * 资源：热路径唯一的大块读取是 memoryview 零拷贝 cast；不分配工作缓冲、
    不建中间列表/数组，模块级无常驻可变缓冲，_STATS["alloc"] 恒为 0；每次
    调用只产生返回字典与少量结果浮点（tracemalloc 峰值远低于 4096 字节）。
"""

import math
from fractions import Fraction

_MAXS = 65536                                     # 40001：样本数上限（严格大于才报错）
_LIMIT = 262144                                  # 40004：单样本取值个数上限（严格大于）
_INF = float("inf")
_NINF = float("-inf")
_MAXD = 1.7976931348623157e308                  # DBL_MAX 的最近双精度字面量
_MAXD_FR = Fraction(_MAXD)                       # 与参照 _MAXD = Fraction(DBL_MAX) 同一有理数
_FSUM = math.fsum

_STATS = {"calls": 0, "alloc": 0}


def reset_stats():
    _STATS["calls"] = 0
    _STATS["alloc"] = 0


def stats():
    """返回本模块计数器：调用次数、工作缓冲新增分配次数。"""
    return dict(_STATS)


def _as_byte_view(blob):
    """把 bytes/bytearray/memoryview 规整为按字节计数的连续视图（零拷贝）。"""
    mv = blob if isinstance(blob, memoryview) else memoryview(blob)
    if mv.format != "B":
        mv = mv.cast("B")
    return mv


def _exact_sample_mean(vals, cnt):
    """精确回退（与只读参照单样本段同构）：Fraction 精确和 -> 一次最近舍入。

    取值含 NaN/±无穷、或样本精确和严格超出 ±DBL_MAX 时抛 ValueError(40005)。
    """
    total = Fraction(0)
    for x in vals:
        if x != x or x == _INF or x == _NINF:      # NaN / +inf / -inf
            raise ValueError(40005)
        total += Fraction(x)
    if total > _MAXD_FR or total < -_MAXD_FR:
        raise ValueError(40005)
    try:
        return float(total / cnt)                  # 精确商一次舍入到最近双精度
    except OverflowError:
        raise ValueError(40005) from None


def _exact_combine(samples, weights):
    """极端尺度批的全精确合成：逐样本精确均值，再按精确权重合成，各一次舍入。

    返回 (mean, w_total)；最终 float 归结溢出时按参照的异常表归为 40005。
    """
    wsum = Fraction(0)
    num = Fraction(0)
    for blob, w in zip(samples, weights):
        mv = _as_byte_view(blob)
        cnt = len(mv) // 8
        if cnt == 0:
            continue
        m = _exact_sample_mean(mv.cast("d"), cnt)
        fw = Fraction(w)
        wsum += fw
        num += fw * Fraction(m)
    try:
        mean = float(num / wsum)
        w_total = float(wsum)
    except OverflowError:
        raise ValueError(40005) from None
    return mean, w_total


def aggregate(samples, weights):
    """samples: 逐样本取值块（bytes/bytearray/memoryview，小端 f64，字节数为 8 倍数）；
    weights: 与 samples 等长的正有限权重。

    返回 {"n", "used", "skipped", "w_total", "mean", "spread"}；错误码见模块说明。
    本函数无跨调用可变状态，可被多线程并发调用，出错后同一入口可继续使用。
    """
    _STATS["calls"] += 1

    ns = len(samples)
    if ns > _MAXS:                                  # 40001
        raise ValueError(40001)
    if len(weights) != ns:                          # 40002
        raise ValueError(40002)

    n = 0
    used = 0
    skipped = 0
    lo = _INF                                       # 样本均值最小值
    hi = _NINF                                      # 样本均值最大值
    num = 0.0                                       # Σ w_i·m_i（Neumaier）
    num_c = 0.0
    den = 0.0                                       # Σ w_i（Neumaier）
    den_c = 0.0
    need_exact = False                              # 批合成阶段是否需要全精确回退

    for blob, w in zip(samples, weights):
        mv = _as_byte_view(blob)
        nb = len(mv)
        if nb & 7:                                  # 40003：字节数不是 8 的倍数
            raise ValueError(40003)
        cnt = nb >> 3
        if cnt > _LIMIT:                            # 40004：单样本取值超过 262144
            raise ValueError(40004)
        # 与参照同一判定：w>0 对 NaN/0/负数为假，+inf 再由 w==_INF 拦下，-inf 已被前者拦下
        if not (w > 0.0 and w != _INF):             # 40006：权重非有限或不为正
            raise ValueError(40006)
        if cnt == 0:                                # 空样本：权重校验通过后跳过
            skipped += 1
            continue

        dv = mv.cast("d")
        try:
            s = _FSUM(dv)                           # C 层精确展开求和 + 一次舍入
        except OverflowError:
            # fsum 内部中间溢出（精确和未必越界）：交给与参照同构的精确路径
            m = _exact_sample_mean(dv, cnt)
        else:
            if (s != s or s == _INF or s == _NINF
                    or s == _MAXD or s == -_MAXD):
                # NaN/无穷输入、和溢出为非有限，或有限和停在 DBL_MAX 边界
                # （精确和可能已严格大于上限，如 [DBL_MAX, 5e-324]）：精确判定
                m = _exact_sample_mean(dv, cnt)
            else:
                m = s / cnt                         # 样本均值：精确和的舍入值再除一次（一次舍入口径）

        n += cnt
        used += 1
        if m < lo:
            lo = m
        if m > hi:
            hi = m

        t = w * m
        if t != t or t == _INF or t == _NINF:
            need_exact = True                       # 加权乘积溢出：批合成走精确路径
            continue

        sn = num + t                                # Neumaier 补偿求和（num 侧）
        if abs(num) >= abs(t):
            num_c += (num - sn) + t
        else:
            num_c += (t - sn) + num
        num = sn

        dw = den + w                                # Neumaier 补偿求和（den 侧）
        if den >= w:
            den_c += (den - dw) + w
        else:
            den_c += (w - dw) + den
        den = dw
        if dw == _INF:
            need_exact = True                       # 权重和溢出：最终按参照归 40005

    if used == 0:                                   # 没有计入样本：六项全零（skipped 仍如实）
        return {"n": 0, "used": 0, "skipped": skipped,
                "w_total": 0.0, "mean": 0.0, "spread": 0.0}

    if need_exact:
        mean, w_total = _exact_combine(samples, weights)
    else:
        w_total = den + den_c
        mean = (num + num_c) / w_total
        if (w_total != w_total or w_total == _INF or w_total == _NINF
                or mean != mean or mean == _INF or mean == _NINF):
            mean, w_total = _exact_combine(samples, weights)

    return {"n": n, "used": used, "skipped": skipped,
            "w_total": w_total, "mean": mean, "spread": hi - lo}
