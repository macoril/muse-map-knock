// 太陽位置の自前計算（外部ライブラリなし）
// NOAA の近似式ベース。入力は JST の年月日・時分、出力は高度角・方位角（度）。
// 方位角は北を 0、東を 90、南を 180、西を 270 とする。
// 実行環境のタイムゾーンには依存しない（JST 固定で計算する）。

const RAD = Math.PI / 180;

export function sunPositionJST(year, month, day, hour, minute, lat, lon) {
  const utcMs = Date.UTC(year, month - 1, day, hour - 9, minute);
  const jd = utcMs / 86400000 + 2440587.5;
  const t = (jd - 2451545.0) / 36525; // ユリウス世紀

  const L0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360; // 平均黄経
  const M = 357.52911 + t * (35999.05029 - 0.0001537 * t); // 平均近点角
  const e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t); // 離心率
  const C =
    Math.sin(M * RAD) * (1.914602 - t * (0.004817 + 0.000014 * t)) +
    Math.sin(2 * M * RAD) * (0.019993 - 0.000101 * t) +
    Math.sin(3 * M * RAD) * 0.000289; // 中心差
  const trueLon = L0 + C;
  const omega = 125.04 - 1934.136 * t;
  const lambda = trueLon - 0.00569 - 0.00478 * Math.sin(omega * RAD); // 見かけの黄経
  const eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60;
  const eps = eps0 + 0.00256 * Math.cos(omega * RAD); // 黄道傾斜角
  const decl = Math.asin(Math.sin(eps * RAD) * Math.sin(lambda * RAD)) / RAD; // 赤緯

  const varY = Math.tan((eps / 2) * RAD) ** 2;
  const eqTime =
    4 *
    (varY * Math.sin(2 * L0 * RAD) -
      2 * e * Math.sin(M * RAD) +
      4 * e * varY * Math.sin(M * RAD) * Math.cos(2 * L0 * RAD) -
      0.5 * varY * varY * Math.sin(4 * L0 * RAD) -
      1.25 * e * e * Math.sin(2 * M * RAD)); // 均時差（分）

  const minutesJST = hour * 60 + minute;
  // 真太陽時（分）: JST の標準子午線は 135 度
  let tst = (minutesJST + eqTime + 4 * (lon - 135)) % 1440;
  if (tst < 0) tst += 1440;
  const hourAngle = tst / 4 - 180; // 時角（度、正規化は cos/sin の周期性で吸収）

  const cosZenith =
    Math.sin(lat * RAD) * Math.sin(decl * RAD) +
    Math.cos(lat * RAD) * Math.cos(decl * RAD) * Math.cos(hourAngle * RAD);
  const elevation = 90 - Math.acos(Math.min(1, Math.max(-1, cosZenith))) / RAD;

  const azimuth =
    (Math.atan2(
      Math.sin(hourAngle * RAD),
      Math.cos(hourAngle * RAD) * Math.sin(lat * RAD) - Math.tan(decl * RAD) * Math.cos(lat * RAD)
    ) /
      RAD +
      180) %
    360;

  return { elevation, azimuth };
}
