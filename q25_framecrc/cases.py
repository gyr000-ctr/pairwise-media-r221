
"""帧流构造（按种子生成；验收侧另有未公开的畸形构造）。

一帧 = 头部 + 载荷：
  ver      1 字节，取值 1、2、4，表示版本字段宽 w 为 1、2、4 字节；
           宽 w 时其后 w-1 个填充字节必须为 0
  rec_len  2 字节 LE，载荷字节数，合法区间 13..8192
  crc      4 字节 LE，载荷的 adler32
  载荷     kind 1 字节（1 定长、2 变长）、seq 4 字节 LE、value 8 字节 LE 浮点、
           随后 rec_len-13 个尾随字节；kind 为 1 时载荷恰好 13 字节
"""
import random
import struct
import zlib

MIN_PAY = 13
CAP = 8192
WIDTH = {1: 1, 2: 2, 4: 4}
PUBLIC = ("v1", "v2", "v4", "mixed", "tiny", "numeric", "cancel",
          "long", "errors", "bulk", "huge", "empty")

_U16 = struct.Struct("<H")
_U32 = struct.Struct("<I")
_D = struct.Struct("<d")


def body(kind=1, seq=0, value=0.0, tail=0, fill=0x5A):
    return (bytes([kind]) + _U32.pack(seq & 0xFFFFFFFF)
            + _D.pack(float(value)) + bytes([fill]) * tail)


def frame(ver=1, kind=1, seq=0, value=0.0, tail=0, crc_delta=0,
          rec_len=None, pad=0, payload=None):
    """拼一帧；rec_len/pad/crc_delta 用来造假。"""
    w = WIDTH[ver]
    if payload is None:
        payload = body(kind, seq, value, tail)
    ln = len(payload) if rec_len is None else rec_len
    crc = (zlib.adler32(payload) + crc_delta) & 0xFFFFFFFF
    return (bytes([ver]) + bytes([pad]) * (w - 1) + _U16.pack(ln & 0xFFFF)
            + _U32.pack(crc) + payload)


def header_only(ver=1, rec_len=MIN_PAY, pad=0, crc=0):
    """只拼头部（不跟载荷），用于长度越界 / 截断构造。"""
    w = WIDTH[ver]
    return (bytes([ver]) + bytes([pad]) * (w - 1) + _U16.pack(rec_len & 0xFFFF)
            + _U32.pack(crc & 0xFFFFFFFF))


def flat(count, tail=200, value=0.5, ver=1, kind=2, seq0=0):
    """规模档用：count 条同构帧，返回 (字节串, 条数)。"""
    one = frame(ver, kind, seq0, value, tail)
    return one * count, count


def stream(case="mixed", seed=7):
    """返回 (字节串, 已接受帧字段表, 期望错误表, 帧布局表)。

    字段表元素：(kind, seq, value, tail_len)。
    错误表元素：(码, 该帧起始偏移)。
    布局表元素：(帧起点, 载荷起点, 帧终点)。
    """
    rnd = random.Random(seed)
    parts = []
    fields = []
    errors = []
    spans = []
    pos = [0]

    def push(raw, field=None, err=None, pay_at=None):
        if err is not None:
            errors.append((err, pos[0]))
        start = pos[0]
        parts.append(raw)
        pos[0] += len(raw)
        if field is not None:
            fields.append(field)
        if pay_at is not None:
            spans.append((start, start + pay_at, pos[0]))

    if case == "empty":
        return b"", [], [], []

    if case == "v1":
        for i in range(12):
            v = rnd.uniform(-2.0, 2.0)
            push(frame(1, 1, i + 1, v), (1, i + 1, v, 0), None, 7)
    elif case == "v2":
        for i in range(10):
            tail = rnd.randint(0, 96)
            v = rnd.uniform(-4.0, 4.0)
            push(frame(2, 2, 600 + i, v, tail), (2, 600 + i, v, tail), None, 8)
    elif case == "v4":
        for i in range(8):
            tail = rnd.randint(0, 160)
            v = rnd.uniform(-6.0, 6.0)
            push(frame(4, 2, 900 + i, v, tail), (2, 900 + i, v, tail), None, 10)
    elif case == "mixed":
        for i in range(18):
            ver = (1, 2, 4)[i % 3]
            kind = 1 if i % 4 == 0 else 2
            tail = 0 if kind == 1 else rnd.randint(0, 120)
            v = rnd.uniform(-3.0, 3.0)
            push(frame(ver, kind, 1000 + 7 * i, v, tail),
                 (kind, 1000 + 7 * i, v, tail), None, ver + 6)
    elif case == "tiny":
        for i, (ver, kind) in enumerate(((1, 1), (2, 2), (4, 1))):
            v = 1.5 - i
            tail = 0 if kind == 1 else 5
            push(frame(ver, kind, 10 + i, v, tail), (kind, 10 + i, v, tail),
                 None, ver + 6)
    elif case == "numeric":
        vals = (1e150, -1e150, 5e149, 1e16, 1.0, -1e16, 5e-324, -5e-324, 1e-300)
        for i, v in enumerate(vals):
            ver = (1, 2, 4)[i % 3]
            tail = 3 * (i % 5)
            push(frame(ver, 2, i + 1, v, tail), (2, i + 1, v, tail), None, ver + 6)
    elif case == "cancel":
        vals = ((1e16, 0), (1.0, 0), (-1e16, 0), (3.0, 2),
                (1e16, 0), (-1e16, 0), (1e-16, 1), (0.0, 0))
        for i, (v, tail) in enumerate(vals):
            ver = (2, 4)[i % 2]
            push(frame(ver, 2, 40 + i, v, tail), (2, 40 + i, v, tail), None, ver + 6)
    elif case == "long":
        push(frame(1, 2, 71, 0.25, CAP - MIN_PAY), (2, 71, 0.25, CAP - MIN_PAY), None, 7)
        push(frame(4, 2, 72, -0.5, CAP - MIN_PAY), (2, 72, -0.5, CAP - MIN_PAY), None, 10)
    elif case == "bulk":
        for i in range(64):
            tail = 8 + (i % 7) * 56
            v = 0.25 * (i % 5)
            push(frame((1, 2, 4)[i % 3], 2, i, v, tail), (2, i, v, tail), None,
                 (1, 2, 4)[i % 3] + 6)
    elif case == "huge":
        for i in range(512):
            push(frame(1, 2, i, 0.25, CAP - MIN_PAY), (2, i, 0.25, CAP - MIN_PAY),
                 None, 7)
    elif case == "errors":
        def good(i):
            return frame(1, 1, i, 1.0 + i), (1, i, 1.0 + i, 0)
        push(*good(1), pay_at=7)
        push(b"\x03", None, 40001)
        push(*good(2), pay_at=7)
        push(header_only(2, rec_len=9000), None, 40002)
        push(*good(3), pay_at=7)
        push(frame(4, 2, 50, 3.0, 4, pad=0x01), None, 40003)
        push(*good(4), pay_at=7)
        push(frame(1, 7, 51, 4.0), None, 40003)
        push(*good(5), pay_at=7)
        push(frame(2, 2, 52, 5.0, 4, crc_delta=1), None, 40004)
        push(*good(6), pay_at=7)
        push(frame(1, 1, 53, 6.0, 4), None, 40003)
        push(*good(7), pay_at=7)
        push(header_only(4, rec_len=100, crc=7), None, 40005)
    else:
        raise ValueError(case)
    return b"".join(parts), fields, errors, spans
