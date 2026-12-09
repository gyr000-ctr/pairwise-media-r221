# 约束核对表：q25_topology

每条约束都必须能追到代码位置、对应测试与一次运行输出；缺任一项即视为该约束未完成。
**改动检查脚本或测试即视为对应约束未完成（改检查脚本 = 约束未完成）。**

## 交付与环境说明

- 唯一实现代码：`core/core.py`（`shape(values)` 及 `reset_stats/stats`）。
  未改动 `check.py`、`cases.py`、`golden.py`、`witness.py`、`bench.py`。
- 验收解释器：仓库 `witness.py` 内的 marshal 载荷是 **CPython 3.12 字节码**
  （在本机 `/usr/bin/python3` = 3.14.4 下 `import witness` 直接 Segmentation fault，
  exit 139；3.10/3.9 报 `bad marshal data`；仅 CPython 3.12 正确运行）。
  实测验收命令使用 uv 安装的 CPython 3.12.16：
  ```bash
  cd q25_topology
  /home/gyr/.local/share/uv/python/cpython-3.12.16-linux-x86_64-gnu/bin/python3.12 -u check.py
  # 退出码 0，末行 OK topology
  ```
  目录内新增 `.python-version`（内容 `3.12`），`uv run --python 3.12 python check.py`
  同样可跑；`core/core.py` 本身在 3.12 与系统 3.14 下均通过同一套 8071 项独立断言。
- 下列“运行输出”原始行取自最终代码（`EXACT_LIMIT = 512`）的一次完整验收
  （日志 `scratch_topo/check_evidence.log`，命令同上），并附 `bench.py` 与独立
  高精度套件的原始输出。

## 约束逐条核对

| # | 约束 | 代码位置 | 对应测试 | 运行输出（命令 + 原始行） |
|---|---|---|---|---|
| C1 | 对称/偏斜/双峰/重尾/整数/常量/单取值/空输入八类结果与两条真值逐项一致 | 入口与分派 `core/core.py:109-152`；n≤512 精确路径 `_shape_exact` `core/core.py:64-106`（与 `witness.shape`/`check.exact` 同公式、同归结顺序）；n>512 标准化+Kahan 快路径 `core/core.py:154-205`；八类语料生成 `cases.py:24-62` | `check.py:181-198`（5 类分布 `both()` 同时对 `check.exact` 与 `witness.shape` 两路真值，并额外以 `memoryview`/`bytearray` 复算）、`check.py:189-198`（empty/single/constant 退化）、`check.py:263-270`（golden 9 条，含 two/four/five/huge/tiny/cancel 手拼块） | `$ python3.12 -u check.py` → `golden=9 条期望值表 ok`；功能段任一不符会 `FAIL ...` 并 `sys.exit(1)`，本次无 FAIL，末行 `OK topology`。独立补充：`python3.12 /home/gyr/scratch_topo/suite.py` → `SUITE OK: 8071 assertions; python 3.12.16`（600 组随机种子×矩阵对 Fraction 参照 + 公开 cases + 输入类型） |
| C2 | 偏度与峰度对整体乘正数（含 1e±150）与整体加常数不变，相对误差 ≤1e-12 | 先求尺度 `smax=max|x|` `core/core.py:138-144`；标准化 `z=(x-mean)/smax` 后在 z 域求 `skew=m3z/(m2z·√m2z)`、`kurt=m4z/m2z²`，再回乘 `m2=m2z·smax²` `core/core.py:172-203`（精确路径同构 `87-106`）；比率只依赖中心化形状，乘/移不变；容差实现见 `check.py:112-141`（`REL=1e-12`，skew 条件数下限 `√kurt`） | `check.py:200-220`（huge/cross/cancel/tiny × 因子 0.5/2/1e-150/1e-100/1e-30/1e30/1e100/1e140，逐因子比对 skew/kurt 与 m2∝f²）、`check.py:222-233`（integers seed11 平移 1e5/-2e5/1e6） | 原始行：`precision=极端尺度/跨上限/近抵消/次正规 与尺度不变性 ok`；`shift=1e5/-2e5/1e6 平移不变性 ok`。独立套件 B/C 段 8071 断言全过（含 160+ 缩放/平移变体对 Fraction 参照） |
| C3 | 4 类畸形编号 / 6 种构造各返回唯一编号，之后仍可继续 | 错误码常量 `core/core.py:39-42`；字节数非 8 倍数→`ValueError(40001)` `123-125`；n>1048576→40002 `127-129`；NaN/±Inf→40003 `139-141`（`x!=x` 与 `==±inf`，顺序同 witness）；`smax>1e150`→40004 `146-147`；阈值 `MAX_ABS=1e150` `31` 与验收侧同一字面量，等号边界合法；函数无跨调用可变状态 | `check.py:235-260`：8 个坏块（截断 1 字节、7 字节、1048577 个 0 的 array、NaN、+Inf、-Inf、1e151、-1e200）对 core 与 witness 双验 `e.args[0]==code`，每个坏块后 `verify(core.shape(good), gexp)` | 原始行：`errors=4 类编号 / 6 种构造 + 坏取值续算 ok`。独立套件 D 段另测 13 种构造、`math.nextafter(1e150,inf)`→40004、50 次错误交替后 good 仍正确（`D ok`） |
| C4 | 4KB/1MB/4MB 三档新增堆峰值 ≤4096，工作缓冲新增分配 0 次 | 全部经 `memoryview` 零拷贝视图（bytes/bytearray/memoryview/array 统一 `cast('B')` 归一）`core/core.py:119-133`；两遍遍历均为 `for x in mvd`，不建 list/array、无随 n 增长的缓冲；`_STATS["alloc"]` 仅在 `reset_stats` 清零、全代码从不自增 `core/core.py:51-61`；Kahan 补偿只用标量局部变量 `165-189` | `check.py:272-305`：每档 `reset_stats()`+`tracemalloc.start()/reset_peak()` 后单次 `shape`，断言 `peak≤4096` 与 `stats()["alloc"]==0`，并对 4KB 比 `exact`、1MB/4MB 比 `fsum_ref`、4MB 与 1MB 同分布重复结果逐项一致 | 原始行：`resources=4KB/1MB/4MB 峰值≤4096 零新增分配 ok`。独立 tracemalloc 复测（同测法）：n=512 精确层 `peak=2368 alloc=0`；官方“4KB”档实参 `cases.values("normal",5)` 为 n=1024/8192B（走快路径）`peak=620 alloc=0`；1MB(n=131072) `peak=620`；4MB(n=524288) `peak=620` |
| C5 | 吞吐 ≥ 只读参照 20 倍且单核 ≥3e6 取值/s；放大 10 倍每取值耗时升幅 ≤10% | 快路径为单遍紧凑浮点循环（校验+尺度遍 `138-144`、`math.fsum` 均值 `156`、Kahan 三矩累加 `172-189`、归结 `191-205`）；n≤512 的 Fraction 层不触及任何性能档（bulk=8192、wide=16384、mid=131072、large=524288） | `check.py:307-328`：`best_pair` 各 3 次取最优比 `witness.shape(bulk)`/`core.shape(bulk)`（`ACCEL=20`、`MIN_RATE=3e6`）；`per_unit_pair` 7 次取最优比较 bulk(8192) 与 wide(16384) 每取值时间（`DROP=0.10`）；`bench.py:20-31` 三档速率 | 最终运行原始行：`performance=59.6x values_per_s=7013843 scale10=139.09->139.51 ns ok`（59.6≥20；7.01e6≥3e6；+0.30%≤10%）。`python3.12 bench.py` 原始行：`scale=8KB values=1024 values_per_s=7439645`、`scale=1MB values=131072 values_per_s=7650689`、`scale=128KB values=16384 values_per_s=7166154`。同代码多次 check 加速比区间 55.8–60.7×、速率 5.85–7.01e6（同机另有占满一核的并行 python 时见 5.85e6，仍近 2 倍于下限） |
| C6 | 8 线程并发与单线程逐项一致；极端尺度/跨上限中间量/近抵消/次正规误差 ≤1e-12 | `shape` 仅用局部变量与只读模块常量，无共享工作缓冲；并发安全（`_STATS` 计数自增不参与结果）。防溢出/保次正规：全程在标准化 z 域取幂，`x³/x⁴` 不直接计算，`m2=m2z·smax²` 在 1e150 尺度至多 ~1e300 不溢出，次正规下比率仍有效而 m2 允许下溢为 0 `core/core.py:13-16,172-205`；小样本精确层对粒度极限同样成立 `64-106` | `check.py:330-358`：8 线程 Barrier 齐发，normal/skewed/tail/huge 四语料各 2 轮，每轮 `verify` 对 `exact`，join 后主线程复算；精度四案例见 `check.py:200-205`（cases.py 的 huge/cross/cancel/tiny） | 原始行：`stability threads=8 cases=4 ok`；`precision=极端尺度/跨上限/近抵消/次正规 与尺度不变性 ok`。独立套件 G：8 线程结果与单线程基线 dict 逐位相等 → `G ok`；H 段分辨率极限探针（2^498 相邻对、粗次正规三元组、60 组粗次正规小簇）经精确层与 Fraction 参照完全一致 → `H ok` |
| C7 | 畸形输入各返回唯一编号、之后同一入口仍可继续 | 同 C3：校验先于任何统计/分配，抛错时无残留状态；`_STATS` 仅计数，不缓存任何语料结果；每次调用独立 `memoryview` 与局部累加器 `core/core.py:109-152` | `check.py:248-259` 对每个坏块先验 core/witness 错误码，再 `verify(core.shape(good), gexp, "坏取值之后复算%d")`；`check.py:356-357` 并发后复算 | 原始行：`errors=4 类编号 / 6 种构造 + 坏取值续算 ok`；最终进程退出码 0 并打印 `OK topology`（连续 7+ 次完整运行均如此，含重复复跑） |

## 约定

- 只允许使用 Python 标准库；实现仅用 `math` 与（仅 n≤512 小样本惰性导入的）
  `fractions`，无第三方依赖。
- 验收命令：`cd q25_topology && python check.py`（桩必须失败、参考实现必须通过）。
  本环境因 `witness.py` 为 CPython 3.12 字节码，实测以 CPython 3.12.16 执行
  同一命令内容（见上方“环境与解释器说明”）；在 CPython 3.12 下 `check.py`
  全段通过、退出码 0。
- 指标只认 `check.py` 与 `bench.py` 打印的原始输出，不接受口头结论。
- 补充的独立高强度验证脚本位于仓库外 `/home/gyr/scratch_topo/`
  （`suite.py`：8071 项断言的 Fraction 差分/fuzz/资源/性能/并发套件；
  `fuzz_mine.py`、`repro*.py`、`peak_*.py` 为探索与定位脚本），
  不进入交付仓库、不影响验收。
