
import time

import cases
import core


def main():
    for case in ("equal", "skew", "diverge", "cancel", "ragged", "many"):
        samples, weights = cases.batch(case, 11)
        core.reset_stats()
        t0 = time.perf_counter()
        got = core.aggregate(samples, weights)
        dt = (time.perf_counter() - t0) * 1e3
        st = core.stats()
        print("case=%s samples=%d values=%d alloc=%d ms=%.3f mean=%.17g w_total=%.17g "
              "spread=%.17g" % (case, len(samples), got["n"], st["alloc"], dt,
                                got["mean"], got["w_total"], got["spread"]))
    for name, count in (("4KB", 512), ("1MB", 131072), ("4MB", 524288)):
        samples, weights = cases.sized(count, per=131072, seed=count)
        best = 0.0
        for _ in range(3):
            t0 = time.perf_counter()
            got = core.aggregate(samples, weights)
            dt = time.perf_counter() - t0
            rate = count / dt if dt > 0 else 0.0
            if rate > best:
                best = rate
        print("scale=%-4s values=%-8d values_per_s=%12.0f n=%d used=%d"
              % (name, count, best, got["n"], got["used"]))
    print("done")


if __name__ == "__main__":
    main()
