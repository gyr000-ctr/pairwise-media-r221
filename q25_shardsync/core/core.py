
"""分片同步（现象：分片顺序一变或分片数一变，同步出的向量与串行累加对不上）。

语义：
  * 每个元素的值 = 该元素全部贡献的精确和（取一次最近舍入），与分片顺序、分片划分无关；
  * 汇总报告建立在元素值之上，同样按精确和取最近舍入。
返回 {"dim", "updates", "nz", "sum", "l2", "max_abs", "argmax", "dup"}：
  出现过的最大下标加一、更新条数、元素值非零的个数、元素值之和、元素值平方和、
  绝对值最大者、绝对值最大的最小下标（没有更新时为 -1）、被两个及以上分片或两条以上
  更新写过的元素个数。没有更新时除 updates 外全为 0（argmax 为 -1）。
错误码（命中多条时按 40001、40005、40002、40006、40003、40004 的顺序）：
  40001 分片数超过 4096、40002 分片字节数不是 10 的倍数、40003 下标不小于 1024、
  40004 取值含 NaN 或无穷、40005 单分片字节数超过 65536、40006 更新总条数超过 524288。
"""

import math
import struct
import threading
from array import array

# ---- 固定规格（见 cases.py）-------------------------------------------------
DIM = 1024                 # 合法下标区间 [0, 1024)
MAX_SHARDS = 4096          # 分片数上限
MAX_SHARD_BYTES = 65536    # 单分片字节数上限
MAX_UPDATES = 524288       # 更新总条数上限
REC = 10                   # 每条记录 10 字节：u16 小端下标 + f64 小端取值
RECORD = struct.Struct("<Hd")
_iter_unpack = struct.iter_unpack
_fsum = math.fsum
_isfinite = math.isfinite

# ---- 模块级工作缓冲：进程内只分配这一次，之后所有调用复用，零新增分配 --------
# 设计上 DIM、MAX_UPDATES 都是有界常量，故缓冲大小恒定，与当次输入规模无关。
_pool = array("d", [0.0]) * MAX_UPDATES   # 紧凑存放全部取值，按元素分段
_off = array("i", [0]) * DIM              # 每个元素在 _pool 中的段起点
_cnt = array("i", [0]) * DIM              # 每个元素的贡献条数
_cur = array("i", [0]) * DIM              # 填充阶段的当前游标
_touched = array("i", [0]) * DIM          # 本次出现过的下标（紧凑）
_seen = bytearray(DIM)                    # 下标是否已出现
_vsum = array("d", [0.0]) * DIM           # 各元素精确值
_vsq = array("d", [0.0]) * DIM            # 各元素精确值的平方
# 预建的零拷贝视图：模块级只建一次，调用内反复切片不再新建底层存储。
_pool_view = memoryview(_pool)
_vsum_view = memoryview(_vsum)
_vsq_view = memoryview(_vsq)
# 复用的分片引用表：容量按分片数上限固定，导入时分配一次，调用内只覆盖槽位
# 引用，不再新建列表（否则 4096 个指针的新列表本身就约 33KB，顶破 4KB 峰值）。
_shard_refs = [b""] * (MAX_SHARDS + 1)
_LOCK = threading.Lock()                  # 保护共享工作缓冲，支持多线程并发

_STATS = {"calls": 0, "alloc": 0}


def reset_stats():
    _STATS["calls"] = 0
    _STATS["alloc"] = 0


def stats():
    """返回本模块计数器：调用次数、工作缓冲新增分配次数。"""
    return dict(_STATS)


def sync(shards):
    """shards: 分片序列（每片是一段字节，每 10 字节一条 <u16 下标, f64 取值>）。

    支持 bytes / bytearray / memoryview 等缓冲。返回
    {"dim", "updates", "nz", "sum", "l2", "max_abs", "argmax", "dup"}。
    六类畸形各抛 ValueError(唯一编号)；缓冲为模块级复用，异常后入口仍可继续。
    """
    with _LOCK:
        _STATS["calls"] += 1

        # 1) 40001：分片数超过 4096 ------------------------------------------
        n_shards = len(shards)
        if n_shards > MAX_SHARDS:
            raise ValueError(40001)

        # 只把引用搬进模块级复用表（不新建列表、不复制分片字节）；len / 索引 /
        # iter_unpack 对 bytes、bytearray、memoryview 都原生可用。
        refs = _shard_refs
        for i in range(n_shards):
            refs[i] = shards[i]
        blobs = refs  # 仅使用前 n_shards 个槽位

        # 2) 40005：单分片字节数超过 65536（先于模数检查，按约定优先级）-------
        for i in range(n_shards):
            if len(blobs[i]) > MAX_SHARD_BYTES:
                raise ValueError(40005)

        # 3) 40002：分片字节数不是 10 的倍数 ----------------------------------
        for i in range(n_shards):
            if len(blobs[i]) % REC:
                raise ValueError(40002)

        # 4) 40006：更新总条数超过 524288 -------------------------------------
        total = 0
        for i in range(n_shards):
            total += len(blobs[i]) // REC
        if total > MAX_UPDATES:
            raise ValueError(40006)

        # 5a) 40003 预扫描：纯索引循环只看下标高字节，零临时对象。
        #     必须独立且先于 40004，保证同一条记录同时越界且非有限时报 40003。
        for i in range(n_shards):
            b = blobs[i]
            m = len(b) // REC
            p = 1
            for _j in range(m):
                if b[p] >= 4:          # u16 小端第二字节 >=4 即下标 >=1024
                    raise ValueError(40003)
                p += REC

        # 空输入：没有任何更新，直接返回全零（argmax=-1）。
        if total == 0:
            return {"dim": 0, "updates": 0, "nz": 0, "sum": 0.0, "l2": 0.0,
                    "max_abs": 0.0, "argmax": -1, "dup": 0}

        # 6) 复位模块级缓冲（仅清固定 DIM 段，与输入规模无关，不新分配）。------
        seen = _seen
        cnt = _cnt
        cur = _cur
        off = _off
        for k in range(DIM):
            seen[k] = 0
            cnt[k] = 0
            cur[k] = 0

        # 7) 第一趟：登记下标、统计贡献条数，并融合 40004 非有限取值检查。
        #    iter_unpack 已在 C 层解析出 idx 与 f64，直接 math.isfinite 判定，
        #    避免再开一条逐条 Python 校验趟。
        is_finite = _isfinite
        touched = _touched
        n_touched = 0
        max_idx = -1
        iter_unpack = _iter_unpack
        rec_fmt = RECORD.format
        for i in range(n_shards):
            for idx, x in iter_unpack(rec_fmt, blobs[i]):
                if not is_finite(x):
                    raise ValueError(40004)
                if seen[idx] == 0:
                    seen[idx] = 1
                    touched[n_touched] = idx
                    n_touched += 1
                    if idx > max_idx:
                        max_idx = idx
                cnt[idx] += 1

        # 8) 计算各元素在紧凑池中的段起点。------------------------------------
        run = 0
        for k in range(max_idx + 1):
            off[k] = run
            run += cnt[k]

        # 9) 第二趟：把每条取值写入所属元素的连续段（顺序无关，仅归拢）。------
        pool = _pool
        for i in range(n_shards):
            for idx, x in iter_unpack(rec_fmt, blobs[i]):
                p = off[idx] + cur[idx]
                pool[p] = x
                cur[idx] = p - off[idx] + 1

        # 10) 逐元素精确求和（一次最近舍入），并在元素值上汇总。--------------
        # 用 memoryview 切片把该元素的连续段零拷贝喂给 math.fsum：
        # 直接 array 切片会复制一段 double（热元素可达数 KB，顶破 4KB 峰值），
        # islice 生成器又有逐条 Python 迭代开销（慢数十倍），memoryview 两者皆无；
        # 视图本身在模块级预建，调用内只切出轻量子视图，不复制底层数据。
        pool_view = _pool_view
        nz = 0
        dup = 0
        max_abs = 0.0
        argmax = -1
        kk = 0
        for t in range(n_touched):
            idx = touched[t]
            c = cnt[idx]
            start = off[idx]
            # 该元素全部贡献的精确和：与分片划分、到达顺序无关。
            v = _fsum(pool_view[start:start + c])
            _vsum[kk] = v
            _vsq[kk] = v * v
            kk += 1
            if c >= 2:
                dup += 1
            if v != 0.0:
                nz += 1
                a = abs(v)
                if a > max_abs or (a == max_abs and idx < argmax):
                    max_abs = a
                    argmax = idx

        # 元素值之和 / 平方和同样按精确和取最近舍入。
        total_sum = _fsum(_vsum_view[0:n_touched])
        total_sq = _fsum(_vsq_view[0:n_touched])

        return {"dim": max_idx + 1, "updates": total, "nz": nz,
                "sum": total_sum, "l2": total_sq,
                "max_abs": max_abs, "argmax": argmax, "dup": dup}
