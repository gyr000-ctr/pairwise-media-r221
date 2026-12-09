//! 定宽位打包解包统计：现状实现与待提速的高频调用段入口。
//!
//! 位流布局：16 字节头（位宽 u8、保留 u8、保留 u16 小端、取值个数 u32 小端、
//! 其后 8 字节保留），随后是 ceil(取值个数 * 位宽 / 64) 个小端 u64 字。取值按 LSB
//! 优先连续紧密排列：第 j 个取值占位流的第 j*位宽 到 (j+1)*位宽-1 位，第 k 位是
//! 第 k/8 字节的第 k%8 位。

use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;

// ---- 堆分配观测：记录本线程的新增峰值与分配次数 ----

thread_local! {
    static LIVE: Cell<isize> = const { Cell::new(0) };
    static PEAK: Cell<isize> = const { Cell::new(0) };
    static ALLOCS: Cell<u64> = const { Cell::new(0) };
}

pub struct Tracker;

unsafe impl GlobalAlloc for Tracker {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        let p = System.alloc(layout);
        if !p.is_null() {
            count();
            bump(layout.size() as isize);
        }
        p
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        System.dealloc(ptr, layout);
        shrink(layout.size() as isize);
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        let p = System.realloc(ptr, layout, new_size);
        if !p.is_null() {
            count();
            bump(new_size as isize - layout.size() as isize);
        }
        p
    }
}

fn count() {
    let _ = ALLOCS.try_with(|c| c.set(c.get() + 1));
}

fn bump(d: isize) {
    let _ = LIVE.try_with(|live| {
        let n = live.get() + d;
        live.set(n);
        let _ = PEAK.try_with(|peak| {
            if n > peak.get() {
                peak.set(n);
            }
        });
    });
}

fn shrink(d: isize) {
    let _ = LIVE.try_with(|live| live.set(live.get() - d));
}

#[global_allocator]
static GLOBAL: Tracker = Tracker;

/// 一次调用的分配记账。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Mem {
    pub peak: usize,
    pub allocs: u64,
}

/// 在闭包执行期间记录本线程的新增分配峰值与分配次数。
pub fn measure<R>(f: impl FnOnce() -> R) -> (R, Mem) {
    let base = LIVE.with(|c| c.get());
    PEAK.with(|p| p.set(base));
    ALLOCS.with(|c| c.set(0));
    let r = f();
    let peak = PEAK.with(|p| p.get());
    let allocs = ALLOCS.with(|c| c.get());
    (r, Mem { peak: (peak - base).max(0) as usize, allocs })
}

// ---- 错误码 ----

#[repr(u32)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Code {
    /// 位宽为 0 或超过 32。
    WidthOutOfRange = 40001,
    /// 保留字节或保留字非零。
    ReservedNotZero = 40002,
    /// 头部不足 16 字节。
    HeaderTooShort = 40003,
    /// 取值个数超过 4194304。
    CountTooLarge = 40004,
    /// 字数据长度与声明不符（含尾部多余字节）。
    LengthMismatch = 40005,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Report {
    pub values: u64,
    pub sum: u64,
    pub min: u32,
    pub max: u32,
    pub xor: u32,
}

pub const MAX_COUNT: usize = 4_194_304;
pub const HEADER: usize = 16;

/// 解析头部，返回 (位宽, 取值个数)；错误码优先级见 Code 的文档。
pub fn header(data: &[u8]) -> Result<(u8, usize), Code> {
    if data.len() < HEADER {
        return Err(Code::HeaderTooShort);
    }
    let width = data[0];
    let flags = data[1];
    let reserved = u16::from_le_bytes([data[2], data[3]]);
    let count = u32::from_le_bytes([data[4], data[5], data[6], data[7]]) as usize;
    if count > MAX_COUNT {
        return Err(Code::CountTooLarge);
    }
    let mut t = 8usize;
    let mut tail = 0u64;
    while t < HEADER {
        tail |= (data[t] as u64) << (8 * t);
        t += 1;
    }
    if flags != 0 || reserved != 0 || tail != 0 {
        return Err(Code::ReservedNotZero);
    }
    if width == 0 || width > 32 {
        return Err(Code::WidthOutOfRange);
    }
    let words = (count * width as usize + 63) / 64;
    if data.len() != HEADER + words * 8 {
        return Err(Code::LengthMismatch);
    }
    Ok((width, count))
}

/// 现状实现：每个取值都新申请一块临时表，把该值的位逐位摊进去，再按位拼回。
pub fn baseline(data: &[u8]) -> Result<Report, Code> {
    let (width, count) = header(data)?;
    let body = &data[HEADER..];
    let w = width as usize;
    let mut values = 0u64;
    let mut sum = 0u64;
    let mut min = u32::MAX;
    let mut max = 0u32;
    let mut xor = 0u32;
    let mut j = 0usize;
    while j < count {
        let mut one: Vec<u8> = Vec::new();
        let mut b = 0usize;
        while b < w {
            let k = j * w + b;
            one.push((body[k >> 3] >> (k & 7)) & 1);
            b += 1;
        }
        let mut v = 0u32;
        let mut b = 0usize;
        while b < w {
            if one[b] == 1 {
                v |= 1u32 << b;
            }
            b += 1;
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
        j += 1;
    }
    if values == 0 {
        min = 0;
    }
    Ok(Report { values, sum, min, max, xor })
}

// ---- 待实现 ----

/// 返回取值个数、总和、最小值、最大值与异或；错误码见 Code。
/// 空流的 min 与 max 均为 0。
///
/// 实现不分配任何堆内存：对每个取值按位偏移做一次 8 字节小端未对齐加载，
/// 右移去掉字内偏移后按位宽掩码；仅末尾不足 8 字节可读的少数取值退回逐位读取。
pub fn unpack(data: &[u8]) -> Result<Report, Code> {
    let (width, count) = header(data)?;
    if count == 0 {
        return Ok(Report { values: 0, sum: 0, min: 0, max: 0, xor: 0 });
    }

    let body = &data[HEADER..];
    let w = width as usize;
    let mask: u64 = if w == 32 { u32::MAX as u64 } else { (1u64 << w) - 1 };

    let mut sum = 0u64;
    let mut min = u32::MAX;
    let mut max = 0u32;
    let mut xor = 0u32;

    // 能用一次 8 字节加载安全覆盖的取值个数：条件 (j*w)/8 + 8 <= body.len()，
    // 即 j*w <= (body.len() - 8) * 8 + 7。
    let fast = if body.len() >= 8 {
        let max_bits = (body.len() - 8) * 8 + 7;
        let n = max_bits / w + 1;
        n.min(count)
    } else {
        0
    };

    let base = body.as_ptr();
    let mut j = 0usize;
    while j < fast {
        let k = j * w;
        let byte = k >> 3;
        let shift = (k & 7) as u32;
        // SAFETY: fast 的取值保证 byte + 8 <= body.len()，且 base 指向 body 起点。
        let word = unsafe { (base.add(byte) as *const u64).read_unaligned() };
        let v = ((u64::from_le(word) >> shift) & mask) as u32;
        sum += v as u64;
        if v < min {
            min = v;
        }
        if v > max {
            max = v;
        }
        xor ^= v;
        j += 1;
    }

    // 尾部：剩余取值不会超过约 64/w + 1 个，逐位读取即可，代价可忽略。
    while j < count {
        let k = j * w;
        let mut v = 0u32;
        let mut b = 0usize;
        while b < w {
            let kk = k + b;
            let bit = (body[kk >> 3] >> (kk & 7)) & 1;
            v |= (bit as u32) << b;
            b += 1;
        }
        sum += v as u64;
        if v < min {
            min = v;
        }
        if v > max {
            max = v;
        }
        xor ^= v;
        j += 1;
    }

    Ok(Report { values: count as u64, sum, min, max, xor })
}
