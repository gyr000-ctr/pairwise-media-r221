
import time

import cases
import core


def main():
    for case in ("one", "unique", "cancel", "scale", "few", "many", "overlap"):
        parts, updates, _mx = cases.shards(case, 11)
        core.reset_stats()
        t0 = time.perf_counter()
        got = core.sync(parts)
        dt = (time.perf_counter() - t0) * 1e3
        st = core.stats()
        print("case=%s shards=%d updates=%d alloc=%d ms=%.3f dim=%d nz=%d sum=%.17g "
              "l2=%.17g max_abs=%.12g argmax=%d dup=%d"
              % (case, len(parts), got["updates"], st["alloc"], dt, got["dim"],
                 got["nz"], got["sum"], got["l2"], got["max_abs"], got["argmax"],
                 got["dup"]))
    for name, count in (("4KB", 409), ("1MB", 104857), ("4MB", 419430)):
        parts, n = cases.sized(count, seed=count)
        best = 0.0
        for _ in range(3):
            t0 = time.perf_counter()
            got = core.sync(parts)
            dt = time.perf_counter() - t0
            rate = n / dt if dt > 0 else 0.0
            if rate > best:
                best = rate
        print("scale=%-4s updates=%-8d updates_per_s=%12.0f nz=%d"
              % (name, n, best, got["nz"]))
    print("done")


if __name__ == "__main__":
    main()
