import concurrent.futures
import os
import time
import urllib.request

BASE = os.environ["CF_URL"].rstrip("/")
DURATION_SEC = int(os.environ.get("DURATION_SEC", "240"))
WORKERS = int(os.environ.get("WORKERS", "20"))
URL = f"{BASE}/api/parties/search?lat=37.29667&lon=126.83559&radius_m=2000&engine=postgis"

def worker(deadline):
    ok = 0
    err = 0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(URL, timeout=10) as r:
                r.read()
                if r.status == 200:
                    ok += 1
                else:
                    err += 1
        except Exception:
            err += 1
    return ok, err

start = time.time()
deadline = start + DURATION_SEC
print(f"Starting load test: url={URL} workers={WORKERS} duration={DURATION_SEC}s")
with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
    futs = [ex.submit(worker, deadline) for _ in range(WORKERS)]
    while any(not f.done() for f in futs):
        time.sleep(30)
        print(f"elapsed={int(time.time() - start)}s running...")
    results = [f.result() for f in futs]

total_ok = sum(x[0] for x in results)
total_err = sum(x[1] for x in results)
print(f"DONE elapsed={int(time.time() - start)}s ok={total_ok} err={total_err}")
