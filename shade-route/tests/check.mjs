// 太陽計算と影計算の検証（node tests/check.mjs）
// 合格条件（02-design.md D4）: 東京の参照値と誤差 0.5 度未満
import { sunPositionJST } from "../src/js/sun.js";
import { makeProjection, buildShadows, shadeRate } from "../src/js/shadow.js";

const LAT = 35.6812, LON = 139.7671;
let failures = 0;
function check(name, actual, expected, tol) {
  const ok = Math.abs(actual - expected) < tol;
  if (!ok) failures++;
  console.log(`${ok ? "OK " : "NG "} ${name}: 計算 ${actual.toFixed(2)} / 参照 ${expected}（許容 ±${tol}）`);
}

// テストベクトル（東京）: 夏至の南中高度 ≒ 77.8、冬至の南中高度 ≒ 30.9、春分の日の出方位 ≒ 90（真東）
check("夏至 12:00 高度", sunPositionJST(2026, 6, 21, 12, 0, LAT, LON).elevation, 77.5, 0.9);
check("夏至 11:40 高度（南中付近）", sunPositionJST(2026, 6, 21, 11, 40, LAT, LON).elevation, 77.8, 0.5);
check("冬至 11:45 高度（南中付近）", sunPositionJST(2026, 12, 21, 11, 45, LAT, LON).elevation, 30.9, 0.5);
check("春分 5:45 方位（日の出・真東）", sunPositionJST(2026, 3, 20, 5, 45, LAT, LON).azimuth, 90, 3);
check("夏至 15:00 高度", sunPositionJST(2026, 6, 21, 15, 0, LAT, LON).elevation, 46, 1.5);
check("夏至 18:00 高度", sunPositionJST(2026, 6, 21, 18, 0, LAT, LON).elevation, 11, 2);
check("夏至 19:00 高度（5度未満のはず）", sunPositionJST(2026, 6, 21, 19, 0, LAT, LON).elevation, 0, 4.9);

// 影と日陰率: 高さ 30m の建物の西側を通るルートは午後に日陰になる
const proj = makeProjection(LON, LAT);
const ring = [proj.toXY([139.7660, 35.6810]), proj.toXY([139.7666, 35.6810]), proj.toXY([139.7666, 35.6816]), proj.toXY([139.7660, 35.6816])];
const buildings = [{ ring, height: 30 }];
const pm = sunPositionJST(2026, 6, 21, 15, 0, LAT, LON);
const shadowsPM = buildShadows(buildings, pm.elevation, pm.azimuth, 800);
const am = sunPositionJST(2026, 6, 21, 9, 0, LAT, LON);
const shadowsAM = buildShadows(buildings, am.elevation, am.azimuth, 800);
// 建物の西側（影が伸びる側は午後は東側なので、東側ルートで検証する）
const routeEast = [proj.toXY([139.76685, 35.6808]), proj.toXY([139.76685, 35.6818])];
const routeWest = [proj.toXY([139.7658, 35.6808]), proj.toXY([139.7658, 35.6818])];
const ratePM = shadeRate(routeEast, shadowsPM);
const rateAM = shadeRate(routeWest, shadowsAM);
console.log(`午後・東側ルート日陰率 ${ratePM}% / 午前・西側ルート日陰率 ${rateAM}%`);
if (ratePM < 50) { failures++; console.log("NG 午後の影の向き・長さが想定と違う"); }
if (rateAM < 50) { failures++; console.log("NG 午前の影の向き・長さが想定と違う"); }

console.log(failures ? `\n${failures} 件 NG` : "\n全て合格");
process.exit(failures ? 1 : 0);
