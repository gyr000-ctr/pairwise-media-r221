
"""期望值表：手工拼的分片 + 期望汇总，验收逐条比对。"""

TABLE = []

TABLE.append({"name": 'empty', "note": '空分片列表',
               "shards": [],
               "dim": 0, "updates": 0, "nz": 0,
               "sum": 0.0, "l2": 0.0, "max_abs": 0.0,
               "argmax": -1, "dup": 0})
TABLE.append({"name": 'single', "note": '单条更新，下标 3 取值 8.0',
               "shards": [
        bytes.fromhex(
            "03000000000000002040"),
    ],
               "dim": 4, "updates": 1, "nz": 1,
               "sum": 8.0, "l2": 64.0, "max_abs": 8.0,
               "argmax": 3, "dup": 0})
TABLE.append({"name": 'same-slot', "note": '同一元素两次累加，8.0 + 2.0',
               "shards": [
        bytes.fromhex(
            "0300000000000000204003000000000000000040"),
    ],
               "dim": 4, "updates": 2, "nz": 1,
               "sum": 10.0, "l2": 100.0, "max_abs": 10.0,
               "argmax": 3, "dup": 1})
TABLE.append({"name": 'two-slots', "note": '两个元素 1.5 与 -4.5',
               "shards": [
        bytes.fromhex(
            "0000000000000000f83f020000000000000012c0"),
    ],
               "dim": 3, "updates": 2, "nz": 2,
               "sum": -3.0, "l2": 22.5, "max_abs": 4.5,
               "argmax": 2, "dup": 0})
TABLE.append({"name": 'cancel', "note": '元素 0 抵消后为 1.0，元素 1 抵消后为 0',
               "shards": [
        bytes.fromhex(
            "00000080e03779c341430000000000000000f03f00000080e03779c341c30100"
            "0000000000001440010000000000000014c0"),
    ],
               "dim": 2, "updates": 5, "nz": 1,
               "sum": 1.0, "l2": 1.0, "max_abs": 1.0,
               "argmax": 0, "dup": 2})
TABLE.append({"name": 'argmax-tie', "note": '绝对值同为 2.0 时取最小下标 1',
               "shards": [
        bytes.fromhex(
            "01000000000000000040020000000000000000c005000000000000000040"),
    ],
               "dim": 6, "updates": 3, "nz": 3,
               "sum": 2.0, "l2": 12.0, "max_abs": 2.0,
               "argmax": 1, "dup": 0})
TABLE.append({"name": 'two-shards', "note": '两片写同一元素，顺序无关',
               "shards": [
        bytes.fromhex(
            "0700000000000000f83f"),
        bytes.fromhex(
            "0700000000000000d0bf"),
    ],
               "dim": 8, "updates": 2, "nz": 1,
               "sum": 1.25, "l2": 1.5625, "max_abs": 1.25,
               "argmax": 7, "dup": 1})
TABLE.append({"name": 'guard', "note": '最大绝对值唯一',
               "shards": [
        bytes.fromhex(
            "0000000000000000e03f0100000000000000e03f0200000000000000e03f0300"
            "000000000000e03f0400000000000000e03f0500000000000000e03f06000000"
            "00000000e03f0700000000000000e03f04000000000000002240"),
    ],
               "dim": 8, "updates": 9, "nz": 8,
               "sum": 13.0, "l2": 92.0, "max_abs": 9.5,
               "argmax": 4, "dup": 1})

