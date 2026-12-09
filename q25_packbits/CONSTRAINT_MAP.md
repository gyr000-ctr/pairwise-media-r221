# 约束核对表：q25_packbits

每条约束都必须能追到代码位置、对应测试与一次运行输出；缺任一项即视为该约束未完成。
**改动检查脚本或测试即视为对应约束未完成（改检查脚本 = 约束未完成）。**

| # | 约束 | 代码位置 | 对应测试 | 运行输出（命令 + 原始行） |
|---|---|---|---|---|
| C1 | 位宽 1..32、空流、单值、全 1、极值混排、未对齐尾字结果与两份参照逐项一致 | `src/lib.rs:198` `unpack`（`src/lib.rs:215` 一次 8 字节未对齐加载快路径 + `src/lib.rs:244` 尾部逐位回退） | `tests/spec.rs:102` `all_widths_match_references`、`tests/spec.rs:112` `empty_single_and_extremes`、`tests/spec.rs:147` `unaligned_tail_words` | `cargo test --release --offline -q` → `running 8 tests` … `test result: ok. 8 passed; 0 failed; 0 ignored` |
| C2 | 同一份位流上比现状实现快 20 倍以上，单核每秒 ≥1 亿个取值 | `src/lib.rs:198` `unpack`（`baseline` 保持只读） | `tests/spec.rs:220` `speedup_over_baseline`（`assert!(rate >= 1.0e8)`、`assert!(ratio >= 20.0)`） | `cargo test --release --offline --test spec -- --nocapture` → `speedup=114.52x base_ms=69.299 cur_ms=0.605 rate=1732831176/s` |
| C3 | 单次调用堆分配次数为 0、分配峰值 0 字节，且不随输入增长 | `src/lib.rs:198` `unpack`（全程借用输入切片，无 `Vec`/`Box`）；`measure` 记账见 `src/lib.rs:77` | `tests/spec.rs:204` `zero_heap_allocation`（小档 2731 值、大档 699051 值各断言 `allocs == 0`、`peak == 0`） | `cargo run --release --offline --bin bench` → `packbits peak_extra=0 B allocs=0`；`cargo test … --nocapture` → `4KB … allocs=0 peak=0`、`1MB … allocs=0 peak=0`、`4MB … allocs=0 peak=0` |
| C4 | 4 KB / 1 MB / 4 MB 三档逐档测吞吐与分配 | `src/lib.rs:198` `unpack` | `tests/spec.rs:252` `size_matrix`（`("4KB", 2_731)`、`("1MB", 699_051)`、`("4MB", 2_796_202)`，每档断言计数、参照、分配与 `dt < 0.5`） | `cargo test --release --offline --test spec -- --nocapture` → `4KB bytes=3776 values=2731 rate=1.437 Gvalue/s allocs=0 peak=0` / `1MB bytes=961216 values=699051 rate=0.885 Gvalue/s allocs=0 peak=0` / `4MB bytes=3844800 values=2796202 rate=1.727 Gvalue/s allocs=0 peak=0` |
| C5 | 头部不足 / 位宽越界 / 保留字段非零 / 计数超上限 / 长度不符各返回唯一错误码，不 panic | `src/lib.rs:91` `Code`（40001..40005）；校验在 `src/lib.rs:117` `header`（`unpack` 首行 `header(data)?` 转发） | `tests/spec.rs:160` `error_codes_are_fixed_numbers`（空/15 字节→40003、位宽 0/33→40001、flags/保留→40002、`MAX_COUNT+1`→40004、少一字节/多一字节→40005，末行验证坏输入后入口仍可用） | `cargo test --release --offline -q` → `running 8 tests` / `........` / `test result: ok. 8 passed; 0 failed`（无 panic 行） |
| C6 | 8 线程并发结果与单线程逐项一致，无数据竞争 | `src/lib.rs:198` `unpack`（纯函数，无共享可变状态） | `tests/spec.rs:278` `concurrent_matches_single`（`std::thread::scope` 起 8 线程、每线程 2 次解包，逐项 `same` 且并发后复算） | `cargo test --release --offline -q` → `test result: ok. 8 passed; 0 failed; 0 ignored`（含 `concurrent_matches_single` 通过） |
| C7 | 总数、总和、最值与异或全部用整数精确累加，不引入精度损失 | `src/lib.rs:209`–`212`（`sum: u64` 逐值相加、`min/max: u32` 比较、`xor: u32` 按位异或，无浮点）；`Report` 字段 `src/lib.rs:105` | 各功能测试用 `same()`（`tests/spec.rs:84`，`assert_eq!` 逐位/逐值比较），`tests/spec.rs:102/112/147/252` 均与整数参照 `manual` 比对，且与 `baseline` 比对 | `cargo test --release --offline -q` → `test result: ok. 8 passed; 0 failed; 0 ignored`；无任何浮点容差断言 |

## 约定

- 只允许使用标准库，不引入第三方 crate，离线构建。
- 验收命令：`cd q25_packbits && cargo test --release --offline -q`。
- 指标只认测试与 `bench` 打印的原始输出，不接受口头结论。
