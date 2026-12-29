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
    "mejiro": {"name": "目白駅", "area": "文京区 目白台〜音羽", "lat": 35.7211919, "lon": 139.7064645},
    "gokokuji": {"name": "護国寺駅", "area": "文京区 目白台〜音羽", "lat": 35.7190787, "lon": 139.7274629},
    "ushigome-kagurazaka": {"name": "牛込神楽坂駅", "area": "神楽坂", "lat": 35.70372, "lon": 139.73595},
    "kagurazaka": {"name": "神楽坂駅", "area": "神楽坂", "lat": 35.70418, "lon": 139.73537},
    "azabu-juban": {"name": "麻布十番駅", "area": "麻布十番〜六本木・元麻布", "lat": 35.65636, "lon": 139.73661},
}
# 終点（買い物）: OSM実在POI。2026-12-29 の拡充分は Overpass で取得し、標高で
# 高所・低所・中間に分散する機械選定（07-brushup-plan.md の再検討で確定した選定基準）
SHOPS = {
    "maruetsu-gokokuji": {"name": "マルエツプチ（護国寺エリア）", "area": "文京区 目白台〜音羽", "lat": 35.7196253, "lon": 139.7268704, "sample_price_yen": 798},
    "seven-otowa": {"name": "セブン-イレブン（音羽エリア）", "area": "文京区 目白台〜音羽", "lat": 35.7186399, "lon": 139.7225109, "sample_price_yen": 880},
    "ricos-mejirodai": {"name": "リコス（目白台エリア）", "area": "文京区 目白台〜音羽", "lat": 35.7183887, "lon": 139.7150396, "sample_price_yen": 760},
    "peacock-mejiro": {"name": "ピーコック（目白エリア）", "area": "文京区 目白台〜音羽", "lat": 35.72205, "lon": 139.70010, "sample_price_yen": 920},
    "seven-takada": {"name": "セブン-イレブン（目白・高田エリア）", "area": "文京区 目白台〜音羽", "lat": 35.72692, "lon": 139.70301, "sample_price_yen": 860},
    "newdays-mejiro": {"name": "NewDays（目白駅）", "area": "文京区 目白台〜音羽", "lat": 35.72125, "lon": 139.70651, "sample_price_yen": 780},
    "natlawson-edogawabashi": {"name": "ナチュラルローソン（江戸川橋エリア）", "area": "文京区 目白台〜音羽", "lat": 35.71122, "lon": 139.73107, "sample_price_yen": 890},
    "famima-edogawabashi": {"name": "ファミリーマート（江戸川橋エリア）", "area": "文京区 目白台〜音羽", "lat": 35.71118, "lon": 139.73160, "sample_price_yen": 810},
    "famima-yarai": {"name": "ファミリーマート（神楽坂・矢来エリア）", "area": "神楽坂", "lat": 35.70141, "lon": 139.73292, "sample_price_yen": 830},
    "cups-kagurazaka": {"name": "カップス神楽坂（神楽坂駅前）", "area": "神楽坂", "lat": 35.70400, "lon": 139.73526, "sample_price_yen": 760},
    "lawson-wakamiya": {"name": "ローソン（神楽坂・若宮エリア）", "area": "神楽坂", "lat": 35.69963, "lon": 139.73212, "sample_price_yen": 840},
    "famima-ushigome": {"name": "ファミリーマート（牛込神楽坂駅前）", "area": "神楽坂", "lat": 35.70372, "lon": 139.73582, "sample_price_yen": 850},
    "seven-edogawabashi-k": {"name": "セブン-イレブン（神楽坂・江戸川橋エリア）", "area": "神楽坂", "lat": 35.71055, "lon": 139.74031, "sample_price_yen": 870},
    "famima-sakashita": {"name": "ファミリーマート（神楽坂・坂下エリア）", "area": "神楽坂", "lat": 35.70698, "lon": 139.73984, "sample_price_yen": 820},
    "maibasu-suidobashi": {"name": "まいばすけっと（神楽坂・水道橋方面エリア）", "area": "神楽坂", "lat": 35.70815, "lon": 139.73313, "sample_price_yen": 710},
    "maibasu-edogawabashi": {"name": "まいばすけっと（神楽坂・江戸川橋エリア）", "area": "神楽坂", "lat": 35.70808, "lon": 139.74037, "sample_price_yen": 730},
    "meijiya-roppongi": {"name": "明治屋（六本木エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.66242, "lon": 139.72987, "sample_price_yen": 980},
    "maibasu-motoazabu": {"name": "まいばすけっと（元麻布・仙台坂上エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.65828, "lon": 139.72710, "sample_price_yen": 698},
    "seven-motoazabu": {"name": "セブン-イレブン（元麻布エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.65626, "lon": 139.72635, "sample_price_yen": 880},
    "famima-minamiazabu": {"name": "ファミリーマート（南麻布エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.65206, "lon": 139.72932, "sample_price_yen": 830},
    "lawson-azabujuban": {"name": "ローソン（麻布十番駅前エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.65629, "lon": 139.73621, "sample_price_yen": 840},
    "seven-azabujuban": {"name": "セブン-イレブン（麻布十番エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.65485, "lon": 139.73671, "sample_price_yen": 860},
    "seven-takanawa": {"name": "セブン-イレブン（高輪エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.64794, "lon": 139.74480, "sample_price_yen": 870},
    "maibasu-takanawa": {"name": "まいばすけっと（高輪エリア）", "area": "麻布十番〜六本木・元麻布", "lat": 35.64875, "lon": 139.74593, "sample_price_yen": 720},
}
# 終点（家賃サンプル）: 実在物件ではない代表点。2026-12-29 の拡充分は公共地点
# （公園・神社等）の座標を代表点に使い、高所と低所に1件ずつ置いた
HOUSING = {
    "housing-x": {"name": "サンプル物件X（目白台・坂の上）", "area": "文京区 目白台〜音羽", "lat": 35.7158, "lon": 139.7183, "sample_rent_yen": 72000, "display_walk_min": 8},
    "housing-y": {"name": "サンプル物件Y（音羽・平坦）", "area": "文京区 目白台〜音羽", "lat": 35.7203, "lon": 139.7243, "sample_rent_yen": 78000, "display_walk_min": 10},
    "housing-p": {"name": "サンプル物件P（神楽坂・坂の上）", "area": "神楽坂", "lat": 35.69940, "lon": 139.73081, "sample_rent_yen": 88000, "display_walk_min": 9},
    "housing-q": {"name": "サンプル物件Q（神楽坂・坂の下）", "area": "神楽坂", "lat": 35.70875, "lon": 139.73264, "sample_rent_yen": 82000, "display_walk_min": 8},
    "housing-z": {"name": "サンプル物件Z（六本木・高台）", "area": "麻布十番〜六本木・元麻布", "lat": 35.66228, "lon": 139.72885, "sample_rent_yen": 118000, "display_walk_min": 14},
    "housing-w": {"name": "サンプル物件W（麻布十番・平坦）", "area": "麻布十番〜六本木・元麻布", "lat": 35.65423, "lon": 139.74539, "sample_rent_yen": 96000, "display_walk_min": 11},
    # 2026-12-29 追加分（各エリア2件）: 公共地点から中間標高・未使用方位を機械選定。
    # display_walk_min はルート実距離からの目安（追加時に実測距離で設定）
    "housing-a": {"name": "サンプル物件A（目白・高台）", "area": "文京区 目白台〜音羽", "lat": 35.72647, "lon": 139.70526, "sample_rent_yen": 84000, "display_walk_min": 6},
    "housing-b": {"name": "サンプル物件B（高田・低地寄り）", "area": "文京区 目白台〜音羽", "lat": 35.71520, "lon": 139.70295, "sample_rent_yen": 69000, "display_walk_min": 12},
    "housing-c": {"name": "サンプル物件C（神楽坂・中腹）", "area": "神楽坂", "lat": 35.69969, "lon": 139.74542, "sample_rent_yen": 79000, "display_walk_min": 13},
    "housing-d": {"name": "サンプル物件D（神楽坂・坂の下）", "area": "神楽坂", "lat": 35.70490, "lon": 139.74216, "sample_rent_yen": 75000, "display_walk_min": 10},
    "housing-e": {"name": "サンプル物件E（南麻布・中腹）", "area": "麻布十番〜六本木・元麻布", "lat": 35.64975, "lon": 139.73077, "sample_rent_yen": 108000, "display_walk_min": 11},
    "housing-f": {"name": "サンプル物件F（白金・平坦）", "area": "麻布十番〜六本木・元麻布", "lat": 35.64552, "lon": 139.73473, "sample_rent_yen": 92000, "display_walk_min": 15},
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
            if e["area"] != s["area"]:
                continue
            r = build_route(f"{sid}__{eid}", s, e)
            r["kind"] = "shop"
            r["sample_price_yen"] = e["sample_price_yen"]
            routes.append(r)
            print("done", r["route_id"], r["distance_m"], "m, segs", len(r["segments"]), flush=True)
    for sid, s in STARTS.items():
        for eid, e in HOUSING.items():
            if e["area"] != s["area"]:
                continue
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
