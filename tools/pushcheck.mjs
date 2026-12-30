// 추천 알림 서버(supabase/functions/push-tick)와 앱 화면의 킹의 추천이 같은 말을 하는지 점검.
// 같은 가짜 시세를 앱(Playwright)과 서버 판정 코드에 똑같이 넣고, 배너 문구와 알림 제목을 비교한다.
// 사용법: (저장소 루트) npx esbuild supabase/functions/push-tick/index.ts --format=esm --outfile=/tmp/pt.mjs && node tools/pushcheck.mjs /tmp/pt.mjs
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';
const PT = await import(path.resolve(process.argv[2] || '/tmp/pt.mjs'));
const root = process.cwd();
const srv = http.createServer((q, r) => { const f = path.join(root, decodeURIComponent(q.url.split('?')[0])); fs.readFile(f, (e, d) => { if (e) { r.writeHead(404); r.end(); } else { r.writeHead(200, { 'Content-Type': f.endsWith('.html') ? 'text/html' : f.endsWith('.js') ? 'text/javascript' : 'application/json' }); r.end(d); } }); }).listen(8793);
const TFMS = { '1m': 6e4, '3m': 18e4, '5m': 3e5, '15m': 9e5, '30m': 18e5, '1h': 36e5, '4h': 144e5, '1d': 864e5 };
function rnd(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32); }
function mk(seed, tf, LO, HI, PX) {
  const R = rnd(seed * 31 + tf.length * 7 + TFMS[tf] % 97), out = [], t0 = Date.now() - 300 * TFMS[tf];
  for (let i = 0; i < 300; i++) {
    const c = LO + (HI - LO) * (0.5 + 0.45 * (R() * 2 - 1)), o = c * (1 + (R() - 0.5) * 0.003);
    out.push([t0 + i * TFMS[tf], o.toFixed(1), (Math.max(o, c) * 1.0015).toFixed(1), (Math.min(o, c) * 0.9985).toFixed(1), c.toFixed(1), (300 + R() * 300 * (i > 296 ? 3 : 1)).toFixed(1)]);
  }
  if (S.brk) { // 이탈 상황: 흐름 있는 앞부분 + 직전 봉이 거래량과 함께 박스 밖 마감 → 킹의 추천(이탈 경보·15·30분 추세)이 실제로 뜨는 경우
    const g = S.brk; for (let i = 0; i < 180; i++) { const d = -g * (180 - i) * 12; for (const k of [1, 2, 3, 4]) out[i][k] = (+out[i][k] + d).toFixed(1); }
    const E = g > 0 ? HI : LO, on = S.only === 'all' || (S.only === '15m' ? tf === '15m' : tf === '30m');
    if (on) { out[298] = [out[298][0], (E - g * 40).toFixed(1), (Math.max(PX, E) + 20).toFixed(1), (Math.min(PX, E) - 60).toFixed(1), (PX - g * 5).toFixed(1), '2500.0']; out[299][1] = PX.toFixed(1); }
  }
  if (S.pb && tf === '15m') { // 15분 반등 꺾임: 내리는 흐름 → 20봉 평균까지 반등 → 앞 봉 저가 아래로 마감
    const f = (k, o, h, l, c) => { [o, h, l, c].forEach((x, j) => { out[k][j + 1] = (PX * x).toFixed(1); }); };
    for (let i = 0; i < 297; i++) { const d = 1 + (299 - i) * 0.0002; f(i, d + 0.0002, d + 0.0006, i === 290 ? 0.997 : d - 0.0004, d); }
    f(297, 1.0005, 1.0040, 1.0004, 1.0030); f(298, 1.0030, 1.0032, 1.0001, 1.0002); out[299][1] = PX.toFixed(1);
  }
  if (S.tap && (tf === '15m' || tf === '1d')) { // 저항(숏은 지지) 두드림·눌림: 일봉은 20일 평균 위(아래), 15분봉은 같은 선을 세 번 건드리고 못 넘음
    const g = S.tap, f = (k, o, h, l, c) => { [o, h, l, c].forEach((x, j) => { out[k][j + 1] = (PX * x).toFixed(1); }); };
    for (let i = 0; i < 299; i++) {
      if (tf === '1d') { const c = 1 - g * (299 - i) * 0.001; f(i, c, c + 0.002, c - 0.002, c); continue; }
      const t = i === 265 || i === 280 || i === 298, c = i === 298 && S.dip ? 1 + g * 0.0015 : 1; f(i, 1, g > 0 && t ? 1.003 : 1.001, g < 0 && t ? 0.997 : 0.999, c);
    }
    out[299][1] = PX.toFixed(1);
  }
  out[299][4] = PX.toFixed(1); out[299][2] = (Math.max(+out[299][1], PX) * 1.0005).toFixed(1); out[299][3] = (Math.min(+out[299][1], PX) * 0.9995).toFixed(1);
  return out;
}
const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8'), src = PT.coreSource(html);
const calib = JSON.parse(fs.readFileSync(path.join(root, 'calib.json'), 'utf8'));
const b = await chromium.launch(), pg = await b.newPage({ viewport: { width: 1500, height: 1000 } });
let S = { seed: 1, LO: 0, HI: 0, PX: 0 }, errs = [];
pg.on('pageerror', (e) => errs.push(String(e)));
await pg.route('**binance.com/**', (rt) => {
  const u = rt.request().url(); let body;
  if (u.includes('ticker/price')) body = { price: S.PX.toFixed(1) };
  else if (u.includes('klines')) { const tf = u.match(/interval=(\w+)/)[1]; body = mk(S.seed, tf, S.LO, S.HI, S.PX); }
  else if (u.includes('premiumIndex')) body = { lastFundingRate: '0.0001', nextFundingTime: Date.now() + 3600e3 };
  else body = [];
  rt.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
});
await pg.route('**supabase.co/**', (rt) => rt.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' }));
await pg.route('**tradingview.com/**', (rt) => rt.fulfill({ status: 200, contentType: 'application/javascript', body: '' }));
await pg.addInitScript('window.WebSocket=function(){};window.WebSocket.prototype.close=function(){};');
let same = 0, diff = [], goN = 0, kinds = {};
const N = +(process.env.N || 40);
for (let i = 0; i < N; i++) {
  const LO = 46000 + (i % 5) * 300, HI = LO * (1.02 + (i % 4) * 0.01), pos = [0.01, 0.06, 0.94, 0.99, 0.5, 1.01, -0.01][i % 7];
  S = { seed: i + 1, LO, HI, PX: LO + (HI - LO) * pos };
  if (i % 2) { const g = i % 4 === 1 ? 1 : -1; S = { ...S, brk: g, only: ['all', '15m', '30m'][(i >> 2) % 3], PX: g > 0 ? HI - 130 : LO + 130 }; }
  if (i % 10 === 4) S = { ...S, brk: 0, pb: 1, PX: LO + (HI - LO) * 0.5 };
  if (i % 10 === 6 || i % 10 === 8) S = { ...S, brk: 0, tap: i % 20 < 10 ? 1 : -1, dip: i % 10 === 8, PX: LO + (HI - LO) * 0.5 };
  await pg.goto('http://127.0.0.1:8793/index.html');
  await pg.evaluate(() => localStorage.setItem('bx_code', 'TESTTEST'));
  await pg.goto('http://127.0.0.1:8793/index.html'); await pg.waitForTimeout(2500);
  const banner = (await pg.textContent('#hl-b') || '').replace('[클릭 시 이동]', '').trim();
  const K = {}; for (const t of ['1m', '3m', '5m', '15m', '30m', '1h', '1d']) K[t] = mk(S.seed, t, LO, HI, S.PX).map((r) => ({ t: +r[0], o: +r[1], h: +r[2], l: +r[3], c: +r[4], v: +r[5] }));
  const J = PT.judge(src, calib, K, S.PX);
  const srvTxt = J.first ? (J.first.m === 'ev' ? '⚠ ' : '킹의 추천 · ') + J.name(J.first) + (J.first.m === 'ev' ? '! · 킹의 추천 · ' : ' · 지금 ') + (J.first.L ? '롱' : '숏') + (J.first.m === 'ev' ? ' 쪽 참고 자리' : ' 진입!') : '킹의 추천 · 지금은 진입 자리 없음 · 대기';
  if (J.first) { goN++; kinds[J.first.t + ' ' + J.first.m] = (kinds[J.first.t + ' ' + J.first.m] || 0) + 1; }
  if (srvTxt === banner) same++; else diff.push(`#${i} 앱: ${banner} | 서버: ${srvTxt}`);
}
console.log(`일치 ${same}/${N} (서버가 자리 있다고 본 경우 ${goN})`, kinds); diff.forEach((d) => console.log('  엇갈림', d));
if (errs.length) console.log('페이지 오류', errs.slice(0, 5));
await b.close(); srv.close();
process.exit(diff.length || errs.length ? 1 : 0);
