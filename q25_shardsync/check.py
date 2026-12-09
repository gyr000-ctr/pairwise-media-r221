
"""公开检查：功能 / 精度 / 资源 / 边界 / 性能 / 稳定性，与三路真值同时比对。"""
import array
import gc
import math
import random
import struct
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
ACCEL = 20.0
DROP = 0.10
MIN_RATE = 2000000.0
INF = float("inf")
ZERO = {"dim": 0, "updates": 0, "nz": 0, "sum": 0.0, "l2": 0.0,
        "max_abs": 0.0, "argmax": -1, "dup": 0}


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


def exact(shards, rational=True):
    """第二条参照：按元素归拢后每个元素一次精确求和，再在元素值上汇总。"""
    buckets = {}
    order = []
    updates = 0
    for blob in shards:
        mv = memoryview(blob)
        if mv.format != "B" or mv.itemsize != 1:
            mv = mv.cast("B")
        n = len(mv) // 10
        for j in range(n):
            i = j * 10
            idx = mv[i] | (mv[i + 1] << 8)
            x = struct.unpack_from("<d", mv, i + 2)[0]
            updates += 1
            if idx not in buckets:
                buckets[idx] = []
                order.append(idx)
            buckets[idx].append(x)
    if not order:
        out = dict(ZERO)
        out["_cond"] = 0.0
        return out
    vals = {}
    cond = 0.0
    for idx in order:
        xs = buckets[idx]
        if rational:
            v = float(sum(Fraction(x) for x in xs))
        else:
            v = math.fsum(xs)
        vals[idx] = v
        cond += abs(v)
    nz = 0
    dup = 0
    tot = 0.0
    sq = 0.0
    maxabs = 0.0
    argmax = -1
    for idx in order:
        xs = buckets[idx]
        if len(xs) >= 2:
            dup += 1
        v = vals[idx]
        if v != 0.0:
            nz += 1
            tot += v
            sq += v * v
            a = abs(v)
            if a > maxabs:
                maxabs = a
                argmax = idx
            elif a == maxabs and idx < argmax:
                argmax = idx
    return {"dim": max(order) + 1, "updates": updates, "nz": nz, "sum": tot,
            "l2": sq, "max_abs": maxabs, "argmax": argmax, "dup": dup,
            "_cond": cond, "_cond2": sq}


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
    for k in ("dim", "updates", "nz", "argmax", "dup"):
        if got.get(k) != exp[k]:
            fail("%s 对 %s %s=%r 期望 %r" % (tag, who, k, got.get(k), exp[k]))
    for k in ("sum", "l2", "max_abs"):
        try:
            g = float(got.get(k))
        except (TypeError, ValueError):
            fail("%s 对 %s %s 不是数值" % (tag, who, k))
        cond = exp.get("_cond", 0.0)
        if k == "l2":
            cond = exp.get("_cond2", 0.0)
        if not close(g, exp[k], cond):
            fail("%s 对 %s %s=%r 期望 %r" % (tag, who, k, g, exp[k]))


def both(shards, tag):
    exp = exact(shards, rational=True)
    verify(core.sync(shards), exp, tag)
    verify(witness.sync(shards), exp, tag, "只读参照")
    return exp


def repartition(shards, groups, seed=7):
    """把同样的更新流重新划分成 groups 片（不改内容）。"""
    recs = []
    for blob in shards:
        mv = memoryview(blob)
        for i in range(0, len(mv), 10):
            recs.append(bytes(mv[i:i + 10]))
    if groups >= len(recs):
        return recs
    out = [[] for _ in range(groups)]
    for j, rec in enumerate(recs):
        out[j % groups].append(rec)
    return [b"".join(g) for g in out if g]


def shuffled(shards, seed=7):
    out = list(shards)
    random.Random(seed).shuffle(out)
    return out


def main():
    # 一、功能：七类分片形态，同一更新流的任意分片划分与任意顺序结果一致
    for case in ("one", "unique", "cancel", "scale", "few", "many", "overlap"):
        parts, updates, _mx = cases.shards(case, 7)
        exp = both(parts, case)
        if exp["updates"] != updates:
            fail("%s 更新条数不符" % case)
        verify(core.sync([b""]), exact([b""]), case + "/空分片")
        for groups in (1, 2, 17):
            rp = repartition(parts, groups)
            verify(core.sync(rp), exp, "%s/repartition%d" % (case, groups))
        for seed in (3, 29):
            verify(core.sync(shuffled(parts, seed)), exp, "%s/shuffle%d" % (case, seed))
        verify(core.sync([bytearray(b) for b in parts]), exp, case + "/bytearray")
        verify(core.sync([memoryview(b) for b in parts]), exp, case + "/memoryview")

    # 二、空输入与空分片
    for parts, tag in (([], "空列表"), ([b""], "单片空"), ([b"", b"", b""], "三片空")):
        out = core.sync(parts)
        if out != ZERO:
            fail("%s 应返回全零，实际 %r" % (tag, out))
        verify(witness.sync(parts), dict(ZERO, _cond=0.0, _cond2=0.0), tag, "只读参照")

    # 三、精度：近抵消、极端尺度，逐元素一次精确舍入
    for case in ("cancel", "scale"):
        parts, _u, _mx = cases.shards(case, 9)
        exp = both(parts, case)
        verify(core.sync(shuffled(repartition(parts, 5), 11)), exp, case + "/re")
        if case == "cancel":
            out = core.sync(parts)
            if out["nz"] != 2 or out["dim"] != 4:
                fail("近抵消档非零元素应为 2 个、维度 4，实际 %r / %r"
                     % (out["nz"], out["dim"]))
    print("precision=近抵消与极端尺度 逐元素精确舍入 ok")

    # 四、边界与畸形：六类各返回唯一编号，之后同一入口仍可继续
    good = cases.shards("one", 5)[0]
    gexp = exact(good, rational=True)
    bad = [
        (40001, [b""] * 4097),
        (40002, [bytes(10) + b"\x00"]),
        (40003, [(1024).to_bytes(2, "little") + bytes(8)]),
        (40003, [(4000).to_bytes(2, "little") + bytes(8)]),
        (40004, [(0).to_bytes(2, "little")
                 + array.array("d", [float("nan")]).tobytes()]),
        (40004, [(0).to_bytes(2, "little")
                 + array.array("d", [float("inf")]).tobytes()]),
        (40004, [(0).to_bytes(2, "little")
                 + array.array("d", [float("-inf")]).tobytes()]),
        (40005, [bytes(65540)]),
        (40006, [bytes(10) * 6553] * 81),
    ]
    for code, parts in bad:
        for who, fn in (("实现", core.sync), ("只读参照", witness.sync)):
            try:
                fn(parts)
                fail("畸形分片 %d 未报错（%s）" % (code, who))
            except ValueError as e:
                if not e.args or e.args[0] != code:
                    fail("畸形分片错误码 %r 期望 %d（%s）" % (e.args[:1], code, who))
            except Exception as e:  # noqa: BLE001
                fail("畸形分片抛了 %r 期望 ValueError(%d)（%s）"
                     % (type(e).__name__, code, who))
        verify(core.sync(good), gexp, "坏分片之后复算%d" % code)
    print("errors=6 类 + 坏分片续算 ok")

    # 五、期望值表
    if len(golden.TABLE) < 6:
        fail("期望值表条目不足")
    for entry in golden.TABLE:
        exp = {"dim": entry["dim"], "updates": entry["updates"], "nz": entry["nz"],
               "sum": entry["sum"], "l2": entry["l2"], "max_abs": entry["max_abs"],
               "argmax": entry["argmax"], "dup": entry["dup"],
               "_cond": entry.get("cond", 0.0),
               "_cond2": entry.get("cond", 0.0)}
        verify(core.sync(entry["shards"]), exp, "表/%s" % entry["name"])
        verify(witness.sync(entry["shards"]), exp, "表/%s" % entry["name"], "只读参照")
    print("golden=%d 条期望值表 ok" % len(golden.TABLE))

    # 六、资源：4 KB / 1 MB / 4 MB 三档，新增峰值与工作缓冲分配
    for name, count in (("4KB", 409), ("1MB", 104857), ("4MB", 419430)):
        parts, n = cases.sized(count, seed=count)
        core.reset_stats()
        tracemalloc.start()
        tracemalloc.reset_peak()
        got = core.sync(parts)
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        st = core.stats()
        if peak > MEM_MAX:
            fail("%s 单次调用新增堆峰值 %d 字节超过 %d" % (name, peak, MEM_MAX))
        if st.get("alloc", 0) != 0:
            fail("%s 工作缓冲新增分配 %d 次（应为 0）" % (name, st["alloc"]))
        if got["updates"] != count:
            fail("%s 更新条数 %r != %d" % (name, got["updates"], count))
        verify(got, exact(parts, rational=(count <= 104857)), "%s/资源档" % name)

    # 七、性能：与只读参照比吞吐，单核每秒更新数下限，规模放大 10 倍
    parts, nu, _mx = cases.shards("bulk", 12)
    exp = exact(parts, rational=True)
    tb, tn = best_pair(lambda: witness.sync(parts), lambda: core.sync(parts))
    verify(core.sync(parts), exp, "性能档")
    ratio = tb / max(tn, 1e-9)
    rate = nu / tn
    if ratio < ACCEL:
        fail("吞吐只有只读参照的 %.2f 倍（参照 %.3f ms，当前 %.3f ms）"
             % (ratio, tb * 1e3, tn * 1e3))
    if rate < MIN_RATE:
        fail("单核每秒只有 %.0f 更新（应不少于 %.0f）" % (rate, MIN_RATE))
    wide, nw, _mx2 = cases.shards("wide", 13)
    core.sync(parts)
    core.sync(wide)
    t_small, t_big = per_unit_pair(lambda: core.sync(parts), lambda: core.sync(wide),
                                   nu, nw)
    if t_big > (1.0 + DROP) * t_small:
        fail("规模放大 10 倍后每更新耗时从 %.2f ns 涨到 %.2f ns（超过 %.0f%%）"
             % (t_small * 1e9, t_big * 1e9, DROP * 100))
    print("performance=%.1fx updates_per_s=%.0f scale10=%.1f->%.1f ns ok"
          % (ratio, rate, t_small * 1e9, t_big * 1e9))

    # 八、稳定性：8 线程并发与单线程一致，重复调用后状态复位
    docs = []
    for case in ("one", "unique", "cancel", "many"):
        parts, _u, _mx = cases.shards(case, 31)
        docs.append((parts, exact(parts, rational=True)))
    errors = []
    barrier = threading.Barrier(8)

    def work(k):
        try:
            barrier.wait()
            for r in range(2):
                parts, exp = docs[(k + r) % len(docs)]
                verify(core.sync(parts), exp, "并发%d" % k)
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
    for parts, exp in docs:
        verify(core.sync(parts), exp, "并发后复算")
    # 反复调用后不残留上一次的状态
    a = core.sync(docs[0][0])
    for _ in range(64):
        core.sync(docs[1][0])
    if core.sync(docs[0][0]) != a:
        fail("重复调用后状态未复位")
    print("stability threads=8 cases=%d ok" % len(docs))

    # 九、工具链
    import bench
    bench.main()
    print("OK shardsync")
    sys.exit(0)


if __name__ == "__main__":
    main()
