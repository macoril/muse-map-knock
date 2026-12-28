#!/usr/bin/env python3
"""坂道税マップ: プリセットの実データ事前計算。

OSRM (routing.openstreetmap.de, foot) で徒歩ルート形状を取得し、約30m間隔に
リサンプルして国土地理院標高APIで標高を付け、平滑化して区間JSONを生成する。
出力: app/data/routes.json（実行時はAPIを呼ばない静的データ）。

POI座標は OpenStreetMap の Overpass API で取得した実在POI（2026-12-26）。
物件サンプルは実在の物件ではなく、エリア内の代表点（ラベルに「サンプル」と明記）。
"""
import json
import math
import time
import urllib.request
from datetime import datetime, timezone, timedelta

UA = {"User-Agent": "slope-tax-precompute/1.0 (personal project)"}
JST = timezone(timedelta(hours=9))

STARTS = {
    "mejiro": {"name": "目白駅", "lat": 35.7211919, "lon": 139.7064645},
    "gokokuji": {"name": "護国寺駅", "lat": 35.7190787, "lon": 139.7274629},
}
# 終点（買い物）: OSM実在POI
SHOPS = {
    "maruetsu-gokokuji": {"name": "マルエツプチ（護国寺エリア）", "lat": 35.7196253, "lon": 139.7268704, "sample_price_yen": 798},
    "seven-otowa": {"name": "セブン-イレブン（音羽エリア）", "lat": 35.7186399, "lon": 139.7225109, "sample_price_yen": 880},
    "ricos-mejirodai": {"name": "リコス（目白台エリア）", "lat": 35.7183887, "lon": 139.7150396, "sample_price_yen": 760},
}
# 終点（家賃サンプル）: 実在物件ではない代表点
HOUSING = {
    "housing-x": {"name": "サンプル物件X（目白台・坂の上）", "lat": 35.7158, "lon": 139.7183, "sample_rent_yen": 72000, "display_walk_min": 8},
    "housing-y": {"name": "サンプル物件Y（音羽・平坦）", "lat": 35.7203, "lon": 139.7243, "sample_rent_yen": 78000, "display_walk_min": 10},
}

RESAMPLE_M = 30.0
GSI = "https://cyberjapandata2.gsi.go.jp/general/dem/scripts/getelevation.php?lon={lon}&lat={lat}&target=DEM5A"
OSRM = "https://routing.openstreetmap.de/routed-foot/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"


def fetch_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def haversine_m(a, b):
    R = 6371000.0
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    dp = math.radians(b[1] - a[1])
    dl = math.radians(b[0] - a[0])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def resample(coords, step_m):
    pts = [coords[0]]
    acc = 0.0
    for i in range(1, len(coords)):
        a, b = coords[i - 1], coords[i]
        d = haversine_m(a, b)
        if d == 0:
            continue
        pos = step_m - acc
        while pos < d:
            t = pos / d
            pts.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
            pos += step_m
        acc = (acc + d) % step_m
    if pts[-1] != coords[-1]:
        pts.append(coords[-1])
    return pts


def elevation(lat, lon):
    d = fetch_json(GSI.format(lon=lon, lat=lat))
    return float(d["elevation"])


def build_route(rid, start, end):
    url = OSRM.format(lon1=start["lon"], lat1=start["lat"], lon2=end["lon"], lat2=end["lat"])
    d = fetch_json(url)
    coords = d["routes"][0]["geometry"]["coordinates"]
    pts = resample(coords, RESAMPLE_M)
    elevs = []
    for lon, lat in pts:
        elevs.append(elevation(lat, lon))
        time.sleep(0.08)
    # 3点移動平均
    sm = []
    for i in range(len(elevs)):
        lo = max(0, i - 1)
        hi = min(len(elevs), i + 2)
        sm.append(sum(elevs[lo:hi]) / (hi - lo))
    segs = []
    for i in range(1, len(pts)):
        dist = haversine_m(pts[i - 1], pts[i])
        if dist < 1:
            continue
        grade = (sm[i] - sm[i - 1]) / dist
        segs.append({
            "distance_m": round(dist, 1),
            "elev_start_m": round(sm[i - 1], 1),
            "elev_end_m": round(sm[i], 1),
            "grade": round(grade, 4),
            "coords": [[round(pts[i - 1][1], 6), round(pts[i - 1][0], 6)],
                       [round(pts[i][1], 6), round(pts[i][0], 6)]],
            "suspect": abs(grade) > 0.40,
        })
    total = sum(s["distance_m"] for s in segs)
    return {
        "route_id": rid,
        "from": start["name"],
        "to": end["name"],
        "distance_m": round(total),
        "elev_gain_m": round(sum(max(0.0, s["elev_end_m"] - s["elev_start_m"]) for s in segs), 1),
        "elev_loss_m": round(sum(min(0.0, s["elev_end_m"] - s["elev_start_m"]) for s in segs), 1),
        "segments": segs,
    }


def main():
    routes = []
    for sid, s in STARTS.items():
        for eid, e in SHOPS.items():
            r = build_route(f"{sid}__{eid}", s, e)
            r["kind"] = "shop"
            r["sample_price_yen"] = e["sample_price_yen"]
            routes.append(r)
            print("done", r["route_id"], r["distance_m"], "m, segs", len(r["segments"]), flush=True)
    for sid, s in STARTS.items():
        for eid, e in HOUSING.items():
            r = build_route(f"{sid}__{eid}", s, e)
            r["kind"] = "housing"
            r["sample_rent_yen"] = e["sample_rent_yen"]
            r["display_walk_min"] = e["display_walk_min"]
            routes.append(r)
            print("done", r["route_id"], r["distance_m"], "m, segs", len(r["segments"]), flush=True)
    out = {
        "meta": {
            "created_at": datetime.now(JST).isoformat(timespec="seconds"),
            "elev_source": "国土地理院 DEM5A（標高API）",
            "route_source": "OSRM foot / OpenStreetMap",
            "resample_m": RESAMPLE_M,
            "note": "価格・家賃はサンプル値。物件は実在物件ではない代表点。",
        },
        "starts": STARTS,
        "routes": routes,
    }
    import os
    os.makedirs(os.path.join(os.path.dirname(__file__), "..", "app", "data"), exist_ok=True)
    path = os.path.join(os.path.dirname(__file__), "..", "app", "data", "routes.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote", path, "routes:", len(routes))


if __name__ == "__main__":
    main()
