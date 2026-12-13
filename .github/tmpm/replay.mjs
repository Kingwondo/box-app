// 임시 재현 (12/14): OKX 실제 봉으로 킹의 추천을 1분마다 다시 돌린다. 지금 앱(main) vs 새 규칙. 끝나면 지움
import fs from 'node:fs';
const calib = JSON.parse(fs.readFileSync('calib.json', 'utf8'));
function core(file) {
  const html = fs.readFileSync(file, 'utf8');
  const src = [...html.matchAll(/\/\*@core\*\/\n([\s\S]*?)\/\*@\/core\*\/\n/g)].map(m => m[1]).join('\n');
  const PRE = `var TF='__srv',MODE='range',LSET='swing',candles=[],CTF=null,VS=null,last=NaN,COIN='BTC',BRK=null;
var localStorage=undefined, document={querySelectorAll:function(){return [];}};
function $(){return null;} function num(id){return id==='f-acc'?3000:(id==='f-seed'?300:NaN);}`;
  const C = new Function(PRE + src + `return {applyCalib,pickList,pickTop,pickName,vsOf,decide,detect,setPK:function(t,c){PK[t]=c;},setVS:function(v){VS=v;}, tg:(typeof trGate!=='undefined'?trGate:null)};`)();
  C.applyCalib(calib); return C;
}
const OLD = core('.github/tmpm/index_main.html'), NEW = core('index.html');
const MAP = { '1m': '1m', '3m': '3m', '5m': '5m', '15m': '15m', '30m': '30m', '1h': '1H', '4h': '4H', '1d': '1Dutc' };
const FROM = Date.parse(process.env.FROM || '2026-12-12T12:00:00Z');
const TFMS = { '1m': 6e4, '3m': 18e4, '5m': 3e5, '15m': 9e5, '30m': 18e5, '1h': 36e5, '4h': 144e5, '1d': 864e5 };
async function get(u) { for (let i = 0; i < 8; i++) { try { const r = await fetch(u); const j = await r.json(); if (j.code === '0') return j.data; } catch (e) {} await new Promise(r => setTimeout(r, 1000)); } throw new Error(u); }
async function kl(t) {
  const need = Math.ceil((Date.now() - FROM) / TFMS[t]) + 420;
  let out = await get(`https://www.okx.com/api/v5/market/candles?instId=BTC-USDT-SWAP&bar=${MAP[t]}&limit=300`);
  while (out.length < need) { const after = out[out.length - 1][0]; const more = await get(`https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT-SWAP&bar=${MAP[t]}&limit=100&after=${after}`); if (!more.length) break; out = out.concat(more); await new Promise(r => setTimeout(r, 120)); }
  const m = new Map(); for (const r of out) m.set(+r[0], { t: +r[0], o: +r[1], h: +r[2], l: +r[3], c: +r[4], v: +r[5] });
  return [...m.values()].sort((a, b) => a.t - b.t);
}
const K = {}; for (const t of Object.keys(MAP)) K[t] = await kl(t);
const kst = ms => new Date(ms + 9 * 3600e3).toISOString().slice(5, 16).replace('T', ' ');
const m1 = K['1m'];
function view(t, T) {
  const end = T + 6e4;
  if (t === '1m') return m1.filter(c => c.t <= T).slice(-300);
  const a = K[t].filter(c => c.t + TFMS[t] <= end).slice(-299);
  const st = Math.floor(end / TFMS[t]) * TFMS[t];
  if (st < end && (!a.length || a[a.length - 1].t < st)) {
    const p = m1.filter(c => c.t >= st && c.t <= T);
    if (p.length) a.push({ t: st, o: p[0].o, h: Math.max(...p.map(c => c.h)), l: Math.min(...p.map(c => c.l)), c: p[p.length - 1].c, v: p.reduce((s, c) => s + c.v, 0) });
  }
  return a;
}
console.log('OKX BTC-USDT-SWAP 1분봉', kst(m1[0].t), '~', kst(m1[m1.length - 1].t), '(한국시간)');
const st = { OLD: { prev: '', eps: [], seen: {} }, NEW: { prev: '', eps: [], seen: {} } };
const lines = { OLD: [], NEW: [] }; let tgPrev = '';
for (const c1 of m1) {
  const T = c1.t; if (T < FROM) continue;
  const now = c1.c, ks = {};
  for (const t of Object.keys(MAP)) ks[t] = view(t, T);
  for (const [nm, C] of [['OLD', OLD], ['NEW', NEW]]) {
    for (const t of Object.keys(MAP)) C.setPK(t, ks[t]);
    C.setVS(C.vsOf(ks['1h']));
    const go = C.pickList(now).filter(c => c.go), S = st[nm];
    for (const c of go) { if (c.m === 'vs') continue; const k = C.pickName(c) + (c.L ? ' 롱' : ' 숏'); if (!(k in S.seen) || T - S.seen[k] > 5 * 6e4) S.eps.push({ k, T, now, c }); S.seen[k] = T; }
    const P = go.length ? C.pickTop(go) : null;
    const top = P ? C.pickName(P.first) + (P.first.L ? ' 롱' : ' 숏') + ' +' + P.first.roi + '% ' + P.first.n + '건' : '대기';
    if (top !== S.prev) { lines[nm].push(`${kst(T)} ${now.toFixed(0)} | ${top}`); S.prev = top; }
    if (nm === 'NEW' && NEW.tg) { const a = NEW.tg(true), b = NEW.tg(false); const s = a.data ? '자료없음' : `1h ${a.t1 ? '↑' : '↓'} 4h ${a.t4 ? '↑' : '↓'} | 롱 반대꼬리 ${a.w.join('/')} 숏 반대꼬리 ${b.w.join('/')}`; const s2 = s.split(' | ')[0]; if (s2 !== tgPrev) { lines.NEW.push(`${kst(T)} ${now.toFixed(0)} · [추세] ${s}`); tgPrev = s2; } }
  }
}
const wk = (i0, L, sl, tp) => { for (let j = i0 + 1; j < m1.length; j++) { const q = m1[j]; if (L ? q.l <= sl : q.h >= sl) return '손절 ' + kst(q.t).slice(6); if (L ? q.h >= tp : q.l <= tp) return '익절 ' + kst(q.t).slice(6); } return '미결'; };
for (const nm of ['OLD', 'NEW']) {
  console.log(`\n===== ${nm === 'OLD' ? '지금 앱(main)' : '새 규칙'}: 맨 위 추천이 바뀐 순간`);
  lines[nm].forEach(l => console.log(' ', l));
  console.log(`  -- 새로 뜬 자리와 결과 (진입 = 뜬 분 종가, 스윙 손절 = 앱 손절, 익절 = 앱 1차 목표(1% 상한), 이탈 경보는 경보 익절·손절)`);
  for (const e of st[nm].eps) {
    const i0 = m1.findIndex(q => q.t === e.T), L = e.c.L, g = L ? 1 : -1, C = nm === 'OLD' ? OLD : NEW;
    let r;
    if (e.c.m === 'ev') r = wk(i0, L, e.c.ev.sl, e.c.ev.tp);
    else if (e.c.ls === 'scalp') r = wk(i0, L, e.c.sl, e.now * (1 + g * 0.0032));
    else { const cs = view(e.c.t, e.T), bx = C.detect(cs.slice(-120)); const D = C.decide(e.c.t, cs, bx.lo, bx.hi, e.now, e.c.m, e.c.ls); const tp = e.now + g * Math.min(Math.abs(D.o.t1 - e.now), 0.01 * e.now); r = wk(i0, L, e.c.sl, tp) + ` (손절 ${e.c.sl.toFixed(0)} 익절 ${tp.toFixed(0)})`; }
    console.log(`   ${kst(e.T)} ${e.k} @${e.now.toFixed(0)} → ${r}`);
  }
}
