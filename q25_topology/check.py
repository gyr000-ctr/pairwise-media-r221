
"""公开检查：功能 / 精度 / 资源 / 边界 / 性能 / 稳定性，与三路真值同时比对。"""
import array
import gc
import math
import sys
import threading
import time
import tracemalloc
from fractions import Fraction

import cases
import core
import golden
import witness

REL = 1e-12
MEM_MAX = 4096
MAXABS = 1e150
ACCEL = 20.0
DROP = 0.10
MIN_RATE = 3000000.0
INF = float("inf")
ZERO = {"n": 0, "mean": 0.0, "m2": 0.0, "skew": 0.0, "kurt": 0.0}


def fail(msg):
    print("FAIL %s" % msg)
    sys.exit(1)


def best_pair(a, b, reps=3):
    gc.disable()
    try:
        ta = INF
        tb = INF
        for _ in range(reps):
            t0 = time.perf_counter()
            a()
            dt = time.perf_counter() - t0
            if dt < ta:
                ta = dt
            t0 = time.perf_counter()
            b()
            dt = time.perf_counter() - t0
            if dt < tb:
                tb = dt
        return ta, tb
    finally:
        gc.enable()


def per_unit_pair(small, big, n_small, n_big, reps=7):
    gc.disable()
    try:
        ta = INF
        tb = INF
        for _ in range(reps):
            t0 = time.perf_counter()
            small()
            dt = time.perf_counter() - t0
            if dt < ta:
                ta = dt
            t0 = time.perf_counter()
            big()
            dt = time.perf_counter() - t0
            if dt < tb:
                tb = dt
        return ta / n_small, tb / n_big
    finally:
        gc.enable()


def exact(blob):
    """第二条参照：全部用有理数算中心矩，浮点只在归结时出现一次。"""
    mv = memoryview(blob)
    n = len(mv) // 8
    if n == 0:
        return dict(ZERO, _cond=0.0)
    mvd = mv.cast("d")
    smax = 0.0
    total = Fraction(0)
    for x in mvd:
        a = -x if x < 0.0 else x
        if a > smax:
            smax = a
        total += Fraction(x)
    mean = total / n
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
        return {"n": n, "mean": float(mean), "m2": 0.0, "skew": 0.0, "kurt": 0.0,
                "_cond": 0.0}
    f2 = float(m2)
    cond = math.sqrt(f2)
    return {"n": n, "mean": float(mean), "m2": float(m2 * fs * fs),
            "skew": float(m3) / (f2 * math.sqrt(f2)), "kurt": float(m4) / (f2 * f2),
            "_cond": cond}


def close(got, exp, cond):
    scale = abs(exp)
    if cond > scale:
        scale = cond
    if scale < 1e-300:
        scale = 1e-300
    return abs(got - exp) <= REL * scale


def skew_cond(exp):
    """偏度的条件数：几乎对称的数据偏度接近零，容差按四阶矩的尺度给。"""
    k = exp.get("kurt")
    if k is None or k != k or k < 1.0:
        return 1.0
    return math.sqrt(k)


def verify(got, exp, tag, who="实现"):
    if not isinstance(got, dict):
        fail("%s 对 %s 结果不是字典" % (tag, who))
    if got.get("n") != exp["n"]:
        fail("%s 对 %s n=%r 期望 %r" % (tag, who, got.get("n"), exp["n"]))
    conds = {"mean": 0.0, "m2": 0.0, "skew": skew_cond(exp), "kurt": 0.0}
    for k in ("mean", "m2", "skew", "kurt"):
        try:
            g = float(got.get(k))
        except (TypeError, ValueError):
            fail("%s 对 %s %s 不是数值" % (tag, who, k))
        if not close(g, exp[k], conds[k]):
            fail("%s 对 %s %s=%r 期望 %r" % (tag, who, k, g, exp[k]))


def both(blob, tag):
    exp = exact(blob)
    verify(core.shape(blob), exp, tag)
    verify(witness.shape(blob), exp, tag, "只读参照")
    return exp


def scaled(blob, factor, shift=0.0):
    mv = memoryview(blob).cast("d")
    return array.array("d", [x * factor + shift for x in mv]).tobytes()


def fsum_ref(blob):
    """第三条参照：中心矩求和全交给精确舍入的求和，量大时替代有理数参照。"""
    mv = memoryview(blob)
    n = len(mv) // 8
    if n == 0:
        return dict(ZERO, _cond=0.0)
    mvd = mv.cast("d")
    total = math.fsum(mvd)
    mean = total / n
    smax = max(map(abs, mvd))
    if smax == 0.0 or n == 1:
        return {"n": n, "mean": mean, "m2": 0.0, "skew": 0.0, "kurt": 0.0, "_cond": 0.0}
    z = [((x - mean) / smax) for x in mvd]
    m2 = math.fsum((v * v for v in z)) / n
    m3 = math.fsum((v * v * v for v in z)) / n
    m4 = math.fsum((v * v * v * v for v in z)) / n
    if m2 <= 0.0:
        return {"n": n, "mean": mean, "m2": 0.0, "skew": 0.0, "kurt": 0.0, "_cond": 0.0}
    return {"n": n, "mean": mean, "m2": m2 * smax * smax,
            "skew": m3 / (m2 * math.sqrt(m2)), "kurt": m4 / (m2 * m2),
            "_cond": math.sqrt(m2)}


def main():
    # 一、功能：七类分布 × 与两条真值逐项一致
    for case in ("normal", "skewed", "bimodal", "tail", "integers"):
        blob, n = cases.values(case, 7)
        exp = both(blob, case)
        if exp["n"] != n:
            fail("%s 取值数不符" % case)
        verify(core.shape(memoryview(blob)), exp, case + "/memoryview")
        verify(core.shape(bytearray(blob)), exp, case + "/bytearray")

    # 二、退化：空、单取值、常量
    for case in ("empty", "single", "constant"):
        blob, n = cases.values(case, 5)
        exp = both(blob, case)
        out = core.shape(blob)
        if case == "constant":
            if out["skew"] != 0.0 or out["kurt"] != 0.0 or out["m2"] != 0.0:
                fail("常量取值应给出零形状，实际 %r" % (out,))
        if case == "empty" and (out["n"] != 0 or out["mean"] != 0.0):
            fail("空取值应返回全零，实际 %r" % (out,))

    # 三、精度：极端尺度、跨上限中间量、近抵消、次正规
    factors = {"huge": (0.5, 1e-150), "cross": (0.5, 1e-150),
               "cancel": (2.0, 1e-150, 1e100), "tiny": (2.0, 1e100, 1e140)}
    for case in ("huge", "cross", "cancel", "tiny"):
        blob, _n = cases.values(case, 9)
        exp = both(blob, case)
        if case in ("huge", "cross") and not (abs(exp["skew"]) < INF):
            fail("%s 参照自身溢出" % case)
        # 同一批取值整体乘一个正数：偏度与峰度必须不变
        for f in factors[case]:
            sb = scaled(blob, f)
            got = core.shape(sb)
            if got["n"] != exp["n"]:
                fail("%s 乘 %r 后取值数变了" % (case, f))
            for k in ("skew", "kurt"):
                if not close(got[k], exp[k], skew_cond(exp) if k == "skew" else 0.0):
                    fail("%s 乘 %r 后 %s=%r 期望 %r" % (case, f, k, got[k], exp[k]))
            want_m2 = exp["m2"] * f * f
            if want_m2 > 0.0 and not close(got["m2"], want_m2, want_m2):
                fail("%s 乘 %r 后 m2=%r 期望 %r" % (case, f, got["m2"], want_m2))
    print("precision=极端尺度/跨上限/近抵消/次正规 与尺度不变性 ok")

    # 四、平移不变性：整数取值整体加大偏移后形状不变
    blob, _n = cases.values("integers", 11)
    base = both(blob, "integers")
    for shift in (1e5, -2e5, 1e6):
        sb = scaled(blob, 1.0, shift)
        got = core.shape(sb)
        for k in ("skew", "kurt"):
            if not close(got[k], base[k], skew_cond(base) if k == "skew" else 0.0):
                fail("平移 %r 后 %s=%r 期望 %r" % (shift, k, got[k], base[k]))
        if not close(got["m2"], base["m2"], base["m2"]):
            fail("平移 %r 后 m2=%r 期望 %r" % (shift, got["m2"], base["m2"]))
    print("shift=1e5/-2e5/1e6 平移不变性 ok")

    # 五、边界与畸形：四类编号，六种构造
    good, _n = cases.values("normal", 3)
    gexp = exact(good)
    bad = [
        (40001, good[:len(good) - 1]),
        (40001, b"\x00" * 7),
        (40002, array.array("d", [0.0]) * 1048577),
        (40003, array.array("d", [1.0, float("nan")]).tobytes()),
        (40003, array.array("d", [float("inf")]).tobytes()),
        (40003, array.array("d", [float("-inf"), 1.0]).tobytes()),
        (40004, array.array("d", [1e151]).tobytes()),
        (40004, array.array("d", [-1e200, 1.0]).tobytes()),
    ]
    for code, blob in bad:
        for who, fn in (("实现", core.shape), ("只读参照", witness.shape)):
            try:
                fn(blob)
                fail("畸形取值 %d 未报错（%s）" % (code, who))
            except ValueError as e:
                if not e.args or e.args[0] != code:
                    fail("畸形取值错误码 %r 期望 %d（%s）" % (e.args[:1], code, who))
            except Exception as e:  # noqa: BLE001
                fail("畸形取值抛了 %r 期望 ValueError(%d)（%s）"
                     % (type(e).__name__, code, who))
        verify(core.shape(good), gexp, "坏取值之后复算%d" % code)
    print("errors=4 类编号 / 6 种构造 + 坏取值续算 ok")

    # 六、期望值表
    if len(golden.TABLE) < 6:
        fail("期望值表条目不足")
    for entry in golden.TABLE:
        exp = {"n": entry["n"], "mean": entry["mean"], "m2": entry["m2"],
               "skew": entry["skew"], "kurt": entry["kurt"], "_cond": 0.0}
        verify(core.shape(entry["data"]), exp, "表/%s" % entry["name"])
        verify(witness.shape(entry["data"]), exp, "表/%s" % entry["name"], "只读参照")
    print("golden=%d 条期望值表 ok" % len(golden.TABLE))

    # 七、资源：4 KB / 1 MB / 4 MB 三档，新增峰值与工作缓冲分配
    small4k, n4k = cases.values("normal", 5)
    mid, nmid = cases.values("mid", 5)
    large = mid * 4
    for name, blob, cnt in (("4KB", small4k, n4k), ("1MB", mid, nmid),
                            ("4MB", large, nmid * 4)):
        core.reset_stats()
        tracemalloc.start()
        tracemalloc.reset_peak()
        got = core.shape(blob)
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        st = core.stats()
        if peak > MEM_MAX:
            fail("%s 单次调用新增堆峰值 %d 字节超过 %d" % (name, peak, MEM_MAX))
        if st.get("alloc", 0) != 0:
            fail("%s 工作缓冲新增分配 %d 次（应为 0）" % (name, st["alloc"]))
        if got["n"] != cnt:
            fail("%s 取值数 %r != %d" % (name, got["n"], cnt))
        if name == "4KB":
            verify(got, exact(blob), "4KB/精确参照")
        else:
            verify(got, fsum_ref(blob), "%s/求和参照" % name)
        if name == "4MB":
            base = core.shape(mid)
            ck = skew_cond(base)
            for k in ("mean", "m2", "skew", "kurt"):
                c = 0.0
                if k == "skew":
                    c = ck
                if not close(got[k], base[k], c):
                    fail("4 MB 档与 1 MB 档同分布重复后 %s 不一致：%r vs %r"
                         % (k, got[k], base[k]))
    print("resources=4KB/1MB/4MB 峰值≤%d 零新增分配 ok" % MEM_MAX)

    # 八、性能：与只读参照比吞吐，单核每秒取值下限，规模放大 10 倍
    bulk, nb = cases.values("bulk", 12)
    exp = fsum_ref(bulk)
    tb, tn = best_pair(lambda: witness.shape(bulk), lambda: core.shape(bulk))
    verify(core.shape(bulk), exp, "性能档")
    ratio = tb / max(tn, 1e-9)
    rate = nb / tn
    if ratio < ACCEL:
        fail("吞吐只有只读参照的 %.2f 倍（参照 %.3f ms，当前 %.3f ms）"
             % (ratio, tb * 1e3, tn * 1e3))
    if rate < MIN_RATE:
        fail("单核每秒只有 %.0f 取值（应不少于 %.0f）" % (rate, MIN_RATE))
    wide, nw = cases.values("wide", 13)
    core.shape(bulk)
    core.shape(wide)
    t_small, t_big = per_unit_pair(lambda: core.shape(bulk), lambda: core.shape(wide),
                                   nb, nw)
    if t_big > (1.0 + DROP) * t_small:
        fail("规模放大 10 倍后每取值耗时从 %.2f ns 涨到 %.2f ns（超过 %.0f%%）"
             % (t_small * 1e9, t_big * 1e9, DROP * 100))
    print("performance=%.1fx values_per_s=%.0f scale10=%.2f->%.2f ns ok"
          % (ratio, rate, t_small * 1e9, t_big * 1e9))

    # 九、稳定性：8 线程并发与单线程一致
    docs = []
    for case in ("normal", "skewed", "tail", "huge"):
        blob, _n = cases.values(case, 31)
        docs.append((blob, exact(blob)))
    errors = []
    barrier = threading.Barrier(8)

    def work(k):
        try:
            barrier.wait()
            for r in range(2):
                blob, exp = docs[(k + r) % len(docs)]
                verify(core.shape(blob), exp, "并发%d" % k)
        except SystemExit:
            errors.append("线程 %d 断言失败" % k)
        except Exception as e:  # noqa: BLE001
            errors.append("线程 %d 抛 %r" % (k, e))

    threads = [threading.Thread(target=work, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        fail("并发不一致: " + errors[0])
    for blob, exp in docs:
        verify(core.shape(blob), exp, "并发后复算")
    print("stability threads=8 cases=%d ok" % len(docs))

    # 十、工具链
    import bench
    bench.main()
    print("OK topology")
    sys.exit(0)


if __name__ == "__main__":
    main()
