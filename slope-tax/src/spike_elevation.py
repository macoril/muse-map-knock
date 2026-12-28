#!/usr/bin/env python3
"""Step 2.5 spike: GSI elevation API retrieval + gradient / Tobler check.

Fetches elevations for a straight line from Takaosanguchi area to the
Mt. Takao summit (known elevation 599 m) via the official GSI
getelevation.php API, then computes per-segment gradients and a
Tobler-function walking-time comparison against flat ground.
Stdlib only. A handful of requests, with sleeps between them.
"""
import json
import math
import time
import urllib.request

API = "https://cyberjapandata2.gsi.go.jp/general/dem/scripts/getelevation.php"

# (lon, lat) Takaosanguchi station area -> Mt. Takao summit (599 m)
START = (139.26990, 35.63225)
END = (139.26828, 35.62473)
N = 9  # sample points including both ends


def fetch_elevation(lon: float, lat: float) -> dict:
    url = f"{API}?lon={lon}&lat={lat}&target=DEM5A"
    req = urllib.request.Request(url, headers={"User-Agent": "slope-tax-spike/0.1"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


def haversine_m(a, b) -> float:
    r = 6371000.0
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = math.radians(b[0] - a[0])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def tobler_kmh(gradient: float) -> float:
    """Tobler's hiking function: v = 6 * exp(-3.5 * |s + 0.05|) km/h."""
    return 6.0 * math.exp(-3.5 * abs(gradient + 0.05))


def main() -> None:
    points = []
    for i in range(N):
        t = i / (N - 1)
        lon = START[0] + (END[0] - START[0]) * t
        lat = START[1] + (END[1] - START[1]) * t
        data = fetch_elevation(lon, lat)
        elev = data.get("elevation")
        points.append(((lon, lat), elev, data.get("hsrc")))
        print(f"point {i}: lon={lon:.5f} lat={lat:.5f} elev={elev} src={data.get('hsrc')}")
        time.sleep(1.0)

    total_dist = 0.0
    route_time_h = 0.0
    flat_speed = tobler_kmh(0.0)
    for i in range(1, N):
        d = haversine_m(points[i - 1][0], points[i][0])
        dh = points[i][1] - points[i - 1][1]
        g = dh / d if d else 0.0
        v = tobler_kmh(g)
        total_dist += d
        route_time_h += (d / 1000.0) / v
        print(f"seg {i}: dist={d:.1f} m dh={dh:+.1f} m grade={g * 100:+.1f} % v={v:.2f} km/h")
    flat_time_h = (total_dist / 1000.0) / flat_speed
    print(f"total dist={total_dist:.0f} m  route time={route_time_h * 60:.1f} min  "
          f"flat time={flat_time_h * 60:.1f} min  extra={(route_time_h - flat_time_h) * 60:+.1f} min")
    print(f"summit elevation fetched={points[-1][1]} (known: 599 m)")


if __name__ == "__main__":
    main()
