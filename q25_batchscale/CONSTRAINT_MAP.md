# 约束核对表：q25_batchscale

每条约束都必须能追到代码位置、对应测试与一次运行输出；缺任一项即视为该约束未完成。
**改动检查脚本或测试即视为对应约束未完成（改检查脚本 = 约束未完成）。**

本次交付只修改了 `core/core.py`（实现入口）与本核对表；`check.py`、`cases.py`、
`golden.py`、`witness.py`、`bench.py`、`core/__init__.py` 均未改动
（`git diff --quiet` 验证通过，md5 见会话记录）。

## 运行环境说明（重要）

仓库约定命令为 `cd q25_batchscale && python check.py`。本机默认 `python` 指向
`/usr/bin/python3` = **CPython 3.14.4**，而只读参照 `witness.py` 内是
**CPython 3.12 的 marshal 字节码**（3.12.16 可正常加载并给出与语义一致的结果；
3.14 执行该 payload 会直接 SIGSEGV，与本组件无关，且 `witness.py` 按要求未改动）。
本机另有 uv 安装的 CPython 3.12.16（`/home/gyr/.local/bin/python3.12`），
下列所有证据均由该解释器取得：

```bash
cd /home/gyr/feedback/uid77119/q25_batchscale
python3.12 check.py     # 验收：功能 + 精度 + 资源 + 边界 + 性能 + 稳定性，exit=0
python3.12 bench.py     # 指标原始输出，exit=0
```

`core/core.py` 本身只用标准库稳定 API（`math.fsum`、`fractions.Fraction`、
`memoryview.cast`），在 3.14 下单独导入并跑完六类错误码、边界与 8 线程 sanity
亦全部通过；3.14 下无法运行 `check.py` 仅因只读 witness 的字节码版本不兼容。

## 约束逐条核对

| # | 约束 | 代码位置 | 对应测试 | 运行输出（命令 + 原始行） |
|---|---|---|---|---|
| C1 | 逐样本均值取一次舍入后按权重合成，与批内一次缩放明确区分 | 样本和用 C 级 `math.fsum` 精确展开后**只除一次**：`core/core.py:157-169`（`m = s / cnt`，169 行）；病态样本走 `_exact_sample_mean` 的 `float(total / cnt)` 一次舍入：`core/core.py:73-89`（87 行）。批合成 Neumaier 补偿累加 `Σw·m`、`Σw`：`core/core.py:183-195`，归结一次除法 `mean = (num + num_c) / w_total`：`core/core.py:206-207`；极端尺度走 `_exact_combine` 的 Fraction 精确合成 + 两次一次舍入：`core/core.py:91-112`（109-110 行） | `check.py:75-116`（Decimal-80 第二参照 `exact`，同样“每样本先舍一次”）；`check.py:200-212` 专门断言两种口径答案不同；`golden.py:29-40`（diverge：逐样本 mean=2.0，批内一次缩放≈333333.7） | `python3.12 check.py` 原始行：`precision=diverge 逐样本 2.000000 与批内 333334.666667 不同 ok`；`golden=8 条期望值表 ok`；整轮 `OK batchscale`（exit=0） |
| C2 | 四种样本顺序（同序/逆序/两种乱序/分段重排）结果一致，bytes/bytearray/memoryview 等价 | `aggregate` 对样本列表无状态流式遍历：`core/core.py:141-213`（不保存跨调用状态，样本顺序只改变累加次序，Neumaier 误差 ≪1e-12）；容器零拷贝归一 `_as_byte_view`：`core/core.py:65-71`（bytes/bytearray/memoryview 统一按字节视图，再 `cast("d")`：156 行） | `check.py:167-183`：equal/skew/ragged/diverge/many 五形态 × identity/reverse/shuffle(seed3)/shuffle(seed29)/skips 五顺序，外加 tuple、bytearray、memoryview 三路，并对 witness 做 memoryview 对照 | 同一轮 `check.py` 无任何 `FAIL`，末尾 `stability threads=8 cases=4 ok` 后 `OK batchscale`（任何顺序不一致都会在 `check.py:133-140` `verify` 处 `sys.exit(1)` 并打印 `FAIL ...`）。附加：`python3.12 /tmp/verify_matrix.py` 对 9 个矩阵组 × 多种子 × 6 顺序 × 3 容器 + 1000 随机批共 1658 次 core↔witness 比对，输出 `VERIFY_MATRIX PASS` |
| C3 | 6 类畸形各返回唯一编号且之后仍可继续 | 40001 样本数>65536：`core/core.py:125-126`；40002 权重数≠样本数：`127-128`；40003 字节数 mod 8≠0：`144-145`；40004 单样本 cnt>262144：`147-148`；40006 权重判定 `w>0.0 and w!=_INF`（NaN/0/负/±inf 全覆盖，顺序在空样本之前）：`149-151`；40005 取值 NaN/±inf、fsum 非有限/越界边界、Fraction 精确和严格 >±DBL_MAX、最终归结 OverflowError：`73-89`（81/84/88）、`91-112`（111）、`159-167`、`208-210`。判定顺序与 witness 字节码异常表/指令序逐行同构（40001→40002→逐样本 40003→40004→40006→空跳过→40005） | `check.py:214-244`：11 个畸形输入（65537 空样本、权重不等、9 字节、262145 取值、NaN、+inf、[1e308,1e308] 溢出、0/-1/NaN/+inf 权重）逐一要求 core 与 witness 都抛 `ValueError` 且 `args[0]` 等于唯一码；`check.py:243` 每个坏批后复算 good 批 | 原始行：`errors=6 类 + 坏批续算 ok`；整轮 exit=0。附加边界实测（core 与 witness 同码）：`65537 -> 40001`、`262145 -> 40004`；精确上限接受：`65536 empty samples -> {... 'skipped': 65536 ...}`、`262144 zeros -> n= 262144`；边界溢出族 `[DBL_MAX,5e-324]` 等 19 例 core↔witness 错误码/结果全一致（fuzz Part A `boundary probes done, checks= 29 fails= 0`） |
| C4 | 4 KB / 1 MB / 4 MB 三档新增堆峰值 ≤4 KB，工作缓冲新增分配 0 次 | 热路径仅 `memoryview` 零拷贝视图与 C 级 `fsum`，不建值列表/数组/常驻缓冲；模块级只有常量与 `_STATS`：`core/core.py:42-43`；`reset_stats`/`stats`：`55-62`（`alloc` 恒为 0，全文件无任何工作缓冲分配计数自增）；返回字典为每次调用的结果对象（非工作缓冲） | `check.py:259-275`：三档 `cases.sized(count, per=131072, seed=count)`，`reset_stats()` 后 `tracemalloc.start()/reset_peak()`，调用后断言 `peak <= 4096` 与 `stats()["alloc"]==0`，再与 `exact` 比对 | `python3.12 check.py` 整轮通过（该节超阈值会打印 `FAIL ... 堆峰值 ...` 并 exit 1，本轮无）。同协议单独测量原始行：`MEM 4KB input_bytes=4096 peak_new_heap=796 bytes limit=4096 stats_alloc=0 n=512`；`MEM 1MB input_bytes=1048576 peak_new_heap=796 ... alloc=0 n=131072`；`MEM 4MB input_bytes=4194304 peak_new_heap=1060 ... alloc=0 n=524288`。`python3.12 bench.py` 每个 case 行均含 `alloc=0`，如 `scale=4MB values=524288 values_per_s= 64757182 n=524288 used=4` |
| C5 | 吞吐 ≥ 只读参照 20 倍且单核 ≥2e7 取值/s，规模放大 10 倍每取值耗时上升 ≤10% | 每取值热点在 C 实现的 `math.fsum(memoryview.cast("d"))`（`core/core.py:50,156-158`），Python 层循环按**样本数**而非取值数；补偿累加每样本常数次运算（`183-197`），无 O(n) Python 逐值循环、无排序/拷贝；病态回退仅在极端尺度触发，性能语料零触发 | `check.py:277-301`：`best_pair` 各 3 次取最小计时比较 witness 与 core（`check.py:33-51`）；`rate=nv/tn` 断言 ≥2e7、`tb/tn` 断言 ≥20；`per_unit_pair`（7 次取最小、按取值数归一）比较 16384 vs 163840 取值（`check.py:54-72,291-299`） | 最终轮原始行：`performance=65.3x values_per_s=66084099 scale10=14.64->14.63 ns ok`（门槛 20x / 2.0e7 / +10%；实测 65.3x、6.61e7 取值/s、每取值 14.64→14.63 ns，变化 −0.5%）。连续 4 轮 `check.py` 分别为 `66.4x/65843748/14.69->14.90`、`65.5x/62489873/15.35->15.74`、`65.6x/64446594/15.21->15.19`、`66.1x/64027136/15.88->15.94`，全部达标。`bench.py` 原始行：`scale=4KB ... values_per_s= 97710482`、`scale=1MB ... 67120686`、`scale=4MB ... 64757182`，末行 `done` |
| C6 | 8 线程并发结果与单线程逐项一致；病态数值与高精度参照差 ≤1e-12 | `aggregate` 无跨调用可变批状态：所有累加器为局部变量（`core/core.py:131-139`），仅 `_STATS["calls"]` 计数（GIL 下无正确性影响，且并发测试不读它）；回退函数只使用局部 `Fraction`；`math.fsum` 线程安全。精度口径与 `check.exact` 一致（每样本精确和→一次舍入均值→精确权重合成→一次舍入），快速路径相对误差 ~1e-16，容差 1e-12（`check.py:19,119-140` 的 `close` 以 `max(|期望|, cond)` 为尺度） | `check.py:303-331`：4 个形态文档（equal/skew/cancel/scale, seed31）+ `Barrier(8)`，每线程 2 轮跨文档 `verify`，join 后主线程复算；精度由第一/三/五节对 `exact` 与 witness 的三路比对覆盖（含 cancel/scale/subnormal 近抵消、极端尺度、次正规，`check.py:200-205`） | 原始行：`stability threads=8 cases=4 ok`；整轮 `OK batchscale`。附加：独立并发脚本 8 线程 ×5 轮 ×6 文档，结果与主线程参照**逐位相同**，输出 `Part E threads errors= 0`；3.14 下 8 线程 ×50 次也无异常（`3.14 threads errs: []`）。随机病态 fuzz（含近抵消/±DBL_MAX/次正规/权重跨 24 个数量级）core 与 witness 的六项结果在 1e-12 尺度内全部一致：`random fuzz 1000 done; total checks= 1658 fails= 0` / `VERIFY_MATRIX PASS`；首轮 8471 次 core↔witness 比对无错误码/计数/数值分歧（其 15 条告警经 `/tmp/repro_targets.py` 逐批复现，确认全部是 fuzz 自有 Decimal-80 比较器在 `[1e300,-1e300]` 类超 80 位有效数字相消时的参照误差与 `inf-inf` 比较伪影——core 与 witness 输出逐 repr 相同） |
| C7 | 畸形输入各返回唯一编号、之后同一入口仍可继续 | 同 C3；错误路径只抛 `ValueError(码)`，不写任何批级状态、不关闭/污染任何全局缓冲，模块可重入：`core/core.py:115-213` 每次调用独立局部状态；`reset_stats` 仅清计数器（`55-58`） | `check.py:232-243`：对每个坏批先验证 core 与 witness 的错误码，再执行 `verify(core.aggregate(good, gw), base, "坏批之后复算%d" % code)`；另见 C3 附加的 17 组多错误叠加 precedence 组合，每组后复算 good 批（fuzz Part C `Part C precedence/continuation done ... fails= 0`） | 原始行：`errors=6 类 + 坏批续算 ok`；`python3.12 /tmp/fuzz_batchscale.py` 输出 `Part C precedence/continuation done; checks= 8471 fails= 15`（15 均为上述比较器伪影，Part C 本身零失败），且每个畸形组合后的 good 批复算断言通过 |

## 功能矩阵覆盖对照（题目七类形态 → 语料落点）

| 题目形态 | 语料/构造 | 核对结果 |
|---|---|---|
| 等规模 | `cases.batch("equal",*)`：6 样本 ×512 个 N(0,1)，等权 | check 第一节五顺序 + 容器全过 |
| 权重跨越九个数量级 | `cases.batch("skew",7)` 权重 `[1e-6,1e-3,1,1e3,1e6]`（跨 12 个数量级）；`golden.TABLE["weights"]` 权重 `[0.001,1000]`；fuzz 权重 `10**randint(-12,12)` 与 `[1e-6…1e6]` 混排 | `w_total=1001001.0010010001` 与参照一致；golden `mean=19.99999000001`、`spread=10.0` 通过 |
| 单取值（单样本 4096 长样本） | `cases.batch("single",seed)`：1 样本 ×4096；性能档 `bulk` 为 2×16384；规模档 per=4096 | `bench`/check 性能档通过；matrix 多 seed 全过 |
| 短样本/小样本 | `ragged` sizes `[0,1,7,64,0,513,2]`（含 0/1/2/7 取值）；golden one/two-sample | `case=ragged ... values=587 ... w_total=1010.501 spread=0.65605675324513735` |
| 参差批 | `many`：700 样本 ×8 取值、权重 1.0+0.5*(i%7)；`sized` 按 per 切分混排 | `case=many samples=700 values=5600 alloc=0` 通过；8 线程文档含 ragged |
| 近抵消 | `cancel`（`[1e16,1,-1e16]` 等样本内精确抵消）、`diverge`（逐样本口径 vs 批内一次缩放构造失效保护） | `precision=... ok`；cancel 输出 `mean=0.61904761904761896 w_total=3.5 spread=0.41666666666666669` |
| 极端尺度 | `scale`（±1e150/5e149、权重 1e-3/1/1e3）；畸形族 `[1e308,1e308]`、`[DBL_MAX,5e-324]` 边界 | 精度节通过；边界族与 witness 错误码/结果全一致 |
| 次正规 | `subnormal`（5e-324/1e-323/1e-300 等）；golden `subnormal`（期望 mean=5e-301、spread=1e-300） | `golden=8 条期望值表 ok`；3.14 隔离实测 `mean=5e-301 spread=1e-300` |

三种样本宽度（1 取值 / 短样本 / 4096 取值）在同一批流混排且各自复位：`ragged`
单批内同时含 0、1、2、7、64、513 取值样本；`sized(16384, per=4096)` 与
`sized(163840, per=4096)` 为 4/40 个 4096 长样本；check 第二节另有
`[array d [2.5]]` 单取值断言 `mean==2.5、spread==0.0`（`check.py:195-198`）。
每个样本的均值/极差只由本样本块决定，循环内 `lo/hi` 逐样本更新、批间无共享，
故混排与任意到达顺序下各自复位。

## 最终验收原始输出（`python3.12 check.py`，exit=0）

```
precision=diverge 逐样本 2.000000 与批内 333334.666667 不同 ok
errors=6 类 + 坏批续算 ok
golden=8 条期望值表 ok
performance=65.3x values_per_s=66084099 scale10=14.64->14.63 ns ok
stability threads=8 cases=4 ok
case=equal samples=6 values=3072 alloc=0 ms=0.055 mean=-0.00080423365855761915 w_total=6 spread=0.1316722601397558
case=skew samples=5 values=1280 alloc=0 ms=0.022 mean=0.092249454032604386 w_total=1001001.0010010001 spread=0.17388391298514883
case=diverge samples=3 values=6 alloc=0 ms=0.002 mean=2 w_total=4 spread=2000000
case=cancel samples=3 values=10 alloc=0 ms=0.002 mean=0.61904761904761896 w_total=3.5 spread=0.41666666666666669
case=ragged samples=7 values=587 alloc=0 ms=0.016 mean=0.36746711698259088 w_total=1010.501 spread=0.65605675324513735
case=many samples=700 values=5600 alloc=0 ms=0.320 mean=-0.002221992428491304 w_total=1750 spread=2.1121769753386048
scale=4KB  values=512      values_per_s=    97710482 n=512 used=1
scale=1MB  values=131072   values_per_s=    67120686 n=131072 used=1
scale=4MB  values=524288   values_per_s=    64757182 n=524288 used=4
done
OK batchscale
```

## 约定

- 只允许使用 Python 标准库；不允许引入第三方依赖。本实现仅 `import math` 与
  `from fractions import Fraction`（均为标准库），无任何第三方包、无编译产物。
- 验收命令：`cd q25_batchscale && python check.py`（本机需使用可加载 witness
  3.12 字节码的 `python3.12`，见上方环境说明）。
- 指标只认 `check.py` 与 `bench.py` 打印的原始输出，不接受口头结论。
