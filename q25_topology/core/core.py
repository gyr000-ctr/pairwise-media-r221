
"""分布形状统计（现象：同一批观测乘上一个正常数，偏度与峰度就变了，甚至给出无穷）。

语义：
  * mean 为取值的精确均值（取一次最近舍入）；m2 为总体二阶中心矩（除以取值个数）；
  * skew = 三阶中心矩 / m2 的 1.5 次方，kurt = 四阶中心矩 / m2 的平方；两者必须对取值
    整体乘正数与整体加常数保持不变（相对误差不超过 1e-12）；
  * 只有全部取值相等时 skew 与 kurt 才取 0；没有任何取值时返回全零。
返回 {"n", "mean", "m2", "skew", "kurt"}。
错误码：40001 字节数不是 8 的倍数、40002 取值个数超过 1048576、
40003 取值含 NaN 或无穷、40004 取值绝对值超过 1e150。
"""

_STATS = {"calls": 0, "alloc": 0}


def reset_stats():
    _STATS["calls"] = 0
    _STATS["alloc"] = 0


def stats():
    """返回本模块计数器：调用次数、工作缓冲新增分配次数。"""
    return dict(_STATS)


def shape(values):
    """values: 一段取值字节块。

    返回 {"n", "mean", "m2", "skew", "kurt"}；错误码见模块说明。
    """
    raise NotImplementedError
