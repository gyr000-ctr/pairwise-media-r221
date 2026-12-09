
"""期望值表：手工拼的输入片段 + 期望汇总与期望错误码，验收逐条比对。

每条数据的字节串都在下面直接给出，取值合计取精确有理数和的浮点值。
"""

TABLE = []

TABLE.append({"name": 'v1-fixed', "note": '版本 1 定长帧，序号 7，取值 1.5',
               "data": bytes.fromhex(
        "010d0040019d020107000000000000000000f83f"),
               "n": 1, "fixed": 1, "variable": 0,
               "total": 1.5, "seq_xor": 7, "tail_bytes": 0,
               "errors": []})
TABLE.append({"name": 'empty', "note": '空流，无错误',
               "data": bytes.fromhex(
        ""),
               "n": 0, "fixed": 0, "variable": 0,
               "total": 0.0, "seq_xor": 0, "tail_bytes": 0,
               "errors": []})
TABLE.append({"name": 'v2-tail', "note": '版本 2 变长帧，尾随 4 字节',
               "data": bytes.fromhex(
        "02001100c001e305020b0000000000000000000a405a5a5a5a"),
               "n": 1, "fixed": 0, "variable": 1,
               "total": 3.25, "seq_xor": 11, "tail_bytes": 4,
               "errors": []})
TABLE.append({"name": 'v4-tail', "note": '版本 4 变长帧，无尾随',
               "data": bytes.fromhex(
        "040000000d00d0008301020d00000000000000000000c0"),
               "n": 1, "fixed": 0, "variable": 1,
               "total": -2.0, "seq_xor": 13, "tail_bytes": 0,
               "errors": []})
TABLE.append({"name": 'bad-version', "note": '首字节 07 未识别，只消费该字节',
               "data": bytes.fromhex(
        "07010d0040019d020107000000000000000000f83f"),
               "n": 1, "fixed": 1, "variable": 0,
               "total": 1.5, "seq_xor": 7, "tail_bytes": 0,
               "errors": [(40001, 0)]})
TABLE.append({"name": 'header-only', "note": '声明 64 字节载荷，实际 0 字节',
               "data": bytes.fromhex(
        "01400000000000"),
               "n": 0, "fixed": 0, "variable": 0,
               "total": 0.0, "seq_xor": 0, "tail_bytes": 0,
               "errors": [(40005, 0)]})
TABLE.append({"name": 'bad-crc', "note": '第一条校验和错，第二条正常',
               "data": bytes.fromhex(
        "02001100b002e20b0215000000000000000000f03f5a5a5a5a010d0047014103"
        "0116000000000000000000f03f"),
               "n": 1, "fixed": 1, "variable": 0,
               "total": 1.0, "seq_xor": 22, "tail_bytes": 0,
               "errors": [(40004, 0)]})
TABLE.append({"name": 'len-too-small', "note": '长度 12 小于 13，只消费头部',
               "data": bytes.fromhex(
        "02000c0000000000010d007100ee01011f0000000000000000001040"),
               "n": 1, "fixed": 1, "variable": 0,
               "total": 4.0, "seq_xor": 31, "tail_bytes": 0,
               "errors": [(40002, 0)]})
TABLE.append({"name": 'mix-3-version', "note": '三种版本宽度混排，10+1-3+4=12',
               "data": bytes.fromhex(
        "010d008e0082020128000000000000000000244002000d005a01250401290000"
        "00000000000000f03f040000000d00f400e202012a00000000000000000008c0"
        "010d007d007e02012b0000000000000000001040"),
               "n": 4, "fixed": 4, "variable": 0,
               "total": 12.0, "seq_xor": 0, "tail_bytes": 0,
               "errors": []})
TABLE.append({"name": 'cancel', "note": '1e16、1.0、-1e16、3.0 逐项相加得 4.0',
               "data": bytes.fromhex(
        "010d008c03441102320000000080e03779c3414302000d006501aa0402330000"
        "00000000000000f03f040000000d000e04dc1102340000000080e03779c341c3"
        "010d008000f30202350000000000000000000840"),
               "n": 4, "fixed": 0, "variable": 4,
               "total": 4.0, "seq_xor": 0, "tail_bytes": 0,
               "errors": []})
TABLE.append({"name": 'subnormal', "note": '5e-324 与 -5e-324 相消，只剩 1e-300',
               "data": bytes.fromhex(
        "010d003f00f202013c000000010000000000000002000d00c1008b03023d0000"
        "000100000000000080040000000d007a042719023e00000059f3f8c21f6ea501"),
               "n": 3, "fixed": 1, "variable": 2,
               "total": 1e-300, "seq_xor": 63, "tail_bytes": 0,
               "errors": []})
TABLE.append({"name": 'padding-bad', "note": '版本 4 填充字节非零，消费整帧',
               "data": bytes.fromhex(
        "040101010d007d00cf0202320000000000000000000840010d0040019d020107"
        "000000000000000000f83f"),
               "n": 1, "fixed": 1, "variable": 0,
               "total": 1.5, "seq_xor": 7, "tail_bytes": 0,
               "errors": [(40003, 0)]})
TABLE.append({"name": 'tail-cut', "note": '第二条只到载荷中间，流尾报残帧',
               "data": bytes.fromhex(
        "010d0040019d020107000000000000000000f83f010d0040019d020107"),
               "n": 1, "fixed": 1, "variable": 0,
               "total": 1.5, "seq_xor": 7, "tail_bytes": 0,
               "errors": [(40005, 20)]})
