
import time

import cases
import core


def main():
    for case in ("normal", "skewed", "bimodal", "tail", "tiny", "huge",
                 "cancel", "cross", "constant"):
        blob, n = cases.values(case, 11)
        core.reset_stats()
        t0 = time.perf_counter()
        got = core.shape(blob)
        dt = (time.perf_counter() - t0) * 1e3
        st = core.stats()
        print("case=%s values=%d alloc=%d ms=%.3f mean=%.17g m2=%.17g skew=%.12g "
              "kurt=%.12g" % (case, n, st["alloc"], dt, got["mean"], got["m2"],
                              got["skew"], got["kurt"]))
    for name, case in (("8KB", "normal"), ("1MB", "mid"), ("128KB", "wide")):
        blob, n = cases.values(case, 5)
        best = 0.0
        for _ in range(3):
            t0 = time.perf_counter()
            got = core.shape(blob)
            dt = time.perf_counter() - t0
            rate = n / dt if dt > 0 else 0.0
            if rate > best:
                best = rate
        print("scale=%-4s values=%-8d values_per_s=%12.0f skew=%.12g"
              % (name, n, best, got["skew"]))
    print("done")


if __name__ == "__main__":
    main()
