
"""取值流构造（按种子生成；验收侧另有未公开的病态构造）。

一段取值流是一块字节：每 8 字节为本机小端 f64。
"""
import array
import os
import random

PUBLIC = ("normal", "skewed", "tail", "bimodal", "integers", "constant",
          "single", "tiny", "huge", "cancel", "cross", "empty", "bulk", "wide")

if os.sys.byteorder != "little":  # 语料与入口都按本机字节序解释
    raise RuntimeError("本机不是小端")


def _blob(vals):
    return array.array("d", vals).tobytes()


def values(case="normal", seed=7):
    """返回 (字节块, 取值个数)。"""
    rnd = random.Random(seed)
    if case == "empty":
        return b"", 0
    if case == "single":
        return _blob([1.5]), 1
    if case == "constant":
        return _blob([2.25] * 64), 64
    if case == "tiny":
        return _blob([5e-324, -5e-324, 1e-322, -3e-323, 5e-324, 1e-300,
                      -1e-301, 2e-322]), 8
    if case == "huge":
        return _blob([1e150, -1e150, 5e149, -5e149, 3e149, 1e149, -1e149]), 7
    if case == "cancel":
        return _blob([1e16, 1.0, -1e16, 3.0, 1e16, -1e16, 5.0, -2.0,
                      7.0, -7.0, 1e-3, -1e-3]), 12
    if case == "cross":
        vals = [1e150, 1e150, -1e150, 3.0, 5e149, -5e149, 7.0, 1.0]
        return _blob(vals), len(vals)
    if case == "integers":
        vals = [float(rnd.randint(-3000, 3000)) for _ in range(1024)]
        return _blob(vals), len(vals)
    if case == "normal":
        vals = [rnd.gauss(0.0, 1.0) for _ in range(1024)]
    elif case == "skewed":
        vals = [rnd.expovariate(1.0) - 1.0 for _ in range(1024)]
    elif case == "bimodal":
        vals = [rnd.gauss(-3.0, 0.5) if i % 2 else rnd.gauss(3.0, 0.5)
                for i in range(1024)]
    elif case == "tail":
        vals = [rnd.gauss(0.0, 1.0) * (1e6 if i % 97 == 0 else 1.0)
                for i in range(1024)]
    elif case == "bulk":
        vals = [rnd.gauss(0.0, 1.0) for _ in range(8192)]
    elif case == "wide":
        vals = [rnd.gauss(0.0, 1.0) for _ in range(16384)]
    elif case == "mid":
        vals = [float(rnd.randint(-1000000, 1000000)) for _ in range(131072)]
    else:
        raise ValueError(case)
    return _blob(vals), len(vals)
