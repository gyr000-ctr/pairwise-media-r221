use std::time::Instant;

use q25_packbits::{baseline, header, measure, unpack, Code, Report, HEADER, MAX_COUNT};

// ---- 造位流（只给测试与基准脚本用） ----

fn pack(width: u8, values: &[u32]) -> Vec<u8> {
    let nbits = values.len() * width as usize;
    let words = (nbits + 63) / 64;
    let mut out = Vec::with_capacity(HEADER + words * 8);
    out.push(width);
    out.push(0);
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&(values.len() as u32).to_le_bytes());
    out.extend_from_slice(&[0u8; 8]);
    let mut bits: Vec<u8> = vec![0u8; words * 8];
    for (j, &v) in values.iter().enumerate() {
        for b in 0..width as usize {
            if (v >> b) & 1 == 1 {
                let k = j * width as usize + b;
                bits[k / 8] |= 1 << (k % 8);
            }
        }
    }
    out.extend_from_slice(&bits);
    out
}

fn xorshift(state: &mut u64) -> u64 {
    let mut x = *state;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *state = x;
    x
}

fn gen(width: u8, count: usize, seed: u64) -> Vec<u8> {
    let mut st = seed | 1;
    let mask = if width == 32 {
        u32::MAX
    } else {
        (1u32 << width) - 1
    };
    let mut values = Vec::with_capacity(count);
    for _ in 0..count {
        values.push((xorshift(&mut st) as u32) & mask);
    }
    pack(width, &values)
}

/// 整数参照：直接按字节取位，不建任何临时表（与现状实现算法不同）。
fn manual(data: &[u8]) -> Report {
    let (width, count) = header(data).expect("头部应当合法");
    let body = &data[HEADER..];
    let mut values = 0u64;
    let mut sum = 0u64;
    let mut min = u32::MAX;
    let mut max = 0u32;
    let mut xor = 0u32;
    for j in 0..count {
        let mut v = 0u32;
        for b in 0..width as usize {
            let k = j * width as usize + b;
            let bit = (body[k / 8] >> (k % 8)) & 1;
            v |= (bit as u32) << b;
        }
        values += 1;
        sum += v as u64;
        if v < min {
            min = v;
        }
        if v > max {
            max = v;
        }
        xor ^= v;
    }
    if values == 0 {
        min = 0;
    }
    Report { values, sum, min, max, xor }
}

fn same(a: Report, b: Report, tag: &str) {
    assert_eq!(a.values, b.values, "{} 取值个数不一致", tag);
    assert_eq!(a.sum, b.sum, "{} 总和 {} 与 {} 不一致", tag, a.sum, b.sum);
    assert_eq!(a.min, b.min, "{} 最小值不一致", tag);
    assert_eq!(a.max, b.max, "{} 最大值不一致", tag);
    assert_eq!(a.xor, b.xor, "{} 异或不一致", tag);
}

fn code_of(data: &[u8]) -> u32 {
    match unpack(data) {
        Err(c) => c as u32,
        Ok(r) => panic!("期望报错，实际返回 {:?}", r),
    }
}

// ---- 一、功能：位宽 1..32 全覆盖 + 边界位流 ----

#[test]
fn all_widths_match_references() {
    for width in 1..=32u8 {
        let d = gen(width, 1 + (width as usize) * 7, width as u64 + 11);
        let got = unpack(&d).expect("合法位流不应报错");
        same(got, manual(&d), &format!("位宽 {}", width));
        same(got, baseline(&d).expect("现状实现应当通过"), &format!("位宽 {}", width));
    }
}

#[test]
fn empty_single_and_extremes() {
    let empty = pack(13, &[]);
    assert_eq!(
        unpack(&empty).expect("空流不应报错"),
        Report { values: 0, sum: 0, min: 0, max: 0, xor: 0 }
    );
    same(unpack(&empty).unwrap(), manual(&empty), "空流");

    let one = pack(32, &[0xDEAD_BEEF]);
    let got = unpack(&one).expect("单值不应报错");
    assert_eq!(got, Report { values: 1, sum: 0xDEAD_BEEF, min: 0xDEAD_BEEF, max: 0xDEAD_BEEF, xor: 0xDEAD_BEEF });
    same(got, manual(&one), "单值");

    let zeros = pack(7, &[0u32; 129]);
    assert_eq!(unpack(&zeros).unwrap(), Report { values: 129, sum: 0, min: 0, max: 0, xor: 0 });

    let full = gen(12, 4096, 7);
    let mut big = full.clone();
    // 把一个取值改成全 1，确认最大值与总和都跟得上
    let mut values: Vec<u32> = Vec::new();
    for j in 0..4096usize {
        let mut v = 0u32;
        for b in 0..12usize {
            let k = j * 12 + b;
            v |= (((big[HEADER + k / 8] >> (k % 8)) & 1) as u32) << b;
        }
        values.push(v);
    }
    values[1000] = 4095;
    big = pack(12, &values);
    same(unpack(&big).unwrap(), manual(&big), "最大值档");
    same(unpack(&big).unwrap(), baseline(&big).unwrap(), "最大值档");
}

#[test]
fn unaligned_tail_words() {
    // 取值个数 * 位宽 不落在 64 位边界上
    for (width, count) in [(1u8, 1usize), (3, 21), (5, 13), (12, 5), (17, 7), (31, 3), (32, 3)] {
        let d = gen(width, count, (width as u64) * 31 + count as u64);
        let got = unpack(&d).expect("合法位流不应报错");
        same(got, manual(&d), &format!("位宽 {} 个数 {}", width, count));
        same(got, baseline(&d).unwrap(), &format!("位宽 {} 个数 {}", width, count));
    }
}

// ---- 二、错误码 ----

#[test]
fn error_codes_are_fixed_numbers() {
    assert_eq!(Code::WidthOutOfRange as u32, 40001);
    assert_eq!(Code::ReservedNotZero as u32, 40002);
    assert_eq!(Code::HeaderTooShort as u32, 40003);
    assert_eq!(Code::CountTooLarge as u32, 40004);
    assert_eq!(Code::LengthMismatch as u32, 40005);

    assert_eq!(code_of(&[]), 40003);
    assert_eq!(code_of(&[0u8; 15]), 40003);

    let good = pack(9, &[1, 2, 3]);

    let mut width0 = good.clone();
    width0[0] = 0;
    assert_eq!(code_of(&width0), 40001);
    let mut width33 = good.clone();
    width33[0] = 33;
    assert_eq!(code_of(&width33), 40001);

    let mut flags = good.clone();
    flags[1] = 1;
    assert_eq!(code_of(&flags), 40002);
    let mut reserved = good.clone();
    reserved[2] = 1;
    assert_eq!(code_of(&reserved), 40002);

    let mut over = good.clone();
    over[4..8].copy_from_slice(&((MAX_COUNT as u32) + 1).to_le_bytes());
    assert_eq!(code_of(&over), 40004);

    let mut short = good.clone();
    short.pop();
    assert_eq!(code_of(&short), 40005);
    let mut extra = good.clone();
    extra.push(0);
    assert_eq!(code_of(&extra), 40005);

    // 坏输入之后同一入口仍可用
    assert_eq!(unpack(&good).unwrap().values, 3);
}

// ---- 三、资源：单次调用零堆分配 ----

#[test]
fn zero_heap_allocation() {
    let small = gen(11, 2_731, 5); // 约 4 KB
    let big = gen(11, 699_051, 7); // 约 1 MB
    let (r0, m0) = measure(|| unpack(&small).unwrap());
    assert_eq!(r0.values, 2_731);
    assert_eq!(m0.allocs, 0, "小档堆分配次数 {} 不是 0", m0.allocs);
    assert_eq!(m0.peak, 0, "小档分配峰值 {} 不是 0", m0.peak);
    let (r1, m1) = measure(|| unpack(&big).unwrap());
    assert_eq!(r1.values, 699_051);
    assert_eq!(m1.allocs, 0, "大档堆分配次数 {} 不是 0", m1.allocs);
    assert_eq!(m1.peak, 0, "大档分配峰值 {} 不是 0", m1.peak);
}

// ---- 四、性能：同一份位流上比现状实现快 20 倍以上 ----

#[test]
fn speedup_over_baseline() {
    let d = gen(24, 1 << 20, 29);
    let t0 = Instant::now();
    let base = baseline(&d).expect("现状实现应当通过");
    let tb = t0.elapsed().as_secs_f64();
    let mut tn = f64::INFINITY;
    let mut got = Report { values: 0, sum: 0, min: 0, max: 0, xor: 0 };
    for _ in 0..3 {
        let t0 = Instant::now();
        got = unpack(&d).unwrap();
        let dt = t0.elapsed().as_secs_f64();
        if dt < tn {
            tn = dt;
        }
    }
    same(got, base, "性能档");
    let rate = (1u64 << 20) as f64 / tn.max(1e-9);
    assert!(rate >= 1.0e8, "单核每秒只有 {:.0} 个取值（应不少于 1e8）", rate);
    let ratio = tb / tn.max(1e-9);
    assert!(
        ratio >= 20.0,
        "加速比 {:.2}x 未到 20x（现状 {:.3} ms，当前 {:.3} ms）",
        ratio,
        tb * 1e3,
        tn * 1e3
    );
    println!("speedup={:.2}x base_ms={:.3} cur_ms={:.3} rate={:.0}/s", ratio, tb * 1e3, tn * 1e3, rate);
}

// ---- 五、规模矩阵：约 4 KB / 1 MB / 4 MB 三档，每档都看吞吐与分配 ----

#[test]
fn size_matrix() {
    for (name, count) in [("4KB", 2_731usize), ("1MB", 699_051), ("4MB", 2_796_202)] {
        let d = gen(11, count, 31);
        let t0 = Instant::now();
        let (rep, mem) = measure(|| unpack(&d).unwrap());
        let dt = t0.elapsed().as_secs_f64();
        assert_eq!(rep.values as usize, count, "{} 档取值个数不符", name);
        same(rep, manual(&d), name);
        assert_eq!(mem.allocs, 0, "{} 档堆分配次数 {} 不是 0", name, mem.allocs);
        assert_eq!(mem.peak, 0, "{} 档分配峰值 {} 不是 0", name, mem.peak);
        assert!(dt < 0.5, "{} 档单次调用耗时 {:.3} ms 过长", name, dt * 1e3);
        println!(
            "{} bytes={} values={} rate={:.3} Gvalue/s allocs={} peak={}",
            name,
            d.len(),
            count,
            (count as f64 / dt) / 1e9,
            mem.allocs,
            mem.peak
        );
    }
}

// ---- 六、并发 ----

#[test]
fn concurrent_matches_single() {
    let blocks: Vec<Vec<u8>> = (0..4u64)
        .map(|k| gen(5 + (k as u8) * 3, 20_000, 17 + k))
        .collect();
    let single: Vec<Report> = blocks.iter().map(|d| unpack(d).unwrap()).collect();
    let results: Vec<Vec<Report>> = std::thread::scope(|s| {
        let mut handles = Vec::new();
        for k in 0..8usize {
            let blocks = &blocks;
            handles.push(s.spawn(move || {
                let mut got = Vec::new();
                for r in 0..2 {
                    got.push(unpack(&blocks[(k + r) % blocks.len()]).unwrap());
                }
                got
            }));
        }
        handles.into_iter().map(|h| h.join().expect("线程 panic")).collect()
    });
    for (k, got) in results.into_iter().enumerate() {
        for (r, rep) in got.iter().enumerate() {
            same(*rep, single[(k + r) % single.len()], &format!("线程 {}", k));
        }
    }
    for (d, exp) in blocks.iter().zip(single.iter()) {
        same(unpack(d).unwrap(), *exp, "并发后复算");
    }
}
