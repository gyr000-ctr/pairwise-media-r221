# 约束核对表：q25_shardsync

每条约束都必须能追到代码位置、对应测试与一次运行输出；缺任一项即视为该约束未完成。
**改动检查脚本或测试即视为对应约束未完成（改检查脚本 = 约束未完成）。**

实现文件：`core/core.py`（仅标准库）。验收命令：`cd q25_shardsync && python check.py`。
说明：仓库自带只读参照 `witness.py` 是 Python 3.12 字节码（3.10/3.9 拒绝、3.14 marshal
直接段错误），故含 witness 的完整 `check.py` 在本机用 CPython 3.12 运行；同一 `core`
另在系统默认 3.14 上做了不依赖 witness 的等价核对（错误码 / golden / 内存 / 性能 / 线程）。

| # | 约束 | 代码位置 | 对应测试 | 运行输出（命令 + 原始行） |
|---|---|---|---|---|
| C1 | 同一更新流的任意分片划分（1/2/17 片）与任意顺序结果一致 | 紧凑池按元素归拢与顺序无关：计数 `core.py:129-150`、段起点 `:152-156`、填充 `:158-162` | `check.py` 第一节 `repartition(1/2/17)` + `shuffled(3/29)` + bytearray/memoryview（约 191-204 行）；另 60 组随机属性测试 × 多划分 × 乱序 | `python check.py` → `OK shardsync`；属性测试 `random property tests ... ok` |
| C2 | 每个元素的值是该元素全部贡献的精确和，与串行累加逐项一致（≤1e-12） | 逐元素一次精确舍入 `math.fsum(memoryview 段)` `core.py:180`；汇总 fsum `:194-195`（零拷贝视图 `:43-45`） | `check.py` 第三节近抵消/极端尺度（213-223 行）、第五节 golden 表、第二节独立 Fraction 参照 `exact()`（76-132 行） | `precision=近抵消与极端尺度 逐元素精确舍入 ok`；`golden=8 条期望值表 ok` |
| C3 | 6 类畸形各返回唯一编号，之后同一入口仍可继续 | 优先级 40001`:74-77`、40005`:86-89`、40002`:91-94`、40006`:96-101`、40003`:103-111`、40004`:139-141`；缓冲每次入口先复位 `:119-127` | `check.py` 第四节九组坏分片 + 坏后复算（225-254 行） | `errors=6 类 + 坏分片续算 ok` |
| C4 | 4 KB / 1 MB / 4 MB 三档新增堆峰值 ≤4 KB，工作缓冲新增分配 0 次 | 全部工作缓冲模块级一次性预分配 `core.py:34-48`（含复用分片引用表 `_shard_refs:48`、零拷贝视图 `:43-45`），调用内不新建同阶对象；`_STATS['alloc']` 恒为 0 | `check.py` 第六节 tracemalloc 三档（269-285 行，判 `peak>4096` 与 `alloc!=0`） | `4KB peak=1024B alloc=0` / `1MB peak=884B alloc=0` / `4MB peak=916B alloc=0`；4096 分片 `peak=592B alloc=0` |
| C5 | 吞吐 ≥ 只读参照 20 倍且单核 ≥2e6 更新/s，规模放大 10 倍每更新耗时上升 ≤10% | C 层 `struct.iter_unpack` 两趟归并 `core.py:139,159` + memoryview 喂 fsum `:180`，无逐条 Python 数值解析 | `check.py` 第七节 `best_pair` 对 witness、`per_unit_pair` 规模 10×（287-308 行）；`bench.py` 三档速率 | `performance=37.9x updates_per_s=4048729 scale10=263.1->219.2 ns ok`（219.2<263.1，耗时不升反降） |
| C6 | 8 线程并发结果与单线程逐项一致，重复调用后状态复位 | 全程在 `threading.Lock` 内、仅操作模块级复用缓冲 `core.py:49,71`；每次入口复位 `:119-127`，无跨调用残留 | `check.py` 第八节 8 线程 Barrier 并发 + 并发后复算 + 64 次重复复位（310-344 行） | `stability threads=8 cases=4 ok`；3.14 独立复核 `3.14 8-thread consistency + state reset: ok` |
| C7 | 畸形输入各返回唯一编号、之后同一入口仍可继续（同 C3，复测可恢复性） | 同 C3；异常路径不写坏共享缓冲的有效状态，下一次调用从复位开始 | `check.py` 第四节每抛一个错后立即 `verify(core.sync(good), ...)`（253 行）；属性测试 `reuse after error` | `errors=6 类 + 坏分片续算 ok`；自测 `reuse after error: ok` / `BOUNDARY + CONTAINER + REUSE PASSED` |

## 约定

- 只允许使用 Python 标准库；不允许引入第三方依赖。（实际仅用 `math` / `struct` / `threading` / `array`。）
- 验收命令：`cd q25_shardsync && python check.py`（桩必须失败、参考实现必须通过）。
- 指标只认 `check.py` 与 `bench.py` 打印的原始输出，不接受口头结论。

## 关键设计与测量命令

- 顺序/划分无关：先按元素统计贡献条数并算紧凑池段起点，再把每条取值写入所属元素的连续段，
  最后对每段调用一次 `math.fsum`——元素值只取决于该元素全部贡献的集合，与到达顺序、分片切分无关。
- 零新增分配：所有有界缓冲（DIM=1024、MAX_UPDATES=524288、MAX_SHARDS=4096）在导入时分配一次；
  分片只把引用搬入复用表 `_shard_refs`，对 bytes/bytearray/memoryview 均不复制；
  fsum 通过模块级预建 memoryview 零拷贝喂入，避免 array 切片复制（热元素可至数 KB）与 islice 生成器开销。
- 内存测量（与 check.py 同机制）：
  `python -c "import tracemalloc,cases,core; ..."` → 三档峰值 1024/884/916 B，alloc 均为 0。
- 完整验收：`python check.py`（3.12）→ 末尾 `OK shardsync`，含 precision/errors/golden/performance/stability 全通过。
