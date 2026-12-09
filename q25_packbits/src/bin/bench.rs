use std::time::Instant;

use q25_packbits::{baseline, measure, unpack, HEADER};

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

fn main() {
    let mut st = 29u64 | 1;
    let mask = (1u32 << 24) - 1;
    let mut values = Vec::with_capacity(1 << 20);
    for _ in 0..(1usize << 20) {
        values.push((xorshift(&mut st) as u32) & mask);
    }
    let d = pack(24, &values);

    let t0 = Instant::now();
    let base = baseline(&d).expect("现状实现应当通过");
    let tb = t0.elapsed().as_secs_f64();

    let mut tn = f64::INFINITY;
    let mut peak = 0usize;
    let mut allocs = 0u64;
    for _ in 0..3 {
        let t0 = Instant::now();
        let (rep, mem) = measure(|| unpack(&d).unwrap());
        let dt = t0.elapsed().as_secs_f64();
        if dt < tn {
            tn = dt;
        }
        peak = mem.peak;
        allocs = mem.allocs;
        assert_eq!(rep.values, 1 << 20);
        std::hint::black_box(rep);
    }
    println!(
        "packbits bytes={} values={} base_ms={:.3} cur_ms={:.3} ratio={:.2}x ns_per_value={:.3}",
        d.len(),
        1u64 << 20,
        tb * 1e3,
        tn * 1e3,
        tb / tn.max(1e-9),
        tn * 1e9 / (1u64 << 20) as f64
    );
    println!(
        "packbits peak_extra={} B allocs={} base_sum={} base_xor={}",
        peak,
        allocs,
        base.sum,
        base.xor
    );
    for width in [1u8, 3, 7, 12, 17, 24, 31, 32] {
        let mut st = (width as u64) | 1;
        let mask = if width == 32 {
            u32::MAX
        } else {
            (1u32 << width) - 1
        };
        let mut vals = Vec::with_capacity(200_000);
        for _ in 0..200_000 {
            vals.push((xorshift(&mut st) as u32) & mask);
        }
        let d = pack(width, &vals);
        let t0 = Instant::now();
        let (rep, mem) = measure(|| unpack(&d).unwrap());
        let dt = t0.elapsed().as_secs_f64();
        println!(
            "width={:2} bytes={} values={} Mvalue_per_s={:.1} allocs={} peak={} sum={}",
            width,
            d.len(),
            rep.values,
            (200_000.0 / dt) / 1e6,
            mem.allocs,
            mem.peak,
            rep.sum
        );
    }
}
