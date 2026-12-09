
"""期望值表：手工拼的批 + 期望汇总，验收逐条比对。"""

TABLE = []

TABLE.append({"name": 'empty', "note": '空批，全零',
               "samples": [],
               "weights": [],
               "n": 0, "used": 0, "skipped": 0,
               "w_total": 0.0, "mean": 0.0, "spread": 0.0})
TABLE.append({"name": 'one-sample', "note": '单样本 [1.5, 2.5]，均值 2.0',
               "samples": [
        bytes.fromhex(
            "000000000000f83f0000000000000440"),
    ],
               "weights": [2.0],
               "n": 2, "used": 1, "skipped": 0,
               "w_total": 2.0, "mean": 2.0, "spread": 0.0})
TABLE.append({"name": 'two-sample', "note": '1.0 与 3.0 按 1:3 加权，均值 2.5',
               "samples": [
        bytes.fromhex(
            "000000000000f03f"),
        bytes.fromhex(
            "0000000000000840"),
    ],
               "weights": [1.0, 3.0],
               "n": 2, "used": 2, "skipped": 0,
               "w_total": 4.0, "mean": 2.5, "spread": 2.0})
TABLE.append({"name": 'diverge', "note": '批内一次缩放给 333333.7，逐样本给 2.0',
               "samples": [
        bytes.fromhex(
            "0000000080842e410000000080842e410000000080842e41"),
        bytes.fromhex(
            "0000000080842ec1"),
        bytes.fromhex(
            "00000000000008400000000000001440"),
    ],
               "weights": [1.0, 1.0, 2.0],
               "n": 6, "used": 3, "skipped": 0,
               "w_total": 4.0, "mean": 2.0, "spread": 2000000.0})
TABLE.append({"name": 'cancel', "note": '样本内先抵消，均值 1/3 与 1.0 按 1:2 合成得 7/9',
               "samples": [
        bytes.fromhex(
            "0080e03779c34143000000000000f03f0080e03779c341c3"),
        bytes.fromhex(
            "00000000000008400080e03779c341430080e03779c341c3"),
    ],
               "weights": [1.0, 2.0],
               "n": 6, "used": 2, "skipped": 0,
               "w_total": 3.0, "mean": 0.7777777777777778, "spread": 0.6666666666666667})
TABLE.append({"name": 'subnormal', "note": '次正规相消后只剩 1e-300，按 1:1 合成得 5e-301',
               "samples": [
        bytes.fromhex(
            "01000000000000000100000000000080"),
        bytes.fromhex(
            "59f3f8c21f6ea501"),
    ],
               "weights": [1.0, 1.0],
               "n": 3, "used": 2, "skipped": 0,
               "w_total": 2.0, "mean": 5e-301, "spread": 1e-300})
TABLE.append({"name": 'all-empty', "note": '两个空样本，全部跳过',
               "samples": [
        b"",
        b"",
    ],
               "weights": [1.0, 2.0],
               "n": 0, "used": 0, "skipped": 2,
               "w_total": 0.0, "mean": 0.0, "spread": 0.0})
TABLE.append({"name": 'weights', "note": '权重跨越六个数量级',
               "samples": [
        bytes.fromhex(
            "0000000000002440"),
        bytes.fromhex(
            "0000000000003440"),
    ],
               "weights": [0.001, 1000.0],
               "n": 2, "used": 2, "skipped": 0,
               "w_total": 1000.001, "mean": 19.99999000001, "spread": 10.0})

