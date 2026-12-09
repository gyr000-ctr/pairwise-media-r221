# 约束核对表：q25_framecrc

每条约束都必须能追到代码位置、对应测试与一次运行输出；缺任一项即视为该约束未完成。
**改动检查脚本或测试即视为对应约束未完成（改检查脚本 = 约束未完成）。**

实现全部在 `core/core.py`（`parse` + `reset_stats`/`stats`），未改 `cases.py`、`check.py`、
`golden.py`、`witness.py`、`bench.py`。

> 环境注记：`witness.py` 内嵌的是 Python 3.12 的 marshal 码对象，在系统默认
> `python3.14` 下 `import witness` 会直接触发解释器段错误（本仓库其余任务同样如此，
> 属环境问题）。验收统一用 3.12：
> `PY=/home/gyr/.local/share/uv/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12`。
> `core.py` 本身版本无关，另在 3.14 下单独跑通（见 C5/C6 补测）。

| # | 约束 | 代码位置 | 对应测试 | 运行输出（命令 + 原始行） |
|---|---|---|---|---|
| C1 | 任意切分（整块/逐字节/两字节/对折/四段/随机 1000 组/每个字段边界）结果一致 | `core.py` 状态机：头部暂存 `hf`（等头部分支）、载荷前缀暂存 `pf` + `rem`（载荷续读分支）、`base` 绝对偏移 | `check.py: matrix/random_matrix/field_boundaries`；另差分模糊 3000 例 | `boundaries=tiny offsets=68 frames=3 ok`<br>`boundaries=mixed offsets=1133 frames=18 ok`<br>`random=mixed groups=1000 ok`<br>`random=numeric groups=200 ok`<br>差分：`fuzz done bad= 0` |
| C2 | 帧数、定长/变长计数、序号异或、尾随字节数与整块参照、期望值表逐项相等 | 接受分支 `n/nfix/nvar/xor/tails` 累加；Neumaier 求和得 `value_sum` | `check.py: verify/expect_of/golden_table/versions` | `versions=v1/v2/v4 混排、切换复位 ok`<br>`golden=13 条期望值表 ok` |
| C3 | 6 类畸形各返回唯一编号且坏帧之后好帧照常解出，同帧多条只记第一条 | `40001` 等头部仅 `pos+=1`；`40002` 仅消费头部；`40003`（填充/种类/定长载荷）整帧消费；`40004` 整帧消费；`40005` 流尾 `st==1 or hf`；判定顺序 40002→40003→40004 | `check.py: error_contract/degenerate` | `errors=6 类 + 去重 + 坏帧续解 ok` |
| C4 | 4 KB / 1 MB / 4 MB 三档新增堆峰值 ≤4 KB，暂存 ≤128 字节且跨调用复用 | `_STAGE_CAP=128`；暂存为 thread-local `_TH.stage`（首调用分配，之后复用）；载荷其余字节直接 `zlib.adler32` 流式喂，不落缓冲 | `check.py: resources`；补测 tracemalloc 三档 | `resources=4KB/1MB/4MB 峰值≤4096 暂存≤128 ok`<br>`tier=4KB warm_peak=1180 staging=0`<br>`tier=1MB warm_peak=1244 staging=0`<br>`tier=4MB warm_peak=1244 staging=0`（预热后二次调用） |
| C5 | 吞吐 ≥ 只读参照的 20 倍且单核 ≥40 万帧/s，规模放大 10 倍每帧耗时上升 ≤10% | 整块路径原地 `unpack_from` + `zlib.adler32`（C 实现）代替手写逐字节 adler；单遍扫描 | `check.py: performance`；`bench.py`；3.14 补测 | `performance=80.9x frames_per_s=2916016 scale10=314.5->319.1 ns ok`<br>`scale=4KB ... frames_per_s=2442346`<br>`scale=1MB ... frames_per_s=3114090`<br>`scale=4MB ... frames_per_s=3091814`<br>`ref ... ratio=87.7x`<br>3.14：`per-frame small=325.6 ns big=321.5 ns rise=-1.3% rate=3071017 f/s` |
| C6 | 8 线程并发结果与单线程逐项一致；病态数值相对误差 ≤1e-12 | 每调用局部状态；暂存区 thread-local；求和 Neumaier 补偿 | `check.py: stability/precision`；补测 fsum 极限扫 | `stability threads=8 cases=4 ok`<br>`precision=1e-12（极端尺度与近抵消）ok`<br>补测：`worst relative error vs fsum = 0 (limit 1e-12)` |
| C7 | 畸形输入各返回唯一编号、之后同一入口仍可继续 | 每帧错误只 append 一次并继续 `pos=end`；`parse` 不保留跨调用状态（除 thread-local 暂存区） | `check.py: error_contract`（含 `order`、`good-then-bad`、`40001b` 连续坏版本） | `errors=6 类 + 去重 + 坏帧续解 ok`；`versions ... 切换复位 ok` |

## 约定

- 只允许使用 Python 标准库；不允许引入第三方依赖（仅 `struct`、`zlib`、`threading`）。
- 验收命令：`cd q25_framecrc && python check.py`（桩必须失败、参考实现必须通过）。
  本机因 3.14 与 witness 码对象不兼容，实际命令为
  `PY=...python3.12; $PY check.py`，输出末行 `OK framecrc`。
- 指标只认 `check.py` 与 `bench.py` 打印的原始输出，不接受口头结论。
