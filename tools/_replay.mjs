// 임시 재현 (12/10 밤): OKX 실제 봉으로 킹의 추천(core)을 1분마다 다시 돌린다. 진행 중 봉은 1분봉으로 다시 만들어 미래를 안 본다.
import fs from 'node:fs';
const html = fs.readFileSync('index.html', 'utf8');
const src = [...html.matchAll(/\/\*@core\*\/\n([\s\S]*?)\/\*@\/core\*\/\n/g)].map(m => m[1]).join('\n');
const calib = JSON.parse(fs.readFileSync('calib.json', 'utf8'));
const PRE = `var TF='__srv',MODE='range',LSET='swing',candles=[],CTF=null,VS=null,last=NaN,COIN='BTC',BRK=null;
var localStorage=undefined, document={querySelectorAll:function(){return [];}};
function $(){return null;} function num(id){return id==='f-acc'?3000:(id==='f-seed'?300:NaN);}`;
const POST = `return {side,applyCalib,pickList,pickTop,pickName,vsOf,decide,detect,trendOf,EVR,evOne,regimeOf,CFG,setPK:function(t,c){PK[t]=c;},setVS:function(v){VS=v;}};`;
const C = new Function(PRE + src + POST)(); C.applyCalib(calib);
const MAP = { '1m': '1m', '3m': '3m', '5m': '5m', '15m': '15m', '30m': '30m', '1h': '1H', '1d': '1Dutc' };
const PAGES = { '1m': 9, '3m': 4, '5m': 3, '15m': 2, '30m': 2, '1h': 2, '1d': 1 };
const TFMS = { '1m': 6e4, '3m': 18e4, '5m': 3e5, '15m': 9e5, '30m': 18e5, '1h': 36e5, '1d': 864e5 };
async function get(u) { for (let i = 0; i < 6; i++) { try { const r = await fetch(u); const j = await r.json(); if (j.code === '0') return j.data; } catch (e) {} await new Promise(r => setTimeout(r, 900)); } throw new Error(u); }
async function kl(t) {
  let out = await get(`https://www.okx.com/api/v5/market/candles?instId=BTC-USDT-SWAP&bar=${MAP[t]}&limit=300`);
  for (let p = 0; p < PAGES[t]; p++) { const after = out[out.length - 1][0]; const more = await get(`https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT-SWAP&bar=${MAP[t]}&limit=100&after=${after}`); out = out.concat(more); await new Promise(r => setTimeout(r, 150)); }
  const m = new Map(); for (const r of out) m.set(+r[0], { t: +r[0], o: +r[1], h: +r[2], l: +r[3], c: +r[4], v: +r[5] });
  return [...m.values()].sort((a, b) => a.t - b.t);
}
const K = {}; for (const t of Object.keys(MAP)) K[t] = await kl(t);
const kst = ms => new Date(ms + 9 * 3600e3).toISOString().slice(5, 16).replace('T', ' ');
const m1 = K['1m'];
const FROM = Date.parse(process.env.FROM || '2026-12-10T12:30:00Z');
console.log('1분봉', kst(m1[0].t), '~', kst(m1[m1.length - 1].t), m1.length, '개');
for (const c of K['1h'].filter(c => c.t >= FROM - 3 * 36e5)) console.log('1h', kst(c.t), 'O', c.o, 'H', c.h, 'L', c.l, 'C', c.c);
// T 시점(1분봉 T 마감)에서 본 봉 목록: 진행 중 봉은 1분봉으로 다시 만든다
function view(t, T) {
  const end = T + 6e4; // 1분봉 T 가 끝난 순간
  if (t === '1m') return m1.filter(c => c.t <= T).slice(-400);
  const a = K[t].filter(c => c.t + TFMS[t] <= end).slice(-399);
  const st = Math.floor(end / TFMS[t]) * TFMS[t];
  if (t === '1d') { /* 1Dutc */ }
  if (st < end && (!a.length || a[a.length - 1].t < st)) {
    const p = m1.filter(c => c.t >= st && c.t <= T);
    if (p.length) a.push({ t: st, o: p[0].o, h: Math.max(...p.map(c => c.h)), l: Math.min(...p.map(c => c.l)), c: p[p.length - 1].c, v: p.reduce((s, c) => s + c.v, 0) });
  }
  return a;
}
let prevKey = '', prevTop = ''; const lastSeen = {}, eps = [];
const firstGo = {};
const stCnt = {};
for (const c1 of m1) {
  const T = c1.t; if (T < FROM) continue;
  const now = c1.c, ks = {};
  for (const t of Object.keys(MAP)) { ks[t] = view(t, T); C.setPK(t, ks[t]); }
  C.setVS(C.vsOf(ks['1h']));
  const list = C.pickList(now), go = list.filter(c => c.go);
  for (const c of list) { const k = `${c.t} ${c.m} ${c.ls} ${c.L ? 'L' : 'S'} ${c.st}`; stCnt[k] = (stCnt[k] || 0) + 1; }
  for (const c of go) { if (c.m === 'vs') continue; const k = C.pickName(c) + (c.L ? ' 롱' : ' 숏'); if (!(k in lastSeen) || T - lastSeen[k] > 5 * 6e4) eps.push({ k, T, now, c, top: false }); lastSeen[k] = T; }
  const key = go.map(c => C.pickName(c) + (c.L ? ' 롱' : ' 숏')).sort().join(' / ');
  const P = go.length ? C.pickTop(go) : null;
  const top = P ? C.pickName(P.first) + (P.first.L ? ' 롱' : ' 숏') + ' (SL ' + P.first.sl.toFixed(0) + ')' : '대기';
  if (key !== prevKey || top.split(' (')[0] !== prevTop.split(' (')[0]) {
    console.log(`${kst(T)} ${now.toFixed(0)} | 맨위: ${top} | 전부: ${key || '-'}`);
    prevKey = key; prevTop = top;
  }
}
// 각 자리가 새로 뜬 순간 시장가로 들어갔다면: 단타 ±0.32%, 스윙(앱 손절, 익절 1차 목표·1% 상한)
console.log('\n새로 뜬 자리 결과 (진입 = 뜬 분 종가)');
const wk = (i0, L, sl, tp) => { for (let j = i0 + 1; j < m1.length; j++) { const q = m1[j]; if (L ? q.l <= sl : q.h >= sl) return ['손절', q.t]; if (L ? q.h >= tp : q.l <= tp) return ['익절', q.t]; } return ['미결 ' + ((L ? 1 : -1) * (m1[m1.length - 1].c - 0) ).toFixed(0), 0]; };
let tally = {};
for (const e of eps) {
  const i0 = m1.findIndex(q => q.t === e.T), L = e.c.L, g = L ? 1 : -1, now = e.now;
  const sc = wk(i0, L, now * (1 - g * 0.0032), now * (1 + g * 0.0032));
  let sw = ['-', 0];
  if (e.c.m !== 'ev' && e.c.m !== 'vs') { const bx = C.detect((e.c.t === '1m' ? m1.filter(q => q.t <= e.T) : view(e.c.t, e.T)).slice(-120)); const D = C.decide(e.c.t, view(e.c.t, e.T), bx.lo, bx.hi, now, e.c.m, e.c.ls); const tp = now + g * Math.min(Math.abs(D.o.t1 - now), 0.01 * now); sw = wk(i0, L, e.c.sl, tp); sw[0] += ` (손절 ${e.c.sl.toFixed(0)} 익절 ${tp.toFixed(0)})`; }
  else if (e.c.m === 'ev') { sw = wk(i0, L, e.c.ev.sl, e.c.ev.tp); }
  const fin = m1[m1.length - 1].c, mtm = (g * (fin - now) / now * 100 - 0.08) * 50;
  console.log(`  ${kst(e.T)} ${e.k} @${now.toFixed(0)} | 단타 ${sc[0]}${sc[1] ? ' ' + kst(sc[1]).slice(6) : ''} | 스윙 ${sw[0]}${sw[1] ? ' ' + kst(sw[1]).slice(6) : ''} | 지금 정리 시 원금 ${mtm.toFixed(0)}%`);
  const tk = (L ? '롱' : '숏') + ' 단타 ' + sc[0].split(' ')[0]; tally[tk] = (tally[tk] || 0) + 1;
}
console.log(' 집계', JSON.stringify(tally));
console.log('\n상태 집계 (봉 방식 단타/스윙 방향 상태: 분 수)'); Object.entries(stCnt).sort().forEach(([k, v]) => console.log(' ', k, v));
// 이탈 경보 진단: 각 봉에서 FROM 이후 마감된 봉 중 하단 아래로 마감한 봉과 막힌 이유
console.log('\n하단 이탈 진단');
for (const t of Object.keys(C.EVR)) {
  const R = C.EVR[t].S; if (!R) continue;
  const cs = K[t];
  for (let i = Math.max(R.win + 1, 201); i < cs.length - 1; i++) {
    if (cs[i].t < FROM) continue;
    const c = cs[i], p = cs[i - 1], bx = C.detect(cs.slice(i - R.win, i)); if (!bx) continue;
    if (!(c.c < bx.lo && p.c >= bx.lo)) continue;
    const W = bx.hi - bx.lo, wp = W / bx.lo * 100; let s = 0; for (let k = i - 20; k < i; k++) s += cs[k].v; const vr = c.v / (s / 20);
    const tr = C.trendOf(cs, i);
    const why = []; if (wp < R.minw) why.push(`폭 ${wp.toFixed(2)}% < ${R.minw}`); if (vr < R.vol) why.push(`거래량 ${vr.toFixed(2)}배 < ${R.vol}`); if (R.tr && tr !== false) why.push(`이평 ${tr}`);
    console.log(`  ${t} ${kst(c.t)} 종가 ${c.c} 박스 ${bx.lo.toFixed(0)}-${bx.hi.toFixed(0)} → ${why.length ? '안 뜸: ' + why.join(', ') : '경보 조건 충족'}`);
  }
}
// 상위 봉 상태 (15분·1시간 120봉 박스, 이평)
console.log('\n15분·1시간 박스 대비 위치');
for (const t of ['15m', '30m', '1h']) {
  for (const c of K[t]) { if (c.t < FROM) continue; const i = K[t].indexOf(c); const bx = C.detect(K[t].slice(Math.max(0, i - 120), i)); console.log(`  ${t} ${kst(c.t)} C ${c.c} 박스 ${bx ? bx.lo.toFixed(0) + '-' + bx.hi.toFixed(0) : '-'} 이평 ${C.trendOf(K[t], i)}`); }
}
// rerun
