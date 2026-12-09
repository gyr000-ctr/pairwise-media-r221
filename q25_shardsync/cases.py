
"""分片构造（按种子生成；验收侧另有未公开的畸形构造）。

一个分片是一段字节：每 10 字节一条更新，前 2 字节是元素下标（u16 小端，小于 1024），
随后 8 字节是本机小端 f64 取值。
"""
import array
import os
import random

DIM = 1024
PUBLIC = ("one", "few", "many", "overlap", "cancel", "scale", "unique",
          "empty", "bulk", "wide")

if os.sys.byteorder != "little":  # 语料与入口都按本机字节序解释
    raise RuntimeError("本机不是小端")


def _rec(idx, val):
    return (int(idx) & 0xFFFF).to_bytes(2, "little") + array.array("d", [val]).tobytes()


def _pack(recs):
    return b"".join(_rec(i, v) for i, v in recs)


def shards(case="few", seed=7):
    """返回 (分片列表, 更新条数, 最大下标)。"""
    rnd = random.Random(seed)
    if case == "empty":
        return [], 0, -1
    if case == "one":
        recs = [(3, 8.0), (7, -0.5), (11, 0.25), (3, 2.0)]
        return [_pack(recs)], len(recs), 11
    if case == "unique":
        # 每个元素只出现一次，且只有一个元素的绝对值明显最大
        recs = [(i, 0.5 + 0.25 * (i % 5)) for i in range(64) if i != 9]
        recs.append((9, -40.0))
        return [_pack(recs)], len(recs), 63
    if case == "cancel":
        recs = [(0, 1e16), (0, 1.0), (0, -1e16), (1, 5.0), (1, -2.0),
                (2, 1e16), (2, -1e16), (3, 0.125), (3, 0.25), (3, -0.375)]
        return [_pack(recs)], len(recs), 3
    if case == "scale":
        recs = [(0, 1e150), (1, -1e150), (2, 5e149), (3, -5e149),
                (4, 1e100), (5, -1e100), (6, 1e-150), (7, -1e-150)]
        return [_pack(recs)], len(recs), 7
    if case == "few":
        parts = []
        base = 0
        for k in range(5):
            recs = [(rnd.randrange(DIM), rnd.gauss(0.0, 1.0)) for _ in range(17)]
            parts.append(_pack(recs))
            base += len(recs)
        return parts, base, DIM - 1
    if case == "many":
        parts = []
        total = 0
        for k in range(64):
            recs = [(rnd.randrange(DIM), rnd.gauss(0.0, 1.0))
                    for _ in range(1 + k % 5)]
            parts.append(_pack(recs))
            total += len(recs)
        return parts, total, DIM - 1
    if case == "overlap":
        # 所有分片都写同一小批元素，且绝对值最大的元素唯一
        parts = []
        recs = [(k, 0.5) for k in range(16)]
        recs[5] = (5, 12.0)
        parts.append(_pack(recs))
        for s in range(8):
            parts.append(_pack([(k, 0.125 * (s + 1)) for k in range(16)]))
        return parts, 16 * 9, 15
    if case == "bulk":
        recs = [(rnd.randrange(DIM), rnd.gauss(0.0, 1.0)) for _ in range(8192)]
        recs[0] = (500, 30.0)
        return _split(recs, 4096), len(recs), DIM - 1
    if case == "wide":
        recs = [(rnd.randrange(DIM), rnd.gauss(0.0, 1.0)) for _ in range(81920)]
        recs[0] = (500, 30.0)
        return _split(recs, 6304), len(recs), DIM - 1
    raise ValueError(case)


def _split(recs, per):
    """把一个更新流切成每片不超过 per 条的分片（per 条不超过 6553 条）。"""
    parts = []
    for i in range(0, len(recs), per):
        parts.append(_pack(recs[i:i + per]))
    return parts


def sized(count, seed=3):
    """规模档用：count 条更新切成若干分片。"""
    rnd = random.Random(seed)
    parts = []
    left = count
    while left > 0:
        k = 4096 if 4096 < left else left
        recs = [(rnd.randrange(DIM), rnd.gauss(0.0, 1.0)) for _ in range(k)]
        parts.append(_pack(recs))
        left -= k
    return parts, count
