import math
import time

PICKUP_LAT = 37.29667
PICKUP_LON = 126.83559
GEOFENCE_RADIUS_M = 100.0

ROUTE = [
    (37.29847, 126.83559),
    (37.29777, 126.83559),
    (37.29717, 126.83559),
    (37.29667, 126.83559),
]


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


for step, (lat, lon) in enumerate(ROUTE, start=1):
    dist = haversine_m(PICKUP_LAT, PICKUP_LON, lat, lon)
    event = "ENTER" if dist <= GEOFENCE_RADIUS_M else "OUTSIDE"
    print(f"step={step} lat={lat:.5f} lon={lon:.5f} dist={dist:.1f}m status={event}")
    time.sleep(0.5)
