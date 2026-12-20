import json
import math
import os
import statistics
import time
import urllib.request

BASE = os.environ["CF_URL"].rstrip("/")
LAT = 37.29667
LON = 126.83559
RUNS = int(os.environ.get("RUNS", "15"))

def fetch(engine, radius_m):
    url = f"{BASE}/api/parties/search?lat={LAT}&lon={LON}&radius_m={radius_m}&engine={engine}"
    t0 = time.perf_counter()
    with urllib.request.urlopen(url, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    http_ms = (time.perf_counter() - t0) * 1000.0
    return data["count"], float(data["query_elapsed_ms"]), http_ms

def p95(vals):
    s = sorted(vals)
    idx = max(0, math.ceil(len(s) * 0.95) - 1)
    return s[idx]

print("engine  | radius_m | count | srv_avg_ms | srv_p95_ms | http_avg_ms")
print("--------|----------|-------|------------|------------|------------")
for radius_m in (500, 1000, 2000):
    for engine in ("postgis", "valkey"):
        fetch(engine, radius_m)  # warmup 1회 제외
        srv_times = []
        http_times = []
        last_cnt = 0
        for _ in range(RUNS):
            cnt, srv_ms, http_ms = fetch(engine, radius_m)
            last_cnt = cnt
            srv_times.append(srv_ms)
            http_times.append(http_ms)
        print(
            f"{engine:<7} | {radius_m:<8} | {last_cnt:<5} | "
            f"{statistics.mean(srv_times):<10.3f} | {p95(srv_times):<10.3f} | "
            f"{statistics.mean(http_times):<11.1f}"
        )
