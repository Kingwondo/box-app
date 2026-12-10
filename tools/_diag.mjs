// 임시 진단: OKX 실시간 봉으로 앱 판정(core)을 돌려 지난 몇 시간 봉별 상태를 찍는다
import fs from 'node:fs';
const html = fs.readFileSync('index.html', 'utf8');
const src = [...html.matchAll(/\/\*@core\*\/\n([\s\S]*?)\/\*@\/core\*\/\n/g)].map(m => m[1]).join('\n');
const calib = JSON.parse(fs.readFileSync('calib.json', 'utf8'));
const PRE = `var TF='__srv',MODE='range',LSET='swing',candles=[],CTF=null,VS=null,last=NaN,COIN='BTC',BRK=null;
var localStorage=undefined, document={querySelectorAll:function(){return [];}};
function $(){return null;} function num(id){return id==='f-acc'?3000:(id==='f-seed'?300:NaN);}`;
const POST = `return {applyCalib,pickList,pickTop,pickName,vsOf,decide,detect,regimeOf,CFG,measOf,okMeas,setPK:function(t,c){PK[t]=c;},setVS:function(v){VS=v;}};`;
const C = new Function(PRE + src + POST)(); C.applyCalib(calib);
const MAP = { '1m': '1m', '3m': '3m', '5m': '5m', '15m': '15m', '30m': '30m', '1h': '1H', '1d': '1Dutc' };
async function get(u) { for (let i = 0; i < 4; i++) { try { const r = await fetch(u); const j = await r.json(); if (j.code === '0') return j.data; } catch (e) {} await new Promise(r => setTimeout(r, 800)); } throw new Error(u); }
async function kl(t) {
  let out = await get(`https://www.okx.com/api/v5/market/candles?instId=BTC-USDT-SWAP&bar=${MAP[t]}&limit=300`);
  for (let p = 0; p < 2; p++) { const after = out[out.length - 1][0]; const more = await get(`https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT-SWAP&bar=${MAP[t]}&limit=100&after=${after}`); out = out.concat(more); }
  return out.map(r => ({ t: +r[0], o: +r[1], h: +r[2], l: +r[3], c: +r[4], v: +r[5] })).sort((a, b) => a.t - b.t);
}
const K = {}; for (const t of Object.keys(MAP)) K[t] = await kl(t);
const kst = ms => new Date(ms + 9 * 3600e3).toISOString().slice(5, 16).replace('T', ' ');
const m1 = K['1m'];
console.log('1분봉 마지막', kst(m1[m1.length - 1].t), '가격', m1[m1.length - 1].c);
// 최근 6시간 1시간 단위 가격
for (const c of K['1h'].slice(-12)) console.log('1h', kst(c.t), 'O', c.o, 'H', c.h, 'L', c.l, 'C', c.c, 'V', Math.round(c.v));
const TFMS = { '1m': 6e4, '3m': 18e4, '5m': 3e5, '15m': 9e5, '30m': 18e5, '1h': 36e5, '1d': 864e5 };
const N = +(process.env.MIN || 240), STEP = 5;
const cnt = {};
for (let k = m1.length - 1 - N; k <= m1.length - 1; k += STEP) {
  const T = m1[k].t, now = m1[k].c;
  const ks = {}; for (const t of Object.keys(K)) { const a = K[t].filter(c => c.t <= T); ks[t] = a.slice(-300); C.setPK(t, ks[t]); }
  C.setVS(C.vsOf(ks['1h']));
  const list = C.pickList(now), go = list.filter(c => c.go);
  let line = kst(T) + ' ' + now.toFixed(0) + ' | ';
  for (const t of ['1m', '3m', '5m', '15m', '30m', '1h']) {
    const bx = C.detect(ks[t].slice(-120)); if (!bx) { line += t + ':nobox '; continue; }
    const parts = [];
    for (const m of ['range', 'break']) for (const ls of ['swing', 'scalp']) {
      const D = C.decide(t, ks[t], bx.lo, bx.hi, now, m, ls);
      const key = t + ' ' + m + ' ' + ls + ' ' + (D.L ? 'L' : 'S') + ' ' + D.st; cnt[key] = (cnt[key] || 0) + 1;
      if (D.st !== 'nomeas') parts.push((m === 'break' ? 'B' : 'R') + (ls === 'scalp' ? 'sc' : 'sw') + (D.L ? 'L' : 'S') + ':' + D.st);
    }
    line += `${t}[${bx.lo.toFixed(0)}-${bx.hi.toFixed(0)}] ${parts.join(',')}  `;
  }
  line += ' => ' + (go.length ? go.map(c => C.pickName(c) + (c.L ? ' 롱' : ' 숏')).join(' / ') : '대기');
  console.log(line);
}
console.log('\n상태 집계'); Object.entries(cnt).sort().forEach(([k, v]) => console.log(k, v));
