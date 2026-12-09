"""带校验和的帧流任意切分解析（现象：一条坏帧之后，后面整段好帧全解不出）。

线格式见 cases.py 的模块说明。错误码：
  40001 版本字节不支持：取值不是 1、2、4；只消费该字节，后续字节按新帧继续
  40002 载荷长度越界：不在 13..8192；只消费头部
  40003 字段非法：版本字段填充非零、帧种类不在 1、2、定长帧的载荷不是 13 字节；
        消费整帧
  40004 校验和不符：载荷 adler32 与头部记录不一致；消费整帧
  40005 流尾残帧：流结束时当前帧的头部或载荷不足；报在该帧起点并终止
同一帧命中多条时按 40002、40003、40004 的顺序取第一条；坏帧之后的好帧必须照常解出。

实现要点：
  * 纯流式状态机：头部最多 10 字节、载荷前缀最多 13 字节，二者共用一块 128 字节
    的暂存区（thread-local，跨调用复用），载荷其余字节边到边喂 adler32，不落缓冲；
  * 校验和用 zlib.adler32 增量链接，跨任意切分结果与整块一致；
  * 取值合计用 Neumaier 补偿求和，仅两个标量状态，不分配容器；
  * 每帧只在整块可解时直接按 memoryview 原地读字段，避免载荷复制。
"""
import struct
import threading
import zlib

MIN_PAY = 13
CAP = 8192
WIDTH = {1: 1, 2: 2, 4: 4}
_STAGE_CAP = 128

# 按版本宽度整块解出头部：ver 之后是 w-1 个填充字节、2 字节长度、4 字节校验和
_H1 = struct.Struct("<BHI").unpack_from
_H2 = struct.Struct("<BBHI").unpack_from
_H4 = struct.Struct("<BBBBHI").unpack_from
_P13 = struct.Struct("<BId").unpack_from
_A32 = zlib.adler32
_W = WIDTH.get

_TH = threading.local()

_STATS = {"bytes": 0, "staging": 0, "frames": 0}


def reset_stats():
    _STATS["bytes"] = 0
    _STATS["staging"] = 0
    _STATS["frames"] = 0


def stats():
    """返回本模块计数器：已消费字节数、暂存区峰值字节数、已接受帧数。"""
    return dict(_STATS)


def parse(chunks):
    """chunks: 可迭代的字节片段（任意切分，每片可为空）。

    返回 {"n", "fixed", "variable", "value_sum", "seq_xor", "tail_bytes", "errors"}：
    已接受帧数、定长帧数、变长帧数、取值之和、序号异或、尾随字节总数，
    以及 [(错误码, 帧起始偏移), ...]。
    """
    errs = []
    n = nfix = nvar = 0
    xor = 0
    tails = 0
    # Neumaier 补偿求和：s 为和，c 为补偿
    s = 0.0
    c = 0.0

    base = 0            # 本片段之前已消费的字节数
    st = 0              # 0 = 等头部，1 = 载荷未读完
    hf = 0              # 头部暂存字节数
    pf = 0              # 载荷前缀（前 13 字节）暂存字节数
    rem = 0             # 当前帧余下未消费的载荷字节数
    adler = 1
    w = 0
    ln = 0
    crc = 0
    padbad = False
    fs = 0              # 当前帧起始的绝对偏移
    peak = 0            # 暂存峰值（字节）

    stg = getattr(_TH, "stage", None)
    if stg is None:
        stg = bytearray(_STAGE_CAP)
        _TH.stage = stg

    for chunk in chunks:
        L = len(chunk)
        if L == 0:
            continue
        mv = memoryview(chunk)
        pos = 0
        while pos < L:
            if st == 1:
                # ---- 载荷续读 ----
                avail = L - pos
                if avail >= rem:
                    if pf < 13:
                        take = 13 - pf
                        stg[pf:pf + take] = mv[pos:pos + take]
                        pf = 13
                    if padbad:
                        errs.append((40003, fs))
                        pos += rem
                        rem = 0
                        st = 0
                        continue
                    adler = _A32(mv[pos:pos + rem], adler)
                    pos += rem
                    rem = 0
                    st = 0
                    if adler != crc:
                        errs.append((40004, fs))
                        continue
                    kind, seq, val = _P13(stg, 0)
                    if kind == 1:
                        if ln != 13:
                            errs.append((40003, fs))
                            continue
                        nfix += 1
                    elif kind == 2:
                        nvar += 1
                    else:
                        errs.append((40003, fs))
                        continue
                    n += 1
                    xor ^= seq
                    tails += ln - 13
                    t = s + val
                    if abs(s) >= abs(val):
                        c += (s - t) + val
                    else:
                        c += (val - t) + s
                    s = t
                else:
                    # 本片段未读完载荷
                    if not padbad:
                        adler = _A32(mv[pos:L], adler)
                    if pf < 13:
                        take = 13 - pf
                        if take > avail:
                            take = avail
                        stg[pf:pf + take] = mv[pos:pos + take]
                        pf += take
                        if pf > peak:
                            peak = pf
                    rem -= avail
                    pos = L
                continue

            # ---- 等头部 ----
            if hf == 0:
                b = mv[pos]
                w = _W(b)
                if w is None:
                    errs.append((40001, base + pos))
                    pos += 1
                    continue
                fs = base + pos
                hlen = w + 6
                if L - pos >= 10:
                    # 头部完整落在本片段内：原地解析
                    if w == 1:
                        _v, ln, crc = _H1(mv, pos)
                        padbad = False
                    elif w == 2:
                        _v, p1, ln, crc = _H2(mv, pos)
                        padbad = p1 != 0
                    else:
                        _v, p1, p2, p3, ln, crc = _H4(mv, pos)
                        padbad = (p1 | p2 | p3) != 0
                    pos += hlen
                else:
                    # 片段尾部不足一个最宽头部：先暂存（只暂存到本帧头部长）
                    stg[0] = b
                    take = hlen - 1
                    if take > L - pos - 1:
                        take = L - pos - 1
                    if take:
                        stg[1:1 + take] = mv[pos + 1:pos + 1 + take]
                    hf = 1 + take
                    pos += 1 + take
                    if hf > peak:
                        peak = hf
                    if hf < hlen:
                        break
                    if w == 1:
                        _v, ln, crc = _H1(stg, 0)
                        padbad = False
                    elif w == 2:
                        _v, p1, ln, crc = _H2(stg, 0)
                        padbad = p1 != 0
                    else:
                        _v, p1, p2, p3, ln, crc = _H4(stg, 0)
                        padbad = (p1 | p2 | p3) != 0
                    hf = 0
            else:
                # 续读暂存的头部
                need = w + 6 - hf
                take = L - pos
                if take > need:
                    take = need
                stg[hf:hf + take] = mv[pos:pos + take]
                hf += take
                pos += take
                if hf > peak:
                    peak = hf
                if hf < w + 6:
                    break
                if w == 1:
                    _v, ln, crc = _H1(stg, 0)
                    padbad = False
                elif w == 2:
                    _v, p1, ln, crc = _H2(stg, 0)
                    padbad = p1 != 0
                else:
                    _v, p1, p2, p3, ln, crc = _H4(stg, 0)
                    padbad = (p1 | p2 | p3) != 0
                hf = 0

            if ln < MIN_PAY or ln > CAP:
                # 长度越界：只消费头部，载荷字节留给下一帧
                errs.append((40002, fs))
                continue

            # ---- 载荷（头部已消费，pos 指向本片段内的首个载荷字节）----
            avail = L - pos
            if avail >= ln:
                if padbad:
                    errs.append((40003, fs))
                    pos += ln
                    continue
                adler = _A32(mv[pos:pos + ln], 1)
                if adler != crc:
                    errs.append((40004, fs))
                    pos += ln
                    continue
                kind, seq, val = _P13(mv, pos)
                pos += ln
                if kind == 1:
                    if ln != 13:
                        errs.append((40003, fs))
                        continue
                    nfix += 1
                elif kind == 2:
                    nvar += 1
                else:
                    errs.append((40003, fs))
                    continue
                n += 1
                xor ^= seq
                tails += ln - 13
                t = s + val
                if abs(s) >= abs(val):
                    c += (s - t) + val
                else:
                    c += (val - t) + s
                s = t
            else:
                # 载荷跨片段：前缀暂存，其余流式喂 adler
                if not padbad:
                    adler = _A32(mv[pos:L], 1)
                p = 13 if avail >= 13 else avail
                stg[0:p] = mv[pos:pos + p]
                pf = p
                if p > peak:
                    peak = p
                rem = ln - avail
                st = 1
                pos = L

        base += L

    if st == 1 or hf:
        errs.append((40005, fs))

    total = s + c if c else s
    _STATS["bytes"] = base
    _STATS["frames"] = n
    if peak > _STATS["staging"]:
        _STATS["staging"] = peak
    return {"n": n, "fixed": nfix, "variable": nvar, "value_sum": total,
            "seq_xor": xor, "tail_bytes": tails, "errors": errs}
