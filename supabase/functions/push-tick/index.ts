// 킹스박스 추천 알림 서버 (Supabase Edge Function "push-tick")
// 1분마다 pg_cron 이 부릅니다. 하는 일:
//  1) dykingsbox.com/index.html 에서 /*@core*/ 표시 구간(킹의 추천 계산 코드)을 그대로 읽어 실행
//     → 앱 화면의 킹의 추천과 글자 하나 다르지 않은 같은 코드로 판정 (서로 엇갈리지 않게)
//  2) 바이낸스 선물 시세(앱과 같은 주소)로 BTC·ETH 킹의 추천을 계산
//  3) 추천 하나를 익절·손절에 닿을 때까지 고정해 DB(kb_push_state 의 'reco')에 둠 (소유자 12/23). 앱은 kb_reco() 로 이것을 읽어 모두 같은 추천을 봄
//  4) 추천이 새로 시작할 때, 손절가를 옮길 때, 익절·손절로 끝날 때만, 알림 켠 회원 폰으로 웹 푸시 발송
//  5) 앱 소식(시장 읽기·발표 속보·빅웨이브·삼각수렴 등): 앱 core 의 alertsOf 가 돌려준 것을 그대로 발송. 새 종류는 index.html 만 고치면 됨 (이 함수는 다시 붙여 넣지 않음)
//     (사이트가 고정 기능 없는 옛 버전이면 예전처럼 새로 뜬 자리마다 발송, 같은 자리는 20분 안에 다시 안 보냄)
// 비밀값: Supabase 가 함수에 자동으로 넣어주는 SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY 만 씁니다.
// 웹 푸시 서명 키(VAPID)는 첫 실행 때 함수가 스스로 만들어 DB(kb_push_state, 회원 접근 불가)에 둡니다.

const SITE = 'https://dykingsbox.com/';
const FAPI = 'https://fapi.binance.com/fapi/v1/';
const COINS: Record<string, { ko: string; sym: string }> = {
  BTC: { ko: '비트코인', sym: 'BTCUSDT' },
  ETH: { ko: '이더리움', sym: 'ETHUSDT' },
};
const REPEAT_MS = 20 * 60 * 1000;   // 같은 자리는 사라졌다 20분 넘게 지나 다시 와야 또 알림
const TTL = 300;                    // 5분 안에 못 받은 알림은 버림 (늦은 알림은 오해를 부름)

// ── 공용 계산 코드 읽기 ─────────────────────────────
export function coreSource(html: string): string {
  const parts = [...html.matchAll(/\/\*@core\*\/\n([\s\S]*?)\/\*@\/core\*\/\n/g)].map((m) => m[1]);
  if (parts.length < 5) throw new Error('core 구간 ' + parts.length + '개 (5개여야 함)');
  return parts.join('\n');
}
// 서버 기준: x50·교차, 총 시드 3000·진입 시드 300(앱 기본값 = 권장 10%), 보고 있는 봉 없음(전부 자동 박스)
const PRE = `var TF='__srv',MODE='range',LSET='swing',candles=[],CTF=null,VS=null,last=NaN,COIN='BTC',BRK=null;
var localStorage=undefined, document={querySelectorAll:function(){return [];}};
function $(){return null;}
function num(id){return id==='f-acc'?3000:(id==='f-seed'?300:NaN);}
`;
const POST = `
return {applyCalib:applyCalib,pickList:pickList,pickTop:pickTop,pickName:pickName,vsOf:vsOf,
  lockPick:(typeof lockPick!=='undefined'?lockPick:null), lockEnd:(typeof lockEnd!=='undefined'?lockEnd:null),
  setPK:function(t,c){PK[t]=c;}, setVS:function(v){VS=v;}, TFS:TFS, PICKX:PICKX, CFG:CFG,
  SPK:(typeof SPK!=='undefined'?SPK:{}), SPKW:(typeof SPKW!=='undefined'?SPKW:5),
  lockFree:(typeof lockFree!=='undefined'?lockFree:null), lkMine:(typeof lkMine!=='undefined'?lkMine:null),
  alertsOf:(typeof alertsOf!=='undefined'?alertsOf:null), alWant:(typeof alWant!=='undefined'?alWant:null), recoMsg:(typeof recoMsg!=='undefined'?recoMsg:null),
  AL_SRC:(typeof AL_SRC!=='undefined'?AL_SRC:{}), AL_K:(typeof AL_K!=='undefined'?AL_K:[]),
  spkOf:(typeof spkOf!=='undefined'?spkOf:null), spkTitle:(typeof spkTitle!=='undefined'?spkTitle:null), spkBody:(typeof spkBody!=='undefined'?spkBody:null)};`;
// deno-lint-ignore no-explicit-any
export function makeCore(src: string): any { return new Function(PRE + src + POST)(); }

// ── 판정 ─────────────────────────────
type Cand = { t: string; m: string; ls: string; L: boolean; go: boolean; roi: number; n: number; sl: number };
// deno-lint-ignore no-explicit-any
export function judge(src: string, calib: any, ks: Record<string, any[]>, now: number) {
  const C = makeCore(src);
  if (calib) C.applyCalib(calib);
  for (const t of Object.keys(ks)) C.setPK(t, ks[t]);
  if (ks['1h']) C.setVS(C.vsOf(ks['1h']));
  const list: Cand[] = C.pickList(now), go = list.filter((c) => c.go);
  if (!go.length) return { first: null, second: null, name: C.pickName };
  const P = C.pickTop(go);
  return { first: P.first as Cand, second: (P.second || null) as Cand | null, name: C.pickName };
}
// ── 추천 고정: 앞 상태 + 지금 시세 → 다음 상태. 규칙(lockPick·lockEnd)은 앱 core 의 것을 그대로 씀
// deno-lint-ignore no-explicit-any
export type Lock = { t: string; m: string; ls: string; L: boolean; name: string; e: number; e2: number | null; tp: number; sl: number; roi: number; n: number; at: number; b: number; h: number; l: number; chk: number; xr?: number; mv?: number; nx2?: number };
export type Done = Lock & { r: 'win' | 'lose' | 'small' | 'cut' | 'time'; x: number; end: number };
// alts = 진행 중에 따로 나온 다른 자리, done = 최근 12시간 안에 끝난 것. 포지션 종료를 누른 회원만 본다 (소유자 12/23)
export type Reco = { cur: Lock | null; last: Done | null; alts?: Lock[]; done?: Done[] };
const KEEP = 12 * 3600e3;
// deno-lint-ignore no-explicit-any
export function lockStep(src: string, calib: any, ks: Record<string, any[]>, m1: any[], now: number, ms: number, prev: Reco | null): Reco & { ev: 'start' | 'end' | null } {
  const C = makeCore(src), st: Reco = { cur: prev?.cur || null, last: prev?.last || null };
  const two = !!C.lockFree, tEnd = m1[m1.length - 1].t;
  // 사유(y)는 결과 배너에만 쓰므로 10분 뒤에는 떼어 응답을 가볍게 둔다
  const done: Done[] = (prev?.done || []).filter((z) => ms - z.end < KEEP).map((z) => { if (ms - z.end > 600e3) { const { y: _y, ...r } = z as any; return r; } return z; });
  const alts: Lock[] = [];
  for (const k of two ? prev?.alts || [] : []) {
    const r = C.lockEnd(k, m1, now, ms);
    if (r) done.push({ ...k, r: r.r, x: r.x, end: ms }); else alts.push({ ...k, chk: tEnd });
  }
  const pack = (x: Reco): Reco => two ? { ...x, alts, done } : x;
  if (st.cur) {
    const r = C.lockEnd(st.cur, m1, now, ms);
    // 끝난 그 분에는 새 추천을 시작하지 않는다 (결과가 먼저 보이게)
    if (r) { const z: Done = { ...st.cur, r: r.r, x: r.x, end: ms }; if (two) done.push(z); return { ...pack({ cur: null, last: z }), ev: 'end' }; }
    st.cur = { ...st.cur, chk: tEnd };
    if (!two) return { ...st, ev: null };
  }
  if (calib) C.applyCalib(calib);
  for (const t of Object.keys(ks)) C.setPK(t, ks[t]);
  if (ks['1h']) C.setVS(C.vsOf(ks['1h']));
  const go = C.pickList(now).filter((c: Cand) => c.go);
  if (st.cur) {   // 진행 중: 열려 있는 것과 다른 자리만 따로 시작
    const k = C.lockPick(C.lockFree(go, [st.cur, ...alts], now), now, m1[m1.length - 1], ms);
    if (k) alts.push(k);
    return { ...pack(st), ev: null };
  }
  const cur = C.lockPick(go, now, m1[m1.length - 1], ms, st.last);   // 직전 추천을 넘겨 끝난 지 2시간 안의 반대 방향을 막는다 (소유자 12/30, 앱 core 의 lkCool)
  return { ...pack({ cur, last: st.last }), ev: cur ? 'start' : null };
}
// 진행 중에 손절가가 옮겨졌나 (단타 +10%, 스윙 +6%에서 더 가기·+25%). 거래소 주문은 회원이 직접 옮겨야 해서 알린다 (소유자 12/30)
export const moved = (a: Lock | null | undefined, b: Lock | null | undefined) => !!a && !!b && a.at === b.at && a.sl !== b.sl;
// 종료를 누른 회원(o = 구독 설정의 out[코인])에게 이번 분에 알릴 것: 따라가던 추천이 끝났거나 새로 시작한 것
// deno-lint-ignore no-explicit-any
export function mineEvent(C: any, prev: Reco | null, next: Reco, o: { t: number; at: number }, ms: number): Lock | Done | null {
  const a = C.lkMine(prev, o, ms), b = C.lkMine(next, o, ms);
  if (b.cur && b.cur.at !== a.cur?.at) return b.cur;
  if (a.cur && !b.cur && b.last?.at === a.cur.at) return b.last;
  if (moved(a.cur, b.cur)) return { ...b.cur, mv: 1 };
  return null;
}
// 결과 알림의 원금 대비 % (교차 50배, 왕복 수수료 0.08%). 앱의 lkRoi·lkEndRoi 와 같은 계산: 2차 자리에 닿은 적이 있을 때만 '2차까지'를 붙인다
const sg = (p: number) => { const r = Math.abs(p).toFixed(0); return (p >= 0 ? '+' : '−') + r + '%'; };
const roiOf = (k: Lock, v: number, b: number) => { const p = (v - b) / b * 100 * (k.L ? 1 : -1) * 50; return sg(p) + '(수수료 빼면 ' + sg(p - 0.08 * 50) + ')'; };
// deno-lint-ignore no-explicit-any
const endOf = (z: any) => {
  const hit = !!z.e2 && (!!z.h2 || [z.pw, z.x].some((p) => Number.isFinite(p) && (z.L ? p <= z.e2 : p >= z.e2)));
  return '50배 원금 대비 ' + (hit ? '1차만 ' + roiOf(z, z.x, z.e) + '\n2차까지 물탔다면 ' + roiOf(z, z.x, (z.e + z.e2) / 2) : roiOf(z, z.x, z.e));
};
export function lockMsg(coin: string, k: Lock | Done, at: Date) {
  const hm = new Date(at.getTime() + 9 * 3600e3).toISOString().slice(11, 16), side = k.L ? '롱' : '숏', z = k as Done;
  const base = { tag: 'reco|' + coin, url: './?pick=' + encodeURIComponent([coin, k.t, k.m, k.ls, k.L ? 'L' : 'S'].join('|')) };
  if (z.r) return { ...base, url: './',
    title: '킹의 추천 ' + (({ win: '수익 도달', small: '약익절로 정리', cut: '약손절로 정리', time: '시간이 지나 종료' } as Record<string, string>)[z.r] || '손절가 도달') + ' · ' + k.name + ' ' + side,
    body: COINS[coin].ko + ' 추천 진입 ' + usd(k.e) + ' → ' + usd(z.x) + '\n' + endOf(z) + (z.r === 'small' || z.r === 'cut' ? '\n이 추천은 여기서 모두 정리합니다' : '') +
      (z.r === 'time' ? '\n이미 들어간 분은 정해 둔 익절·손절가 그대로입니다' : '') +
      '\n' + hm + ' 기준 · 추천가 기준 결과라 실제 체결과 다를 수 있습니다' };
  if (k.mv) return { ...base, title: '손절가를 옮길 때입니다 · ' + k.name + ' ' + side,
    body: COINS[coin].ko + ' 거래소 손절(SL) 주문을 ' + usd(k.sl) + '로 옮겨 주세요\n이 자리에서 끝나면 50배 원금 대비 ' + roiOf(k, k.sl, k.e) +
      (k.nx2 ? '\n아직 안 닿은 2차 주문은 취소해 주세요' : '') + '\n익절가 ' + usd(k.tp) + '는 그대로입니다\n' + hm + ' 기준 · 이미 그 가격을 지났다면 앱에서 진행 상태를 먼저 확인해 주세요' };
  return { ...base,
    title: '킹의 추천 · ' + k.name + ' · ' + side + ' 자리',
    body: COINS[coin].ko + ' ' + usd(k.e) + ' · 익절 ' + usd(k.tp) + ' · 손절 ' + usd(k.sl) + (k.xr ? '\n중간에 약익절' + (k.ls === 'scalp' ? '로' : '·약손절로') + ' 먼저 끝날 수 있습니다. 손절가를 옮길 때도 알려 드립니다' : '') +
      '\n과거 측정 1회 평균 원금 대비 ' + (k.roi < 0 ? '−' + Math.abs(k.roi) : '+' + k.roi) + '% (' + k.n.toLocaleString('en-US') + '건)' +
      '\n' + hm + ' 기준 · 참고용\n모든 투자의 판단과 책임은 본인에게 있습니다.' };
}
export const keyOf = (coin: string, c: Cand) => [coin, c.t, c.m, c.ls, c.L ? 'L' : 'S'].join('|');
const usd = (v: number) => (isFinite(v) ? '$' + Math.round(v).toLocaleString('en-US') : '—');
export function message(coin: string, c: Cand, name: (c: Cand) => string, now: number, at: Date) {
  const kst = new Date(at.getTime() + 9 * 3600e3), hm = kst.toISOString().slice(11, 16);
  return {
    title: '킹의 추천 · ' + name(c) + ' · ' + (c.L ? '롱' : '숏') + ' 자리',
    body: COINS[coin].ko + ' ' + Math.round(now).toLocaleString('en-US') + ' · 손절 ' + usd(c.sl) +
      '\n과거 측정 1회 평균 원금 대비 ' + (c.roi < 0 ? '−' + Math.abs(c.roi) : '+' + c.roi) + '% (' + c.n.toLocaleString('en-US') + '건)' +
      '\n' + hm + ' 기준 · 참고용\n모든 투자의 판단과 책임은 본인에게 있습니다.',
    tag: keyOf(coin, c),
    url: './?pick=' + encodeURIComponent([coin, c.t, c.m, c.ls].join('|')),
  };
}

// ── 웹 푸시 (RFC 8291 aes128gcm + VAPID RFC 8292) ─────────────────
const te = new TextEncoder();
export const b64u = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
export const unb64u = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
const cat = (...a: Uint8Array[]) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
async function hmac(key: Uint8Array, data: Uint8Array) {
  const k = await crypto.subtle.importKey('raw', key, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', k, data));
}
export async function encrypt(p256dh: string, auth: string, payload: Uint8Array, salt?: Uint8Array, asPair?: CryptoKeyPair) {
  const ua = unb64u(p256dh), sec = unb64u(auth);
  const as = asPair || (await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits'])) as CryptoKeyPair;
  const asPub = new Uint8Array(await crypto.subtle.exportKey('raw', as.publicKey));
  const uaKey = await crypto.subtle.importKey('raw', ua, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const ecdh = new Uint8Array(await crypto.subtle.deriveBits({ name: 'ECDH', public: uaKey }, as.privateKey, 256));
  const prkKey = await hmac(sec, ecdh);
  const ikm = await hmac(prkKey, cat(te.encode('WebPush: info\0'), ua, asPub, new Uint8Array([1])));
  salt = salt || crypto.getRandomValues(new Uint8Array(16));
  const prk = await hmac(salt, ikm);
  const cek = (await hmac(prk, cat(te.encode('Content-Encoding: aes128gcm\0'), new Uint8Array([1])))).slice(0, 16);
  const nonce = (await hmac(prk, cat(te.encode('Content-Encoding: nonce\0'), new Uint8Array([1])))).slice(0, 12);
  const k = await crypto.subtle.importKey('raw', cek, 'AES-GCM', false, ['encrypt']);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce }, k, cat(payload, new Uint8Array([2]))));
  const rs = new Uint8Array([0, 0, 16, 0]);
  return cat(salt, rs, new Uint8Array([asPub.length]), asPub, ct);
}
export async function vapidKeys() {
  const kp = (await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify'])) as CryptoKeyPair;
  return { pub: b64u(new Uint8Array(await crypto.subtle.exportKey('raw', kp.publicKey))), jwk: await crypto.subtle.exportKey('jwk', kp.privateKey) };
}
// deno-lint-ignore no-explicit-any
export async function vapidAuth(endpoint: string, V: { pub: string; jwk: any }) {
  const aud = new URL(endpoint).origin, exp = Math.floor(Date.now() / 1000) + 12 * 3600;
  const h = b64u(te.encode(JSON.stringify({ typ: 'JWT', alg: 'ES256' })));
  const p = b64u(te.encode(JSON.stringify({ aud, exp, sub: SITE.replace(/\/$/, '') })));
  const key = await crypto.subtle.importKey('jwk', V.jwk, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, te.encode(h + '.' + p)));
  return 'vapid t=' + h + '.' + p + '.' + b64u(sig) + ', k=' + V.pub;
}
// deno-lint-ignore no-explicit-any
async function sendPush(sub: { endpoint: string; p256dh: string; auth: string }, msg: any, V: any) {
  const body = await encrypt(sub.p256dh, sub.auth, te.encode(JSON.stringify(msg)));
  const r = await fetch(sub.endpoint, {
    method: 'POST',
    headers: { 'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', TTL: String(msg.ttl || TTL), Urgency: 'high', Topic: msg.tag.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 32), Authorization: await vapidAuth(sub.endpoint, V) },
    body, signal: AbortSignal.timeout(8000),
  });
  await r.body?.cancel();
  return r.status;
}
// 잠깐의 오류(혼잡·끊김)는 한 번 더 보냄
// deno-lint-ignore no-explicit-any
async function sendTry(s: any, m: any, V: any) {
  for (let i = 0; ; i++) {
    let st = 0;
    try { st = await sendPush(s, m, V); } catch (_) { /* 아래에서 다시 */ }
    if (i || (st && st !== 429 && st < 500)) return st;
    await new Promise((r) => setTimeout(r, 1500));
  }
}

// ── DB (PostgREST, 서비스 키는 Supabase 가 함수에 자동으로 넣어 줌) ─────────
const SB = (globalThis as any).Deno?.env.get('SUPABASE_URL') || '';
// 새 방식 비밀키(sb_secret_…)가 있으면 그것을, 없으면 예전 service_role 키를 씀 (새 프로젝트는 예전 키가 꺼져 있을 수 있음)
const SK = (() => {
  const E = (globalThis as any).Deno?.env;
  try { const j = JSON.parse(E?.get('SUPABASE_SECRET_KEYS') || '{}'); const k = j.default || Object.values(j)[0]; if (k) return String(k); } catch (_) { /* 없으면 아래 */ }
  return E?.get('SUPABASE_SERVICE_ROLE_KEY') || '';
})();
// deno-lint-ignore no-explicit-any
async function db(path: string, init: RequestInit = {}): Promise<any> {
  const r = await fetch(SB + '/rest/v1/' + path, { ...init, headers: { apikey: SK, Authorization: 'Bearer ' + SK, 'Content-Type': 'application/json', Prefer: 'return=representation', ...(init.headers || {}) } });
  if (!r.ok) throw new Error('db ' + r.status + ' ' + (await r.text()).slice(0, 200) + ' @' + path.split('?')[0]);
  const t = await r.text(); return t ? JSON.parse(t) : null;
}
async function getState(k: string) { const r = await db('kb_push_state?k=eq.' + encodeURIComponent(k) + '&select=v'); return r[0]?.v ?? null; }
// deno-lint-ignore no-explicit-any
async function setState(k: string, v: any) { await db('kb_push_state?on_conflict=k', { method: 'POST', headers: { Prefer: 'resolution=merge-duplicates,return=minimal' }, body: JSON.stringify({ k, v, at: new Date().toISOString() }) }); }
async function claim() {   // 40초 안에 두 번 돌지 않게
  const cut = new Date(Date.now() - 40e3).toISOString();
  const r = await db('kb_push_state?k=eq.lock&at=lt.' + encodeURIComponent(cut), { method: 'PATCH', body: JSON.stringify({ at: new Date().toISOString() }) });
  if (r.length) return true;
  const ex = await db('kb_push_state?k=eq.lock&select=k');
  if (!ex.length) { await setState('lock', {}); return true; }
  return false;
}

async function getJ(u: string) { const r = await fetch(u, { cache: 'no-store' }); if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); }
async function klines(sym: string, t: string, from?: number) {
  const j = await getJ(FAPI + 'klines?symbol=' + sym + '&interval=' + t + (from ? '&startTime=' + from + '&limit=1500' : '&limit=300'));
  // deno-lint-ignore no-explicit-any
  return j.map((r: any) => ({ t: +r[0], o: +r[1], h: +r[2], l: +r[3], c: +r[4], v: +r[5] }));
}

export async function tick() {
  if (!(await claim())) return { skip: 'locked' };
  let V = await getState('vapid');
  if (!V) { V = await vapidKeys(); await setState('vapid', V); }
  const [html, calib] = await Promise.all([
    fetch(SITE + 'index.html?t=' + Date.now()).then((r) => r.text()),
    getJ(SITE + 'calib.json?t=' + Date.now()).catch(() => null),
  ]);
  const src = coreSource(html);
  const seen: Record<string, number> = (await getState('seen')) || {};
  const nowMs = Date.now(), at = new Date();
  // deno-lint-ignore no-explicit-any
  const fresh: { coin: string; c: Cand; msg: any }[] = [];
  const out: Record<string, string> = {};
  const reco: Record<string, Reco> = (await getState('reco')) || {}, CM = makeCore(src), locked = !!CM.lockPick, step: Record<string, [Reco | null, Reco]> = {}, KS: Record<string, any> = {};
  // 끝난 결과·손절가 옮기기는 늦게라도 받아야 하므로 1시간까지 배달을 기다림
  const msgOf = (coin: string, k: Lock | Done) => { let m: any = lockMsg(coin, k, at); try { if (CM.recoMsg) m = CM.recoMsg(k, m); } catch (_) { /* 원래 문구로 */ } return (k as Done).r || k.mv ? { ...m, ttl: 3600 } : m; };
  for (const coin of Object.keys(COINS)) {
    try {
      const sym = COINS[coin].sym, tfs = ['1m', '3m', '5m', '15m', '30m', '1h', '1d'];
      const [px, ...ks] = await Promise.all([getJ(FAPI + 'ticker/price?symbol=' + sym), ...tfs.map((t) => klines(sym, t))]);
      const now = parseFloat(px.price), K: Record<string, unknown[]> = {};
      tfs.forEach((t, i) => (K[t] = ks[i]));
      KS[coin] = K;
      if (locked) {
        const prev = reco[coin] || null, was: Reco | null = prev && JSON.parse(JSON.stringify(prev));   // lockEnd 가 진행 기록을 고치므로 앞 상태는 따로 둔다
        // 서버가 오래 쉬었으면(1분봉 300개 넘게) 못 본 구간부터 다시 받아 놓친 익절·손절이 없게
let m1 = ks[0];
        const chk0 = Math.min(...[prev?.cur, ...(prev?.alts || [])].filter(Boolean).map((k) => k!.chk));
        if (isFinite(chk0) && chk0 < m1[0].t) {
          const old: any[] = [];
          for (let from = chk0, q = 0; q < 4 && from < ks[0][0].t; q++) {
            const a = (await klines(sym, '1m', from)).filter((c: any) => c.t < ks[0][0].t);
            if (!a.length) break;
            old.push(...a); from = a[a.length - 1].t + 60e3;
          }
          m1 = old.concat(m1);
        }
        const S = lockStep(src, calib, K as any, m1, now, nowMs, prev);
        const { ev: _ev, ...nx } = S; reco[coin] = nx; step[coin] = [was, nx];
        const k = S.ev === 'start' ? S.cur : S.ev === 'end' ? S.last : moved(was?.cur, S.cur) ? { ...S.cur!, mv: 1 } : null;
        if (k) fresh.push({ coin, c: k as any, msg: msgOf(coin, k) });
        out[coin] = S.cur ? '진행 중 ' + S.cur.name + (S.cur.L ? ' 롱' : ' 숏') : S.ev === 'end' ? '끝 ' + S.last!.r : '대기';
        continue;
      }
      const J = judge(src, calib, K as any, now);
      for (const c of [J.first, J.second]) {
        if (!c) continue;
        const k = keyOf(coin, c), isNew = !(seen[k] && nowMs - seen[k] < REPEAT_MS);
        seen[k] = nowMs;
        if (isNew) fresh.push({ coin, c, msg: message(coin, c, J.name, now, at) });
      }
      out[coin] = J.first ? keyOf(coin, J.first) : '대기';
    } catch (e) { out[coin] = '오류: ' + (e as Error).message; }
  }
  // 나스닥·유가 급등·급락 (소유자 12/11): 기준은 앱 core 의 SPK·spkOf 그대로. 같은 종목·방향은 30분 안에 다시 안 보냄. 코인 선택과 상관없이 모두에게
  const spk: any[] = [];
  try {
    const C = makeCore(src);
    if (C.spkOf) for (const sym of Object.keys(C.SPK)) {
      const j = await getJ(FAPI + 'klines?symbol=' + sym + '&interval=1m&limit=' + (C.SPKW + 1));
      const x = C.spkOf(sym, j.map((r: any) => ({ t: +r[0], c: +r[4] })));
      if (!x) continue;
      const k = 'spk|' + sym + '|' + (x.up ? 'u' : 'd');
      if (seen[k] && nowMs - seen[k] < 30 * 60 * 1000) continue;
      seen[k] = nowMs;
      const hm = new Date(nowMs + 9 * 3600e3).toISOString().slice(11, 16);
      spk.push({ title: C.spkTitle(x), body: C.spkBody(x) + '\n' + hm + ' 기준 · 참고용', tag: k, url: './' });
    }
  } catch (e) { out.spk = '오류: ' + (e as Error).message; }
  // 앱 소식: 규칙·문구·받을 사람 기준이 모두 앱 core 에 있다. 여기 오류는 추천 알림에 영향을 주지 않는다
  let news: any[] = [];
  try {
    if (CM.alertsOf) {
      const S: Record<string, any> = {}, X: Record<string, any> = {};
      await Promise.all([
        ...Object.keys(CM.AL_SRC).map(async (k) => { S[k] = await getJ(SITE + CM.AL_SRC[k] + '?t=' + nowMs).catch(() => null); }),
        ...CM.AL_K.map(async (a: string[]) => { X[a.join('|')] = await klines(a[0], a[1]).catch(() => null); }),
      ]);
      const r = CM.alertsOf({ ms: nowMs, src: S, K: KS, X, reco, seen, mem: await getState('news') });
      await setState('news', r.mem);
      news = r.msgs.slice(0, 8);   // 한 번에 너무 많이 나가지 않게
      if (r.mem.err) out.news = JSON.stringify(r.mem.err);
    }
  } catch (e) { out.news = '오류: ' + (e as Error).message; }
  for (const k of Object.keys(seen)) if (nowMs - seen[k] > 6 * 3600e3) delete seen[k];
  await setState('seen', seen);
  // 앱이 읽는 값에 서버 판과 마지막 발송 결과(종류·시각·성공 비율, 회원 수는 안 적음)를 같이 둔다. 앱은 코인 칸만 읽는다
  const log = (await getState('log')) || {};
  if (locked) await setState('reco', { ...reco, _al: { v: 3, news: out.news || 'ok', log } });
  let sent = 0, gone = 0;
  // 종료한 회원만 받는 새 자리·결과가 있을 수 있으면 구독 목록을 읽는다
  const side = Object.values(step).some(([a, b]) => JSON.stringify([a?.alts, a?.done, a?.cur].map((x: any) => [].concat(x || []).map((k: any) => k.at + '|' + k.sl))) !== JSON.stringify([b.alts, b.done, b.cur].map((x: any) => [].concat(x || []).map((k: any) => k.at + '|' + k.sl))));
  if (fresh.length || spk.length || news.length || side) {
    const subs = await db('rpc/kb_push_targets', { method: 'POST', body: '{}' });
    const h = new Date(nowMs + 9 * 3600e3).getUTCHours(), cnt: Record<string, [number, number]> = {};
    // deno-lint-ignore no-explicit-any
    const one = async (s: any) => {
      const p = s.prefs || {}, coins: string[] = p.coins || ['BTC'], box: [string, any][] = [];
      if (p.quiet && h < 8) return;
      if (p.k?.spk !== false) for (const m of spk) box.push(['spk', m]);
      for (const coin of coins) {   // 코인마다 최대 1건 (배너 윗줄 우선)
        const o = p.out?.[coin], sp = step[coin], own = CM.lkMine && sp && o && nowMs - o.t < KEEP;
        const k = own ? mineEvent(CM, sp[0], sp[1], o, nowMs) : null;
        const f = (own ? (k ? [{ coin, c: k as any, msg: msgOf(coin, k) }] : []) : fresh).find((x) => x.coin === coin && (x.c.ls === 'scalp' ? p.sc !== false : p.sw !== false));
        if (f) box.push(['reco', f.msg]);
      }
      for (const m of news) if (CM.alWant(p, m, h)) box.push([m.k, m]);
      for (const [kind, m] of box) {
        const st = await sendTry(s, m, V), n = cnt[kind] || (cnt[kind] = [0, 0]);
        if (st === 404 || st === 410) { await db('kb_push_subs?endpoint=eq.' + encodeURIComponent(s.endpoint), { method: 'DELETE' }).catch(() => null); gone++; return; }
        n[1]++; if (st >= 200 && st < 300) { n[0]++; sent++; }
      }
    };
    for (let i = 0; i < subs.length; i += 25) await Promise.all(subs.slice(i, i + 25).map((s: any) => one(s).catch(() => null)));   // 한 명 실패해도 나머지는 보냄
    for (const k of Object.keys(cnt)) if (cnt[k][1]) log[k] = { at: nowMs, ok: Math.round(cnt[k][0] / cnt[k][1] * 100) };
    if (Object.keys(cnt).length) await setState('log', log);
  }
  return { region: (globalThis as any).Deno?.env.get('SB_REGION') || '', out, fresh: fresh.map((f) => f.msg.tag), spk: spk.map((m) => m.tag), news: news.map((m) => m.tag), sent, gone };
}

if ((globalThis as any).Deno?.serve) {
  (globalThis as any).Deno.serve(async () => {
    try { return new Response(JSON.stringify(await tick()), { headers: { 'Content-Type': 'application/json' } }); }
    catch (e) { return new Response(JSON.stringify({ error: (e as Error).message }), { status: 500 }); }
  });
}
