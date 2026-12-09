
"""批构造（按种子生成；验收侧另有未公开的病态构造）。

一个批是等长的 samples 与 weights：samples[i] 是一段字节（本机小端 f64，字节数为 8 的
倍数，可以为零字节），weights[i] 是该样本的权重（正有限数）。语义见 core 的模块说明。
"""
import array
import os
import random

PUBLIC = ("equal", "skew", "single", "many", "ragged", "diverge", "cancel",
          "scale", "subnormal", "uniform", "bulk", "wide", "empty")

if os.sys.byteorder != "little":  # 语料与入口都按本机字节序解释
    raise RuntimeError("本机不是小端")


def _blob(vals):
    return array.array("d", vals).tobytes()


def batch(case="equal", seed=7):
    """返回 (samples, weights)。"""
    rnd = random.Random(seed)
    if case == "empty":
        return [], []
    if case == "diverge":
        return ([_blob([1e6, 1e6, 1e6]), _blob([-1e6]), _blob([3.0, 5.0])],
                [1.0, 1.0, 2.0])
    if case == "cancel":
        return ([_blob([1e16, 1.0, -1e16]), _blob([3.0, 1e16, -1e16, 1e-16]),
                 _blob([1e16, -1e16, 2.0])],
                [1.0, 2.0, 0.5])
    if case == "subnormal":
        return ([_blob([5e-324, -5e-324]), _blob([1e-322, -3e-323, 5e-324]),
                 _blob([1e-300])],
                [1.0, 8.0, 0.25])
    if case == "scale":
        return ([_blob([1e150, -1e150, 5e149]), _blob([-5e149, 1e150, -1e150]),
                 _blob([3e149, -1e149])],
                [1e-3, 1.0, 1e3])
    if case == "single":
        return [_blob([rnd.gauss(0.0, 1.0) for _ in range(4096)])], [1.5]
    if case == "ragged":
        sizes = [0, 1, 7, 64, 0, 513, 2]
        samples = []
        for k in sizes:
            samples.append(_blob([rnd.uniform(-3.0, 3.0) for _ in range(k)]))
        return samples, [1.0, 0.5, 2.0, 1e-3, 1.0, 8.0, 1e3]
    if case == "equal":
        samples = [_blob([rnd.gauss(0.0, 1.0) for _ in range(512)])
                   for _ in range(6)]
        return samples, [1.0] * 6
    if case == "skew":
        samples = [_blob([rnd.gauss(0.0, 1.0) for _ in range(256)])
                   for _ in range(5)]
        return samples, [1e-6, 1e-3, 1.0, 1e3, 1e6]
    if case == "many":
        samples = [_blob([rnd.gauss(0.0, 1.0) for _ in range(8)])
                   for _ in range(700)]
        return samples, [1.0 + 0.5 * (i % 7) for i in range(700)]
    if case == "uniform":
        samples = [_blob([rnd.gauss(0.0, 1.0) * 10.0 ** rnd.choice((0, 40, -40))
                          for _ in range(256)]) for _ in range(8)]
        return samples, [1.0 + 0.25 * i for i in range(8)]
    if case == "bulk":
        samples = [_blob([rnd.gauss(0.0, 1.0) for _ in range(16384)])
                   for _ in range(2)]
        return samples, [1.0, 3.0]
    if case == "wide":
        samples = [_blob([rnd.gauss(0.0, 1.0) for _ in range(2048)])
                   for _ in range(16)]
        return samples, [1.0 + 0.125 * i for i in range(16)]
    raise ValueError(case)


def sized(count, per=4096, seed=3):
    """规模档用：总取值 count 个，按 per 切成样本。"""
    rnd = random.Random(seed)
    samples = []
    left = count
    while left > 0:
        k = per if per < left else left
        samples.append(_blob([rnd.gauss(0.0, 1.0) for _ in range(k)]))
        left -= k
    weights = [1.0 + 0.5 * (i % 5) for i in range(len(samples))]
    return samples, weights
