
"""期望值表：手工拼的取值块 + 期望形状统计，验收逐条比对。"""

TABLE = []

TABLE.append({"name": 'empty', "note": '空取值，全零',
               "data": b"",
               "n": 0, "mean": 0.0, "m2": 0.0,
               "skew": 0.0, "kurt": 0.0})
TABLE.append({"name": 'single', "note": '单取值，形状取零',
               "data": bytes.fromhex(
            "000000000000f83f"),
               "n": 1, "mean": 1.5, "m2": 0.0,
               "skew": 0.0, "kurt": 0.0})
TABLE.append({"name": 'constant', "note": '常量取值，形状取零',
               "data": bytes.fromhex(
            "0000000000000240000000000000024000000000000002400000000000000240"),
               "n": 4, "mean": 2.25, "m2": 0.0,
               "skew": 0.0, "kurt": 0.0})
TABLE.append({"name": 'two', "note": '两点对称分布，峰度 1.0',
               "data": bytes.fromhex(
            "000000000000f03f0000000000000840"),
               "n": 2, "mean": 2.0, "m2": 1.0,
               "skew": 0.0, "kurt": 1.0})
TABLE.append({"name": 'four', "note": '1..4 对称分布，峰度 1.64',
               "data": bytes.fromhex(
            "000000000000f03f000000000000004000000000000008400000000000001040"),
               "n": 4, "mean": 2.5, "m2": 1.25,
               "skew": 0.0, "kurt": 1.64})
TABLE.append({"name": 'five', "note": '1/2/3/4/10 右偏，偏度约 1.1384',
               "data": bytes.fromhex(
            "000000000000f03f000000000000004000000000000008400000000000001040"
            "0000000000002440"),
               "n": 5, "mean": 4.0, "m2": 10.0,
               "skew": 1.1384199576606162, "kurt": 2.7879999999999994})
TABLE.append({"name": 'huge', "note": '正负 1e150 两点，二阶矩 1e300',
               "data": bytes.fromhex(
            "af96502e358d135faf96502e358d13df"),
               "n": 2, "mean": 0.0, "m2": 9.999999999999999e+299,
               "skew": 0.0, "kurt": 1.0})
TABLE.append({"name": 'tiny', "note": '正负 5e-324 两点，二阶矩下溢为零但峰度为 1',
               "data": bytes.fromhex(
            "01000000000000000100000000000080"),
               "n": 2, "mean": 0.0, "m2": 0.0,
               "skew": 0.0, "kurt": 1.0})
TABLE.append({"name": 'cancel', "note": '(1e16, 1.0, -1e16, 3.0) 近抵消',
               "data": bytes.fromhex(
            "0080e03779c34143000000000000f03f0080e03779c341c30000000000000840"),
               "n": 4, "mean": 1.0, "m2": 5e+31,
               "skew": -4.2426406871192846e-16, "kurt": 2.0})

