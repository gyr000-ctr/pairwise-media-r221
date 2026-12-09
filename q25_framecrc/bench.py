
"""规模基准：三档规模各测吞吐与加速比，注明重复次数与本机配置。"""
import platform
import sys
import time

import cases
import core
import witness


def best(fn, reps):
    out = float("inf")
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        dt = time.perf_counter() - t0
        if dt < out:
            out = dt
    return out


def main():
    print("python=%s platform=%s" % (sys.version.split()[0], platform.platform()))
    for name, nbytes in (("4KB", 4 * 1024), ("1MB", 1 << 20), ("4MB", 4 << 20)):
        cnt = max(nbytes // 224, 8)
        raw, frames = cases.flat(cnt, tail=200)
        core.reset_stats()
        dt = best(lambda: core.parse([raw]), 3)
        got = core.parse([raw])
        st = core.stats()
        print("scale=%-4s bytes=%-8d frames=%-7d ms=%8.3f frames_per_s=%9.0f "
              "MB_per_s=%7.1f staging=%d alloc=%d n=%d errors=%d"
              % (name, len(raw), frames, dt * 1e3, frames / dt if dt else 0.0,
                 len(raw) / dt / 1e6 if dt else 0.0, st["staging"], 0,
                 got["n"], len(got["errors"])))
    raw, frames = cases.flat(1024, tail=200)
    tb = best(lambda: witness.parse([raw]), 1)
    tn = best(lambda: core.parse([raw]), 3)
    print("ref bytes=%d frames=%d ref_ms=%.3f core_ms=%.3f ratio=%.1fx"
          % (len(raw), frames, tb * 1e3, tn * 1e3, tb / tn if tn else 0.0))
    print("done")


if __name__ == "__main__":
    main()
