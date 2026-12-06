"""CI: сколько длится опрос железа (snapshot) — первый и повторные."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dockwatch as dw  # noqa: E402

for i in range(4):
    t = time.perf_counter()
    dw.snapshot()
    print(f"snapshot {i + 1}: {1000 * (time.perf_counter() - t):.0f} ms")
    time.sleep(1)
