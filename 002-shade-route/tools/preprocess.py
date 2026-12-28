"""PLATEAU 建物データの前処理: MVT タイル → buildings.geojson

入力: indigo-lab/plateau-tokyo23ku-building-mvt-2020（PLATEAU CityGML 2020 の
建築物 LOD0 形状＋属性を MVT 化したデータセット、CC BY 4.0）。
CityGML 本体（2次メッシュ 533946 が 7z で約 1.1GB）から対象エリア分だけを
切り出す代わりに、同一 CityGML 由来のこの変換データを使う（設計書からの
変更点として制作ログに記録済み）。
出力: ../src/data/buildings.geojson（対象 bbox 内の建物、height 属性つき）
"""
import json
import math
import pathlib
import urllib.request

from mvt import decode_tile

Z = 16
BBOX = (139.7605, 35.6758, 139.7737, 35.6866)  # lon_min, lat_min, lon_max, lat_max（東京駅中心・約1.2km四方）
BASE = "https://indigo-lab.github.io/plateau-tokyo23ku-building-mvt-2020"
OUT = pathlib.Path(__file__).resolve().parent.parent / "src" / "data" / "buildings.geojson"


def tile_range(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def to_lonlat(tx, ty, px, py, extent):
    n = 2 ** Z
    lon = (tx + px / extent) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + py / extent) / n))))
    return [round(lon, 7), round(lat, 7)]


def main():
    x0, y1 = tile_range(BBOX[0], BBOX[1], Z)
    x1, y0 = tile_range(BBOX[2], BBOX[3], Z)
    seen = {}
    excluded_no_height = 0
    total_in_bbox = 0
    for tx in range(min(x0, x1), max(x0, x1) + 1):
        for ty in range(min(y0, y1), max(y0, y1) + 1):
            url = f"{BASE}/{Z}/{tx}/{ty}.pbf"
            req = urllib.request.Request(url, headers={"User-Agent": "shade-route-preprocess"})
            try:
                data = urllib.request.urlopen(req, timeout=60).read()
            except Exception as e:
                print(f"tile {tx}/{ty}: fetch failed {e}")
                continue
            for f in decode_tile(data).get("bldg", []):
                if f["type"] != 3 or not f["rings"]:
                    continue
                ring_ll = [to_lonlat(tx, ty, px, py, f["extent"]) for px, py in f["rings"][0]]
                cx = sum(p[0] for p in ring_ll) / len(ring_ll)
                cy = sum(p[1] for p in ring_ll) / len(ring_ll)
                if not (BBOX[0] <= cx <= BBOX[2] and BBOX[1] <= cy <= BBOX[3]):
                    continue
                total_in_bbox += 1
                bid = f["properties"].get("建物ID") or f"{cx},{cy}"
                if bid in seen:
                    continue
                h = f["properties"].get("measuredHeight")
                if h is None or not isinstance(h, (int, float)) or h <= 0:
                    excluded_no_height += 1
                    seen[bid] = None
                    continue
                seen[bid] = {
                    "type": "Feature",
                    "properties": {"height": round(float(h), 1)},
                    "geometry": {"type": "Polygon", "coordinates": [ring_ll]},
                }
    features = [v for v in seen.values() if v]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False))
    meta = {
        "buildings": len(features),
        "excludedNoHeight": excluded_no_height,
        "source": "PLATEAU CityGML 2020 (tokyo23ku) via indigo-lab/plateau-tokyo23ku-building-mvt-2020 (CC BY 4.0)",
        "bbox": BBOX,
    }
    (OUT.parent / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"bbox内建物: {total_in_bbox} 件（重複除き {len(seen)} 件）")
    print(f"高さあり出力: {len(features)} 件 / 高さなし除外: {excluded_no_height} 件")
    print(f"出力: {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
