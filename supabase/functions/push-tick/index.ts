// 킹스박스 추천 알림 서버 (Supabase Edge Function "push-tick")
// 1분마다 pg_cron 이 부릅니다. 하는 일:
//  1) dykingsbox.com/index.html 에서 /*@core*/ 표시 구간(킹의 추천 계산 코드)을 그대로 읽어 실행
//     → 앱 화면의 킹의 추천과 글자 하나 다르지 않은 같은 코드로 판정 (서로 엇갈리지 않게)
//  2) 바이낸스 선물 시세(앱과 같은 주소)로 BTC·ETH 킹의 추천을 계산
//  3) 새로 뜬 자리만, 알림 켠 회원 폰으로 웹 푸시 발송 (같은 자리는 20분 안에 다시 안 보냄)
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
  setPK:function(t,c){PK[t]=c;}, setVS:function(v){VS=v;}, TFS:TFS, PICKX:PICKX, CFG:CFG,
  SPK:(typeof SPK!=='undefined'?SPK:{}), SPKW:(typeof SPKW!=='undefined'?SPKW:5),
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
export const keyOf = (coin: string, c: Cand) => [coin, c.t, c.m, c.ls, c.L ? 'L' : 'S'].join('|');
const usd = (v: number) => (isFinite(v) ? '$' + Math.round(v).toLocaleString('en-US') : '—');
export function message(coin: string, c: Cand, name: (c: Cand) => string, now: number, at: Date) {
  const kst = new Date(at.getTime() + 9 * 3600e3), hm = kst.toISOString().slice(11, 16);
  return {
    title: '킹의 추천 · ' + name(c) + ' · ' + (c.L ? '롱' : '숏') + ' 자리',
    body: COINS[coin].ko + ' ' + Math.round(now).toLocaleString('en-US') + ' · 손절 ' + usd(c.sl) +
      '\n과거 측정 1회 평균 원금 대비 +' + c.roi + '% (' + c.n.toLocaleString('en-US') + '건)' +
      '\n' + hm + ' 기준 · 참고용, 판단은 직접',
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
    headers: { 'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', TTL: String(TTL), Urgency: 'high', Topic: msg.tag.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 32), Authorization: await vapidAuth(sub.endpoint, V) },
    body,
  });
  await r.body?.cancel();
  return r.status;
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
async function klines(sym: string, t: string) {
  const j = await getJ(FAPI + 'klines?symbol=' + sym + '&interval=' + t + '&limit=300');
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
  for (const coin of Object.keys(COINS)) {
    try {
      const sym = COINS[coin].sym, tfs = ['1m', '3m', '5m', '15m', '30m', '1h', '4h', '1d'];  // 4h: 1시간·4시간 추세 규칙(12/13)
      const [px, ...ks] = await Promise.all([getJ(FAPI + 'ticker/price?symbol=' + sym), ...tfs.map((t) => klines(sym, t))]);
      const now = parseFloat(px.price), K: Record<string, unknown[]> = {};
      tfs.forEach((t, i) => (K[t] = ks[i]));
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
  for (const k of Object.keys(seen)) if (nowMs - seen[k] > 6 * 3600e3) delete seen[k];
  await setState('seen', seen);
  let sent = 0, gone = 0;
  if (fresh.length || spk.length) {
    const subs = await db('rpc/kb_push_targets', { method: 'POST', body: '{}' });
    const h = new Date(nowMs + 9 * 3600e3).getUTCHours();
    for (const s of subs) {
      const p = s.prefs || {}, coins: string[] = p.coins || ['BTC'];
      if (p.quiet && h < 8) continue;
      let dead = false;
      for (const m of spk) {
        try {
          const st = await sendPush(s, m, V);
          if (st === 404 || st === 410) { await db('kb_push_subs?endpoint=eq.' + encodeURIComponent(s.endpoint), { method: 'DELETE' }); gone++; dead = true; break; }
          else if (st < 300) sent++;
        } catch (_) { /* 한 명 실패해도 나머지는 보냄 */ }
      }
      if (dead) continue;
      for (const coin of coins) {   // 코인마다 최대 1건 (배너 윗줄 우선)
        const f = fresh.find((x) => x.coin === coin && (x.c.ls === 'scalp' ? p.sc !== false : p.sw !== false));
        if (!f) continue;
        try {
          const st = await sendPush(s, f.msg, V);
          if (st === 404 || st === 410) { await db('kb_push_subs?endpoint=eq.' + encodeURIComponent(s.endpoint), { method: 'DELETE' }); gone++; break; }
          else if (st < 300) sent++;
        } catch (_) { /* 한 명 실패해도 나머지는 보냄 */ }
      }
    }
  }
  return { region: (globalThis as any).Deno?.env.get('SB_REGION') || '', out, fresh: fresh.map((f) => f.msg.tag), spk: spk.map((m) => m.tag), sent, gone };
}

if ((globalThis as any).Deno?.serve) {
  (globalThis as any).Deno.serve(async () => {
    try { return new Response(JSON.stringify(await tick()), { headers: { 'Content-Type': 'application/json' } }); }
    catch (e) { return new Response(JSON.stringify({ error: (e as Error).message }), { status: 500 }); }
  });
}
