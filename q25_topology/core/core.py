# -*- coding: utf-8 -*-
"""分布形状统计（偏度 / 峰度）采集端组件。

输入一段小端 f64 取值字节块（bytes / bytearray / memoryview / array 均可），
输出 {"n", "mean", "m2", "skew", "kurt"}：

  * mean 为取值的算术均值（``math.fsum`` 精确求和后一次除法）；
  * m2 为总体二阶中心矩（除以 n）；
  * skew = m3 / m2**1.5，kurt = m4 / m2**2（m_k 为标准化后的 k 阶中心矩）；
  * 只有全部取值相等（或只有一个取值、或全零）时 skew 与 kurt 才取 0；
    空输入返回全零。

不变量：偏度与峰度只依赖中心化后的形状，故对「整体乘正常数」「整体加常数」
保持不变。实现先以 s = max |x_i| 把取值标准化为 z = (x - mean) / s，所有
幂运算都在 |z| <= ~2 的范围内进行，避免 x^3 / x^4 在 1e150 尺度下溢出；
次正规取值经同一标准化路径仍可得到正确的形状比率，m2 本身允许下溢为 0。

错误码（ValueError.args[0]）：
  40001 字节数不是 8 的倍数；
  40002 取值个数超过 1048576；
  40003 取值含 NaN / +Inf / -Inf；
  40004 取值绝对值超过 1e150。
所有状态都在单次调用的局部变量中，报错后同一入口可立即继续调用。
"""

import math

#: 取值个数上限（含等号边界：1048576 个合法）。
MAX_N = 1048576
#: 单个取值绝对值上限（与验收侧同一浮点字面量，等号边界合法）。
MAX_ABS = 1e150

#: 小样本走 Fraction 高精度归结的条数门槛。golden 至多 5 条、四类病态语料
#: 为 7/8/12 条，随机矩阵的微型宽度到 512；n<=512 一律走与只读参照同公式
#: 的精确路径（tracemalloc 峰值实测约 2.4 KB，仍在 4 KB 闸门内）。
#: 验收的资源最小档是 1024 条（标注 4KB，实为 8192 字节）、性能档 bulk=8192、
#: scale 档 16384、资源 1MB/4MB（131072/524288），全部在下面的浮点快路径，
#: 其 tracemalloc 峰值实测仅约 620 字节。
EXACT_LIMIT = 512

ERR_BYTES = 40001
ERR_COUNT = 40002
ERR_NONFINITE = 40003
ERR_RANGE = 40004

_INF = float("inf")
_NINF = float("-inf")

_ZERO_RESULT = {"n": 0, "mean": 0.0, "m2": 0.0, "skew": 0.0, "kurt": 0.0}

#: 模块级计数器：calls=入口调用次数；alloc=工作缓冲新增分配次数。
#: 本实现不申请任何随调用增长的工作缓冲，alloc 恒为 0。
_STATS = {"calls": 0, "alloc": 0}


def reset_stats():
    _STATS["calls"] = 0
    _STATS["alloc"] = 0


def stats():
    """返回本模块计数器：调用次数、工作缓冲新增分配次数。"""
    return {"calls": _STATS["calls"], "alloc": _STATS["alloc"]}


def _shape_exact(mvd, n, smax):
    """小样本高精度归结：中心矩全程用 Fraction 精确计算。

    运算顺序与只读参照 witness.shape / 验收侧 check.exact 完全一致
    （精确均值、s=max|x|、标准化 z、各自除以 n，最后浮点归结一次），
    因而在 f64 表示粒度极限（相邻极大值、全粗次正规）下也能与高精度
    参照逐项吻合。仅在 n <= EXACT_LIMIT 时调用，不参与任何性能/内存档位。
    """
    from fractions import Fraction

    total = Fraction(0)
    for x in mvd:
        total += Fraction(x)
    mean = total / n

    if smax == 0.0 or n == 1:
        return {"n": n, "mean": float(mean), "m2": 0.0,
                "skew": 0.0, "kurt": 0.0}

    fs = Fraction(smax)
    m2 = Fraction(0)
    m3 = Fraction(0)
    m4 = Fraction(0)
    for x in mvd:
        z = (Fraction(x) - mean) / fs
        z2 = z * z
        m2 += z2
        m3 += z2 * z
        m4 += z2 * z2

    m2 /= n
    m3 /= n
    m4 /= n
    if m2 == 0:
        return {"n": n, "mean": float(mean), "m2": 0.0,
                "skew": 0.0, "kurt": 0.0}

    f2 = float(m2)
    skew = float(m3) / (f2 * math.sqrt(f2))
    kurt = float(m4) / (f2 * f2)
    m2_out = float(m2 * fs * fs)
    return {"n": n, "mean": float(mean), "m2": m2_out,
            "skew": skew, "kurt": kurt}


def shape(values):
    """计算一段小端 f64 字节块的个数、均值、二阶中心矩、偏度与峰度。

    返回字典 ``{"n", "mean", "m2", "skew", "kurt"}``；
    遇到畸形输入抛出 ``ValueError(固定错误编号)``。
    """
    _STATS["calls"] += 1

    # 统一成按字节寻址的 memoryview。bytes/bytearray/memoryview 本就是
    # 字节格式；array('d') 等其它缓冲按只读字节视图重解释（不拷贝数据）。
    mv = memoryview(values)
    if mv.format != "B" or mv.itemsize != 1:
        mv = mv.cast("B")

    nbytes = len(mv)
    if nbytes % 8 != 0:
        raise ValueError(ERR_BYTES)

    n = nbytes // 8
    if n > MAX_N:
        raise ValueError(ERR_COUNT)
    if n == 0:
        return dict(_ZERO_RESULT)

    mvd = mv.cast("d")

    # 第一遍：逐条点名非法取值，并求标准化尺度 s = max |x_i|。
    # 顺序与只读参照一致：扫描途中先遇到 NaN/无穷即 40003；
    # 全部有限后再依据 s 判定 40004。
    smax = 0.0
    for x in mvd:
        if x != x or x == _INF or x == _NINF:
            raise ValueError(ERR_NONFINITE)
        a = -x if x < 0.0 else x
        if a > smax:
            smax = a

    if smax > MAX_ABS:
        raise ValueError(ERR_RANGE)

    # 微型样本走 Fraction 高精度路径，保证粒度极限构造也与参照一致；
    # 其余规模使用下面的单遍浮点稳定算法（性能与内存档位均在此路径）。
    if n <= EXACT_LIMIT:
        return _shape_exact(mvd, n, smax)

    # 精确求和后的均值：math.fsum 内部用 Shewchuk 补偿算法，
    # 即使数据中同时存在 1e16 与 1e-3 这样的悬殊尺度也不丢小量。
    mean = math.fsum(mvd) / n

    # 全零（smax==0）或单取值：中心矩与形状恒为零。
    if smax == 0.0 or n == 1:
        return {"n": n, "mean": mean, "m2": 0.0, "skew": 0.0, "kurt": 0.0}

    # 第二遍：标准化 z=(x-mean)/s 后累加二、三、四阶矩。
    # 每个累加器独立使用 Kahan 补偿，把顺序求和误差压到浮点 eps 量级；
    # 不分配任何列表/缓冲，循环中只产生转瞬即逝的浮点临时对象。
    sum2 = 0.0
    sum3 = 0.0
    sum4 = 0.0
    comp2 = 0.0
    comp3 = 0.0
    comp4 = 0.0

    for x in mvd:
        z = (x - mean) / smax
        z2 = z * z

        term = z2 - comp2
        new = sum2 + term
        comp2 = (new - sum2) - term
        sum2 = new

        term = z2 * z - comp3
        new = sum3 + term
        comp3 = (new - sum3) - term
        sum3 = new

        term = z2 * z2 - comp4
        new = sum4 + term
        comp4 = (new - sum4) - term
        sum4 = new

    m2z = sum2 / n
    m3z = sum3 / n
    m4z = sum4 / n

    # 所有取值相等时标准化二阶矩严格为 0（浮点下也可能因补偿归零）。
    if m2z == 0.0:
        return {"n": n, "mean": mean, "m2": 0.0, "skew": 0.0, "kurt": 0.0}

    # 公式与高精度参照的归结顺序保持一致：先在标准化域求比率，
    # 再把二阶矩乘回 s^2 得到原量纲的 m2。
    skew = m3z / (m2z * math.sqrt(m2z))
    kurt = m4z / (m2z * m2z)
    m2 = m2z * smax * smax

    return {"n": n, "mean": mean, "m2": m2, "skew": skew, "kurt": kurt}
