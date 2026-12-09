
"""公开检查：功能 / 精度 / 资源 / 边界 / 性能 / 稳定性，与三路真值同时比对。"""
import array
import gc
import math
import random
import sys
import threading
import time
import tracemalloc
from decimal import Decimal, localcontext
from fractions import Fraction

import cases
import core
import golden
import witness

REL = 1e-12
MEM_MAX = 4096
ACCEL = 20.0
DROP = 0.10
MIN_RATE = 20000000.0
INF = float("inf")
ZERO = {"n": 0, "used": 0, "skipped": 0, "w_total": 0.0, "mean": 0.0, "spread": 0.0}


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


def exact(samples, weights):
    """第二条参照：每个样本用十进制高精度求和，浮点只在归结时出现一次。"""
    n = 0
    used = 0
    skipped = 0
    wsum = Decimal(0)
    num = Decimal(0)
    absnum = Decimal(0)
    means = []
    with localcontext() as ctx:
        ctx.prec = 80
        for i in range(len(samples)):
            blob = samples[i]
            cnt = len(blob) // 8
            if cnt == 0:
                skipped += 1
                continue
            mv = memoryview(blob)
            if mv.format != "d" or mv.itemsize != 8:
                mv = mv.cast("d")
            s = Decimal(0)
            for x in mv:
                s += Decimal(x)
            m = s / Decimal(cnt)
            mf = float(m)
            w = weights[i]
            wsum += Decimal(w)
            num += Decimal(w) * Decimal(mf)
            absnum += abs(Decimal(w) * Decimal(mf))
            means.append(mf)
            n += cnt
            used += 1
        if used == 0:
            out = dict(ZERO)
            out["skipped"] = skipped
            out["_cond"] = 0.0
            return out
        mean = float(num / wsum)
        w_total = float(wsum)
        cond = float(absnum / wsum)
    return {"n": n, "used": used, "skipped": skipped, "w_total": w_total,
            "mean": mean, "spread": max(means) - min(means), "_cond": abs(cond)}


def close(got, exp, cond):
    scale = abs(exp)
    if cond > scale:
        scale = cond
    if scale < 1e-300:
        scale = 1e-300
    return abs(got - exp) <= REL * scale


def verify(got, exp, tag, who="实现"):
    if not isinstance(got, dict):
        fail("%s 对 %s 结果不是字典" % (tag, who))
    for k in ("n", "used", "skipped"):
        if got.get(k) != exp[k]:
            fail("%s 对 %s %s=%r 期望 %r" % (tag, who, k, got.get(k), exp[k]))
    for k in ("w_total", "mean", "spread"):
        try:
            g = float(got.get(k))
        except (TypeError, ValueError):
            fail("%s 对 %s %s 不是数值" % (tag, who, k))
        if not close(g, exp[k], exp.get("_cond", 0.0)):
            fail("%s 对 %s %s=%r 期望 %r" % (tag, who, k, g, exp[k]))


def both(samples, weights, tag):
    exp = exact(samples, weights)
    verify(core.aggregate(samples, weights), exp, tag)
    verify(witness.aggregate(samples, weights), exp, tag, "只读参照")
    return exp


def permute(samples, weights, mode, seed=7):
    idx = list(range(len(samples)))
    if mode == "identity":
        pass
    elif mode == "reverse":
        idx.reverse()
    elif mode == "shuffle":
        random.Random(seed).shuffle(idx)
    elif mode == "skips":
        idx = [i for i in idx if i % 3 != 0] + [i for i in idx if i % 3 == 0]
    else:
        raise ValueError(mode)
    return [samples[i] for i in idx], [weights[i] for i in idx]


def main():
    # 一、功能：五类批形态 × 四种顺序（同序 / 逆序 / 两种乱序）结果一致
    for case in ("equal", "skew", "ragged", "diverge", "many"):
        samples, weights = cases.batch(case, 7)
        exp = both(samples, weights, case)
        for mode, seed in (("identity", 0), ("reverse", 0), ("shuffle", 3),
                           ("shuffle", 29), ("skips", 0)):
            s2, w2 = permute(samples, weights, mode, seed)
            verify(core.aggregate(s2, w2), exp, "%s/%s%d" % (case, mode, seed))
            if mode != "identity":
                verify(core.aggregate(tuple(s2), tuple(w2)), exp,
                       "%s/%s%d/tuple" % (case, mode, seed))
        # 块既可以是 bytes 也可以是 bytearray / memoryview
        verify(core.aggregate([bytearray(b) for b in samples], list(weights)),
               exp, case + "/bytearray")
        verify(core.aggregate([memoryview(b) for b in samples], list(weights)),
               exp, case + "/memoryview")
        verify(witness.aggregate([memoryview(b) for b in samples], list(weights)),
               exp, case + "/memoryview", "只读参照")

    # 二、空批、全空样本、单取值
    for samples, weights, tag in (([], [], "空批"),
                                  ([b"", b""], [1.0, 2.0], "全空样本"),
                                  ([b""], [1.0], "单空样本")):
        exp = both(samples, weights, tag)
        if exp["used"] != 0 or exp["n"] != 0:
            fail("%s 期望没有计入样本" % tag)
        out = core.aggregate(samples, weights)
        if out["used"] != 0 or out["mean"] != 0.0 or out["w_total"] != 0.0:
            fail("%s 返回值应为全零，实际 %r" % (tag, out))
    one = [array.array("d", [2.5]).tobytes()]
    exp = both(one, [4.0], "单取值")
    if exp["mean"] != 2.5 or exp["spread"] != 0.0:
        fail("单取值均值应为 2.5，实际 %r" % (exp,))

    # 三、精度：近抵消、极端尺度、次正规，且与批内一次缩放的答案必须不同
    for case in ("cancel", "scale", "subnormal"):
        samples, weights = cases.batch(case, 9)
        exp = both(samples, weights, case)
        small, sw = permute(samples, weights, "reverse")
        verify(core.aggregate(small, sw), exp, case + "/reverse")
    samples, weights = cases.batch("diverge", 9)
    exp = both(samples, weights, "diverge")
    total = sum(sum(memoryview(b).cast("d")) for b in samples)
    nval = sum(len(b) // 8 for b in samples)
    if abs(exp["mean"] - total / nval) <= 1e-6 * max(abs(exp["mean"]), 1.0):
        fail("批内一次缩放与逐样本缩放应当给出不同答案，构造失效")
    print("precision=diverge 逐样本 %.6f 与批内 %.6f 不同 ok" % (exp["mean"], total / nval))

    # 四、边界与畸形：六类各返回唯一编号，之后同一入口仍可继续
    good = [array.array("d", [1.0, 2.0]).tobytes(),
            array.array("d", [4.0]).tobytes()]
    gw = [1.0, 3.0]
    base = exact(good, gw)
    bad = [
        (40001, [b""] * 65537, [1.0] * 65537),
        (40002, [b"\x00" * 8], [1.0, 1.0]),
        (40003, [b"\x00" * 9], [1.0]),
        (40004, [(array.array("d", [0.0]) * 262145).tobytes()], [1.0]),
        (40005, [array.array("d", [1.0, float("nan")]).tobytes()], [1.0]),
        (40005, [array.array("d", [float("inf")]).tobytes()], [1.0]),
        (40005, [array.array("d", [1e308, 1e308]).tobytes()], [1.0]),
        (40006, [b"\x00" * 8], [0.0]),
        (40006, [b"\x00" * 8], [-1.0]),
        (40006, [b"\x00" * 8], [float("nan")]),
        (40006, [b"\x00" * 8], [float("inf")]),
    ]
    for code, samples, weights in bad:
        for who, fn in (("实现", core.aggregate), ("只读参照", witness.aggregate)):
            try:
                fn(samples, weights)
                fail("畸形批 %d 未报错（%s）" % (code, who))
            except ValueError as e:
                if not e.args or e.args[0] != code:
                    fail("畸形批错误码 %r 期望 %d（%s）" % (e.args[:1], code, who))
            except Exception as e:  # noqa: BLE001
                fail("畸形批抛了 %r 期望 ValueError(%d)（%s）"
                     % (type(e).__name__, code, who))
        verify(core.aggregate(good, gw), base, "坏批之后复算%d" % code)
    print("errors=6 类 + 坏批续算 ok")

    # 五、期望值表
    if len(golden.TABLE) < 8:
        fail("期望值表条目不足")
    for entry in golden.TABLE:
        exp = {"n": entry["n"], "used": entry["used"], "skipped": entry["skipped"],
               "w_total": entry["w_total"], "mean": entry["mean"],
               "spread": entry["spread"], "_cond": 0.0}
        verify(core.aggregate(entry["samples"], entry["weights"]), exp,
               "表/%s" % entry["name"])
        verify(witness.aggregate(entry["samples"], entry["weights"]), exp,
               "表/%s" % entry["name"], "只读参照")
    print("golden=%d 条期望值表 ok" % len(golden.TABLE))

    # 六、资源：4 KB / 1 MB / 4 MB 三档，新增峰值与工作缓冲分配
    for name, count in (("4KB", 512), ("1MB", 131072), ("4MB", 524288)):
        samples, weights = cases.sized(count, per=131072, seed=count)
        core.reset_stats()
        tracemalloc.start()
        tracemalloc.reset_peak()
        got = core.aggregate(samples, weights)
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        st = core.stats()
        if peak > MEM_MAX:
            fail("%s 单次调用新增堆峰值 %d 字节超过 %d" % (name, peak, MEM_MAX))
        if st.get("alloc", 0) != 0:
            fail("%s 工作缓冲新增分配 %d 次（应为 0）" % (name, st["alloc"]))
        if got["n"] != count:
            fail("%s 取值数 %r != %d" % (name, got["n"], count))
        verify(got, exact(samples, weights), "%s/资源档" % name)

    # 七、性能：与只读参照比吞吐，单核每秒取值数下限，规模放大 10 倍
    samples, weights = cases.batch("bulk", 12)
    nv = sum(len(b) // 8 for b in samples)
    exp = exact(samples, weights)
    tb, tn = best_pair(lambda: witness.aggregate(samples, weights),
                       lambda: core.aggregate(samples, weights))
    verify(core.aggregate(samples, weights), exp, "性能档")
    ratio = tb / max(tn, 1e-9)
    rate = nv / tn
    if ratio < ACCEL:
        fail("吞吐只有只读参照的 %.2f 倍（参照 %.3f ms，当前 %.3f ms）"
             % (ratio, tb * 1e3, tn * 1e3))
    if rate < MIN_RATE:
        fail("单核每秒只有 %.0f 取值（应不少于 %.0f）" % (rate, MIN_RATE))
    small, sw = cases.sized(16384, per=4096, seed=21)
    big, bw = cases.sized(163840, per=4096, seed=22)
    core.aggregate(small, sw)
    core.aggregate(big, bw)
    t_small, t_big = per_unit_pair(lambda: core.aggregate(small, sw),
                                   lambda: core.aggregate(big, bw), 16384, 163840)
    if t_big > (1.0 + DROP) * t_small:
        fail("规模放大 10 倍后每取值耗时从 %.2f ns 涨到 %.2f ns（超过 %.0f%%）"
             % (t_small * 1e9, t_big * 1e9, DROP * 100))
    print("performance=%.1fx values_per_s=%.0f scale10=%.2f->%.2f ns ok"
          % (ratio, rate, t_small * 1e9, t_big * 1e9))

    # 八、稳定性：8 线程并发与单线程一致，重复调用不退化
    docs = []
    for case in ("equal", "skew", "cancel", "scale"):
        samples, weights = cases.batch(case, 31)
        docs.append((samples, weights, exact(samples, weights)))
    errors = []
    barrier = threading.Barrier(8)

    def work(k):
        try:
            barrier.wait()
            for r in range(2):
                samples, weights, exp = docs[(k + r) % len(docs)]
                verify(core.aggregate(samples, weights), exp, "并发%d" % k)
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
    for samples, weights, exp in docs:
        verify(core.aggregate(samples, weights), exp, "并发后复算")
    print("stability threads=8 cases=%d ok" % len(docs))

    # 九、工具链
    import bench
    bench.main()
    print("OK batchscale")
    sys.exit(0)


if __name__ == "__main__":
    main()
