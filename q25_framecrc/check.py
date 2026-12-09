
"""公开检查：功能 / 精度 / 资源 / 边界 / 性能 / 稳定性，与三路真值同时比对。"""
import gc
import math
import random
import struct
import sys
import threading
import time
import tracemalloc
import zlib

import cases
import core
import golden
import witness

REL = 1e-12
MEM_MAX = 4096
STAGE_MAX = 128
ACCEL = 20.0
DROP = 0.10
WIDTH = {1: 1, 2: 2, 4: 4}
INF = float("inf")


def fail(msg):
    print("FAIL %s" % msg)
    sys.exit(1)


def best_pair(a, b, reps=3):
    """参照实现与当前实现交替计时，各取最小值，抵消机器抖动。"""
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
    """大小两档交替计时并各取最小值，返回每帧耗时（秒）。"""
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
    """第二条参照：整块顺序扫描，切点无关，逐帧给出汇总与错误。"""
    pos = 0
    L = len(blob)
    n = nfix = nvar = 0
    xor = 0
    tails = 0
    errs = []
    vals = []
    while pos < L:
        v = blob[pos]
        w = WIDTH.get(v)
        if w is None:
            errs.append((40001, pos))
            pos += 1
            continue
        hlen = w + 6
        if pos + hlen > L:
            errs.append((40005, pos))
            break
        ln = blob[pos + w] | (blob[pos + w + 1] << 8)
        if ln < 13 or ln > 8192:
            errs.append((40002, pos))
            pos += hlen
            continue
        end = pos + hlen + ln
        if end > L:
            errs.append((40005, pos))
            break
        pad = False
        for t in range(1, w):
            if blob[pos + t]:
                pad = True
                break
        payload = blob[pos + hlen:end]
        if pad:
            errs.append((40003, pos))
        elif (zlib.adler32(payload) & 0xFFFFFFFF) != int.from_bytes(
                blob[pos + w + 2:pos + w + 6], "little"):
            errs.append((40004, pos))
        else:
            kind = payload[0]
            if (kind == 1 and ln != 13) or kind not in (1, 2):
                errs.append((40003, pos))
            else:
                n += 1
                if kind == 1:
                    nfix += 1
                else:
                    nvar += 1
                xor ^= struct.unpack_from("<I", payload, 1)[0]
                vals.append(struct.unpack_from("<d", payload, 5)[0])
                tails += ln - 13
        pos = end
    total = math.fsum(vals) if vals else 0.0
    cond = math.fsum(abs(x) for x in vals) if vals else 0.0
    return {"n": n, "fixed": nfix, "variable": nvar, "value_sum": total,
            "seq_xor": xor, "tail_bytes": tails, "errors": errs,
            "_cond": cond}


def verify(got, exp, tag, who="实现"):
    if not isinstance(got, dict):
        fail("%s 对 %s 结果不是字典" % (tag, who))
    for k in ("n", "fixed", "variable", "seq_xor", "tail_bytes"):
        if got.get(k) != exp[k]:
            fail("%s 对 %s %s=%r 期望 %r" % (tag, who, k, got.get(k), exp[k]))
    try:
        s = float(got.get("value_sum"))
    except (TypeError, ValueError):
        fail("%s 对 %s value_sum 不是数值" % (tag, who))
    scale = abs(exp["value_sum"])
    cond = exp.get("_cond", 0.0)
    if cond > scale:
        scale = cond
    if scale < 1e-300:
        scale = 1e-300
    if not (abs(s - exp["value_sum"]) <= REL * scale):
        fail("%s 对 %s value_sum=%r 期望 %r" % (tag, who, s, exp["value_sum"]))
    ge = got.get("errors")
    if not isinstance(ge, list):
        fail("%s 对 %s 缺少 errors 列表" % (tag, who))
    norm = []
    for item in ge:
        try:
            code, off = item
        except Exception:  # noqa: BLE001
            fail("%s 对 %s errors 元素不是 (码, 偏移): %r" % (tag, who, item))
        norm.append((int(code), int(off)))
    want = [(int(c), int(o)) for c, o in exp["errors"]]
    if norm != want:
        fail("%s 对 %s 错误表 %r 期望 %r" % (tag, who, norm, want))


def expect_of(fields):
    vals = [f[2] for f in fields]
    xor = 0
    tails = 0
    fixed = 0
    var = 0
    for kind, seq, val, tail in fields:
        xor ^= seq & 0xFFFFFFFF
        tails += tail
        if kind == 1:
            fixed += 1
        else:
            var += 1
    return {"n": len(fields), "fixed": fixed, "variable": var,
            "value_sum": math.fsum(vals) if vals else 0.0, "seq_xor": xor,
            "tail_bytes": tails, "_cond": math.fsum(abs(x) for x in vals) if vals else 0.0}


def chunks_at(raw, offs):
    out = []
    prev = 0
    for o in offs:
        out.append(raw[prev:o])
        prev = o
    out.append(raw[prev:])
    return out


def both(blob, tag):
    """三路真值：生成侧字段真值、整块参照、只读基准程序。"""
    exp = exact(blob)
    verify(core.parse([blob]), exp, tag + "/整块")
    verify(witness.parse([blob]), exp, tag + "/只读参照")
    return exp


def matrix(case, seed, bytewise=True):
    raw, fields, errs, _spans = cases.stream(case, seed)
    exp = expect_of(fields)
    exp["errors"] = errs
    n = len(raw)
    verify(core.parse([raw]), exp, case + "/whole")
    verify(witness.parse([raw]), exp, case + "/whole", "只读参照")
    verify(core.parse(chunks_at(raw, [n // 2])), exp, case + "/half")
    verify(core.parse(chunks_at(raw, [1, n // 3, 2 * n // 3, n - 1])), exp, case + "/quad")
    if bytewise:
        verify(core.parse([raw[i:i + 1] for i in range(n)]), exp, case + "/byte")
        verify(witness.parse([raw[i:i + 1] for i in range(n)]), exp, case + "/byte",
               "只读参照")
    return raw, exp


def random_matrix(case, seed, groups=1000):
    raw, fields, errs, _spans = cases.stream(case, seed)
    exp = expect_of(fields)
    exp["errors"] = errs
    n = len(raw)
    rnd = random.Random(seed * 7919 + 1)
    for g in range(groups):
        k = rnd.randint(1, 8)
        offs = sorted(rnd.sample(range(1, n), min(k, max(n - 1, 1))))
        parts = chunks_at(raw, offs)
        verify(core.parse(parts), exp, "%s/random%d" % (case, g))
        if g % 250 == 0:
            verify(witness.parse(parts), exp, "%s/random%d" % (case, g), "只读参照")
    print("random=%s groups=%d ok" % (case, groups))


def field_boundaries(case, seed):
    """每个字节位置都切开，并显式覆盖长度低/高位、校验和与版本字段字节。"""
    raw, fields, errs, spans = cases.stream(case, seed)
    exp = expect_of(fields)
    exp["errors"] = errs
    n = len(raw)
    for o in range(1, n):
        verify(core.parse(chunks_at(raw, [o])), exp, "%s/cut@%d" % (case, o))
    # 多帧拼接：切在帧尾、载荷中间、帧头中间
    for start, ps, end in spans:
        for o in (start, ps, ps + 1, end - 1):
            if 1 <= o < n:
                verify(core.parse(chunks_at(raw, [o])), exp,
                       "%s/span@%d" % (case, o))
    print("boundaries=%s offsets=%d frames=%d ok" % (case, n - 1, len(spans)))


def degenerate():
    zeros = expect_of([])
    zeros["errors"] = []
    for tag, parts in (("空流", []), ("空片段", [b""]), ("全空片段", [b"", b"", b""])):
        verify(core.parse(parts), zeros, tag)
        verify(witness.parse(parts), zeros, tag, "只读参照")
    # 零长载荷
    raw = cases.header_only(1, 0, 0, 0)
    exp = expect_of([])
    exp["errors"] = [(40002, 0)]
    verify(core.parse([raw]), exp, "零长载荷")
    verify(witness.parse([raw]), exp, "零长载荷", "只读参照")
    # 只有帧头
    raw = cases.header_only(4, 64, 0, 0)
    exp = expect_of([])
    exp["errors"] = [(40005, 0)]
    verify(core.parse([raw]), exp, "只有帧头")
    verify(witness.parse([raw]), exp, "只有帧头", "只读参照")
    # 帧头只有一半
    for cut in (1, 2, 5, 6, 9):
        head = cases.header_only(4, 13, 0, 0)[:cut]
        exp = expect_of([])
        exp["errors"] = [(40005, 0)]
        verify(core.parse([head]), exp, "头部截断%d" % cut)
        verify(witness.parse([head]), exp, "头部截断%d" % cut, "只读参照")


def error_contract():
    good = cases.frame(1, 1, 1, 1.0)
    one = (1, 1, 1.0, 0)
    tails = cases.header_only(4, 100, 0, 0) + b"\x01" * 40
    fixtures = [
        ("40001", b"\x05" + good, [one], [(40001, 0)], "未识别版本只消费 1 字节"),
        ("40001b", b"\x00\x03" + good, [one], [(40001, 0), (40001, 1)],
         "连续两个坏版本字节"),
        ("40002", cases.header_only(2, 9000, 0, 0) + good, [one], [(40002, 0)],
         "长度越界只消费头部"),
        ("40002b", cases.header_only(1, 12, 0, 0) + good, [one], [(40002, 0)],
         "长度小于最小载荷"),
        ("40003", cases.frame(4, 2, 50, 3.0, 4, pad=1) + good, [one], [(40003, 0)],
         "版本填充非零"),
        ("40003b", cases.frame(1, 7, 51, 3.0) + good, [one], [(40003, 0)], "帧种类越界"),
        ("40003c", cases.frame(2, 1, 52, 3.0, 4) + good, [one], [(40003, 0)],
         "定长帧带尾随字节"),
        ("40004", cases.frame(2, 2, 53, 3.0, 6, crc_delta=1) + good, [one], [(40004, 0)],
         "校验和不符"),
        ("40005", tails, [], [(40005, 0)], "载荷截断到流尾结束"),
        ("40005b", good[:7], [], [(40005, 0)], "头部截断"),
        ("order", cases.frame(1, 2, 54, 9.0, 4, crc_delta=1) + good, [one],
         [(40004, 0)], "坏帧之后的好帧照常解出"),
        ("good-then-bad", good + good + cases.frame(1, 7, 55, 9.0), [one, one],
         [(40003, 40)], "两条好帧之后报一次"),
    ]
    for tag, raw, fields, errs, note in fixtures:
        exp = expect_of(fields)
        exp["errors"] = errs
        verify(core.parse([raw]), exp, tag)
        verify(witness.parse([raw]), exp, tag, "只读参照")
        verify(core.parse([raw[i:i + 1] for i in range(len(raw))]), exp, tag + "/byte")
        verify(witness.parse([raw[i:i + 1] for i in range(len(raw))]), exp,
               tag + "/byte", "只读参照")
    # 同一帧命中多条只记一条
    dup = cases.frame(4, 2, 61, 1.0, 2, pad=1, crc_delta=1) + good
    got = core.parse([dup])
    if len(got["errors"]) != 1 or got["errors"][0][0] != 40003:
        fail("同一帧命中多条时应只记 40003 一条，实际 %r" % (got["errors"],))
    if got["n"] != 1:
        fail("坏帧之后的好帧未解出")
    raw, fields, errs, _spans = cases.stream("errors", 7)
    exp = expect_of(fields)
    exp["errors"] = errs
    verify(core.parse([raw]), exp, "errors-chain")
    verify(witness.parse([raw]), exp, "errors-chain", "只读参照")
    if len(errs) < 6:
        fail("畸形构造少于六类")
    print("errors=6 类 + 去重 + 坏帧续解 ok")


def golden_table():
    if len(golden.TABLE) < 8:
        fail("期望值表条目不足")
    for entry in golden.TABLE:
        exp = {"n": entry["n"], "fixed": entry["fixed"],
               "variable": entry["variable"], "value_sum": entry["total"],
               "seq_xor": entry["seq_xor"], "tail_bytes": entry["tail_bytes"],
               "errors": [(c, o) for c, o in entry["errors"]], "_cond": 0.0}
        verify(core.parse([entry["data"]]), exp, "表/%s" % entry["name"])
        verify(witness.parse([entry["data"]]), exp, "表/%s" % entry["name"], "只读参照")
        verify(exact(entry["data"]), exact(entry["data"]), "表/%s/整块" % entry["name"])
    print("golden=%d 条期望值表 ok" % len(golden.TABLE))


def versions():
    for case in ("v1", "v2", "v4", "mixed", "tiny"):
        matrix(case, 11)
    matrix("long", 5, bytewise=False)
    raw, fields, errs, _spans = cases.stream("mixed", 5)
    exp = expect_of(fields)
    exp["errors"] = errs
    first = core.parse([raw])
    for k in range(4):
        again = core.parse([raw])
        verify(again, exp, "mixed/round%d" % k)
        if again != first:
            fail("同一实例连续处理同一输入结果不一致（第 %d 轮）" % k)
    other, ofields, oerrs, _spans = cases.stream("v2", 9)
    a1 = core.parse([raw])
    core.parse([other])
    if core.parse([raw]) != a1:
        fail("两次调用之间状态未复位")
    print("versions=v1/v2/v4 混排、切换复位 ok")


def precision():
    for case in ("numeric", "cancel"):
        raw, fields, errs, _spans = cases.stream(case, 3)
        exp = expect_of(fields)
        exp["errors"] = errs
        n = len(raw)
        for tag, parts in (("whole", [raw]),
                           ("byte", [raw[i:i + 1] for i in range(n)]),
                           ("random", chunks_at(raw, [3, n // 2, n - 2]))):
            verify(core.parse(parts), exp, "%s/%s" % (case, tag))
            verify(witness.parse(parts), exp, "%s/%s" % (case, tag), "只读参照")
        if exp["n"] != len(fields):
            fail("病态帧未全部解出")
    print("precision=1e-12（极端尺度与近抵消）ok")


def peak_of(fn):
    tracemalloc.start()
    tracemalloc.reset_peak()
    r = fn()
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return r, peak


def resources():
    tiers = (("4KB", cases.flat(max(4 * 1024 // 224, 4), tail=200)[0]),
             ("1MB", cases.flat((1 << 20) // 224, tail=200)[0]),
             ("4MB", cases.flat((4 << 20) // 224, tail=200)[0]))
    for name, blob in tiers:
        core.reset_stats()
        got, peak = peak_of(lambda: core.parse([blob]))
        st = core.stats()
        if peak > MEM_MAX:
            fail("%s 单次调用新增堆峰值 %d 字节超过 %d" % (name, peak, MEM_MAX))
        if st.get("staging", 0) > STAGE_MAX:
            fail("%s 暂存峰值 %d 字节超过 %d" % (name, st["staging"], STAGE_MAX))
        if st.get("bytes", 0) != len(blob):
            fail("%s 已消费字节 %r != %d" % (name, st.get("bytes"), len(blob)))
        if st.get("frames", 0) != got["n"]:
            fail("%s 自报帧数与返回值不一致" % name)
        exp = exact(blob)
        verify(got, exp, "%s/资源档" % name)
        if got["n"] < 2:
            fail("%s 档帧数过少" % name)
        # 小块再按逐字节喂入，暂存上限同样适用
        if len(blob) <= (1 << 20):
            core.reset_stats()
            verify(core.parse([blob[j:j + 1] for j in range(len(blob))]), exp,
                   "%s/逐字节" % name)
            if core.stats().get("staging", 0) > STAGE_MAX:
                fail("%s 逐字节喂入暂存峰值超过 %d" % (name, STAGE_MAX))
    print("resources=4KB/1MB/4MB 峰值≤%d 暂存≤%d ok" % (MEM_MAX, STAGE_MAX))


def performance():
    raw8, n8 = cases.flat(256, tail=200)
    raw80, n80 = cases.flat(2560, tail=200)
    exp8 = exact(raw8)
    tb, tn = best_pair(lambda: witness.parse([raw8]), lambda: core.parse([raw8]))
    verify(core.parse([raw8]), exp8, "性能档")
    ratio = tb / max(tn, 1e-9)
    rate8 = n8 / tn
    if ratio < ACCEL:
        fail("吞吐只有只读参照的 %.2f 倍（参照 %.3f ms，当前 %.3f ms）"
             % (ratio, tb * 1e3, tn * 1e3))
    if rate8 < 400000:
        fail("单核每秒只有 %.0f 帧（应不少于 400000）" % rate8)
    core.parse([raw8])
    core.parse([raw80])
    t_small, t_big = per_unit_pair(lambda: core.parse([raw8]),
                                   lambda: core.parse([raw80]), n8, n80)
    if t_big > (1.0 + DROP) * t_small:
        fail("规模放大 10 倍后每帧耗时从 %.1f ns 涨到 %.1f ns（超过 %.0f%%）"
             % (t_small * 1e9, t_big * 1e9, DROP * 100))
    print("performance=%.1fx frames_per_s=%.0f scale10=%.1f->%.1f ns ok"
          % (ratio, rate8, t_small * 1e9, t_big * 1e9))


def stability():
    docs = []
    for case in ("v1", "v2", "v4", "mixed"):
        raw, fields, errs, _spans = cases.stream(case, 31)
        exp = expect_of(fields)
        exp["errors"] = errs
        docs.append((raw, exp))
    errors = []
    barrier = threading.Barrier(8)

    def work(k):
        try:
            barrier.wait()
            for r in range(2):
                raw, exp = docs[(k + r) % len(docs)]
                verify(core.parse(chunks_at(raw, [len(raw) // 3, 2 * len(raw) // 3])),
                       exp, "并发%d" % k)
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
    for raw, exp in docs:
        verify(core.parse([raw[i:i + 1] for i in range(len(raw))]), exp, "并发后复算")
    print("stability threads=8 cases=%d ok" % len(docs))


def main():
    # 一、切分矩阵：逐字节、对折、四段、随机 1000 组、每个字段边界
    for case, seed in (("mixed", 15), ("tiny", 19), ("errors", 17), ("bulk", 23)):
        matrix(case, seed)
    field_boundaries("tiny", 19)
    field_boundaries("mixed", 15)
    degenerate()
    random_matrix("mixed", 15, groups=1000)
    random_matrix("numeric", 3, groups=200)

    # 二、版本混排、错误码契约、期望值表、病态数值
    versions()
    error_contract()
    golden_table()
    precision()

    # 三、资源、性能与稳定性
    resources()
    performance()
    stability()

    # 四、工具链
    import bench
    bench.main()
    print("OK framecrc")
    sys.exit(0)


if __name__ == "__main__":
    main()
