#!/usr/bin/env python3
"""地価山脈3Dマップ 本番データパイプライン（設計書 docs/02-design.md §4・§6 の実装）

処理: 国土数値情報 地価公示（L01）東京都ファイルを取得 → 23区の標準地を抽出 →
EPSG:6677（JGD2011 平面直角座標系9系）へ投影 → ボロノイ面化 → 境界クリップ →
疎セル（sparse）判定 → 高さ（対数／線形）を実データ min/max で正規化 → 静的 GeoJSON 化。

境界クリップ（設計判断 J7 のゲート）:
  既定は地点集合の凹包（alpha shape 相当）＋400m バッファでクリップする。
  N03（行政区域）は --boundary-confirmed フラグと --n03 ファイルの両方が
  そろった時だけ使う。フラグが無い限り N03 は読まない。

疎セル判定（設計 §3 の正式判定）:
  sparse = セル面積 > 2.0km² または 全セル面積中央値の10倍超。
  sparse セルの面積合計が全体の15%を超えたら、設計の切替トリガーにより
  B案（500mメッシュ）へ切り替えるべき状態として終了コード 2 で終わる。

使い方:
  python3 build_data.py [--year 2026] [--out ../src/data] [--cache /tmp/lp-cache]
依存: numpy / scipy / shapely / pyproj
"""
import argparse, json, math, sys, urllib.request, zipfile
from pathlib import Path

WARD_CODES = range(13101, 13124)  # 東京23区の行政区域コード
PRICE_KEY = 'L01_008'              # 2025・2026年版の公示価格（年版で変わるため定数化）
URL_TMPL = 'https://nlftp.mlit.go.jp/ksj/gml/data/L01/L01-{yy}/L01-{yy}_13_GML.zip'
H_MIN, H_SPAN = 50.0, 3200.0       # 高さ正規化（設計 J2）: 最小 50m、幅 3,200m


def fetch_zip(year: int, cache: Path) -> Path:
    yy = str(year)[-2:]
    cache.mkdir(parents=True, exist_ok=True)
    zpath = cache / f'L01-{yy}_13_GML.zip'
    if not zpath.exists():
        url = URL_TMPL.format(yy=yy)
        print(f'download: {url}')
        urllib.request.urlretrieve(url, zpath)
    print(f'zip: {zpath} ({zpath.stat().st_size} bytes)')
    return zpath


def load_points(zpath: Path) -> list[dict]:
    z = zipfile.ZipFile(zpath)
    name = [n for n in z.namelist() if n.endswith('.geojson')][0]
    gj = json.loads(z.read(name))
    pts, excluded = [], 0
    for f in gj['features']:
        p = f['properties']
        code = int(p['L01_001'])
        if code not in WARD_CODES:
            continue
        price = p.get(PRICE_KEY)
        if price is None or price <= 0:  # 定義域ガード（設計 §4）
            excluded += 1
            continue
        lon, lat = f['geometry']['coordinates']
        pts.append({'lon': lon, 'lat': lat, 'price': price, 'props': p})
    print(f'23区の標準地: {len(pts)} 件（価格ガードで除外: {excluded} 件）')
    return pts


def build_cells(pts: list[dict], boundary_confirmed: bool, n03_path: str | None):
    import numpy as np
    from scipy.spatial import Voronoi
    from shapely.geometry import Polygon, MultiPoint, shape
    from shapely import concave_hull
    from pyproj import Transformer

    to6677 = Transformer.from_crs(4326, 6677, always_xy=True)  # JGD2011 平面直角9系
    for p in pts:
        p['x'], p['y'] = to6677.transform(p['lon'], p['lat'])

    coords = np.array([[p['x'], p['y']] for p in pts])
    xs, ys = coords[:, 0], coords[:, 1]
    bx0, bx1, by0, by1 = xs.min(), ys.min(), xs.max(), ys.max()
    M = 3000.0
    far = np.array([[bx0 - 1e5, by0 - 1e5], [bx1 + 1e5, by0 - 1e5],
                    [bx0 - 1e5, by1 + 1e5], [bx1 + 1e5, by1 + 1e5]])
    vor = Voronoi(np.vstack([coords, far]))

    if boundary_confirmed:
        if not n03_path:
            sys.exit('ERROR: --boundary-confirmed には --n03（N03 GeoJSON のパス）が必須です')
        n03 = json.loads(Path(n03_path).read_text())
        polys = [shape(f['geometry']) for f in n03['features']
                 if str(f['properties'].get('N03_007', ''))[:5] in {str(c) for c in WARD_CODES}]
        from shapely.ops import unary_union
        clip_area = unary_union(polys)
        print(f'クリップ: N03 行政区域（{len(polys)} 区）')
    else:
        clip_area = concave_hull(MultiPoint([(p['x'], p['y']) for p in pts]), ratio=0.12).buffer(400)
        print('クリップ: 地点集合の凹包＋400m（N03 ゲート未確認のため既定経路）')

    cells = []
    for i, p in enumerate(pts):
        region = vor.regions[vor.point_region[i]]
        if -1 in region or not region:
            continue
        poly = Polygon([(float(vor.vertices[v][0]), float(vor.vertices[v][1])) for v in region])
        clipped = poly.intersection(clip_area)
        if clipped.is_empty:
            continue
        if clipped.geom_type == 'MultiPolygon':
            clipped = max(clipped.geoms, key=lambda g: g.area)
        if clipped.geom_type != 'Polygon':
            continue
        p['geom6677'] = clipped
        p['area_km2'] = clipped.area / 1e6
        cells.append(p)
    print(f'面化したセル: {len(cells)} 件')
    return cells


def judge_sparse(cells: list[dict]) -> dict:
    areas = sorted(p['area_km2'] for p in cells)
    med = areas[len(areas) // 2]
    for p in cells:
        p['sparse'] = bool(p['area_km2'] > 2.0 or p['area_km2'] > med * 10)
    total = sum(p['area_km2'] for p in cells)
    sparse_area = sum(p['area_km2'] for p in cells if p['sparse'])
    share = sparse_area / total * 100 if total else 0.0
    result = {'median_area_km2': round(med, 4),
              'sparse_cells': sum(1 for p in cells if p['sparse']),
              'sparse_area_share_pct': round(share, 2),
              'trigger_over_15pct': share > 15.0}
    print(f"sparse判定: 中央値 {med:.3f} km² / sparse {result['sparse_cells']} セル / "
          f"面積比 {share:.1f}% → 切替トリガー {'発動（B案へ）' if share > 15 else '不発（A案継続）'}")
    return result


def emit(cells: list[dict], year: int, sparse_info: dict, outdir: Path):
    from pyproj import Transformer
    to4326 = Transformer.from_crs(6677, 4326, always_xy=True)
    prices = [p['price'] for p in cells]
    pmin, pmax = min(prices), max(prices)
    lmin, lmax = math.log10(pmin), math.log10(pmax)

    feats = []
    for p in cells:
        t = (math.log10(p['price']) - lmin) / (lmax - lmin)
        t_lin = (p['price'] - pmin) / (pmax - pmin)
        ring = []
        for x, y in list(p['geom6677'].exterior.coords):
            lon, lat = to4326.transform(x, y)
            ring.append([round(lon, 6), round(lat, 6)])
        pr = p['props']
        feats.append({
            'type': 'Feature',
            'geometry': {'type': 'Polygon', 'coordinates': [ring]},
            'properties': {
                'price': p['price'],
                'height': round(H_MIN + t * H_SPAN, 1),
                'height_lin': round(H_MIN + t_lin * H_SPAN, 1),
                't': round(t, 4),
                'name': pr.get('L01_024'),
                'address': pr.get('L01_026') or pr.get('L01_025'),
                'station': pr.get('L01_048'),
                'station_m': pr.get('L01_050'),
                'use': pr.get('L01_029') or pr.get('L01_028'),
                'sparse': p['sparse'],
                'year': year,
            }})

    outdir.mkdir(parents=True, exist_ok=True)
    geo_path = outdir / f'landprice-{year}.geojson'
    geo_path.write_text(json.dumps({'type': 'FeatureCollection', 'features': feats},
                                   ensure_ascii=False, separators=(',', ':')))
    print(f'geojson: {geo_path} ({geo_path.stat().st_size} bytes, {len(feats)} features)')

    top = max(cells, key=lambda p: p['price'])
    central = {'13101', '13102', '13103', '13104', '13113'}
    valley = min((p for p in cells if str(p['props']['L01_001']) in central), key=lambda p: p['price'])
    def brief(p):
        pr = p['props']
        return {'price': p['price'], 'ward': pr.get('L01_024'),
                'address': pr.get('L01_026') or pr.get('L01_025'),
                'station': pr.get('L01_048'), 'station_m': pr.get('L01_050'),
                'lon': p['lon'], 'lat': p['lat']}
    meta = {'year': year, 'base_date': f'{year}-01-01', 'count': len(feats),
            'price_min': pmin, 'price_max': pmax,
            'price_median': sorted(prices)[len(prices) // 2],
            'height_formula': f'height = {H_MIN:.0f} + t_log * {H_SPAN:.0f} (t_log: log10 min/max 正規化)',
            'sparse': sparse_info, 'top': brief(top), 'valley': brief(valley),
            'source': '国土交通省国土数値情報（地価公示データ）を加工して作成',
            'license': 'CC BY 4.0'}
    meta_path = outdir / 'meta.json'
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    print(f'meta: {meta_path}')
    return geo_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--year', type=int, default=2026)
    ap.add_argument('--out', default=str(Path(__file__).parent / 'data'))
    ap.add_argument('--cache', default='/tmp/lp-cache')
    ap.add_argument('--boundary-confirmed', action='store_true',
                    help='N03 の利用条件を確認済みの場合のみ指定（--n03 必須）')
    ap.add_argument('--n03', default=None)
    a = ap.parse_args()
    zpath = fetch_zip(a.year, Path(a.cache))
    pts = load_points(zpath)
    cells = build_cells(pts, a.boundary_confirmed, a.n03)
    info = judge_sparse(cells)
    if info['trigger_over_15pct']:
        print('設計 §3 の切替トリガーに当たったため、B案（500mメッシュ）への切替が必要です。GeoJSON は出力しません')
        sys.exit(2)
    emit(cells, a.year, info, Path(a.out))


if __name__ == '__main__':
    main()
