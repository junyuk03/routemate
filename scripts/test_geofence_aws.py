from datetime import datetime, timezone
import json
import subprocess
import time

REGION = "ap-northeast-1"
TRACKER = "routemate-tracker"
DEVICE_ID = f"demo-rider-{int(time.time())}"

ROUTE = [
    (37.29847, 126.83559),
    (37.29777, 126.83559),
    (37.29717, 126.83559),
    (37.29667, 126.83559),
]

for step, (lat, lon) in enumerate(ROUTE, start=1):
    now = datetime.now(timezone.utc)
    sample_time = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
    updates = [
        {
            "DeviceId": DEVICE_ID,
            "SampleTime": sample_time,
            "Position": [lon, lat],
            "Accuracy": {"Horizontal": 1},
        }
    ]
    res = subprocess.run(
        [
            "aws", "location", "batch-update-device-position",
            "--tracker-name", TRACKER,
            "--updates", json.dumps(updates),
            "--region", REGION,
        ],
        capture_output=True,
        text=True,
    )
    print(f"step={step} device={DEVICE_ID} lon={lon} lat={lat} rc={res.returncode}")
    if res.returncode != 0:
        print(res.stderr)
    elif res.stdout.strip():
        print(res.stdout.strip())
    time.sleep(2)
