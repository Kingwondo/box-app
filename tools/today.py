"""임시 (12/8): 지금 시장 지표 + 오늘(KST 12/8) 봉별 재현. OKX BTC-USDT-SWAP."""
import sys, os, json, time, urllib.request
sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
import calib as C

UA = {"User-Agent": "kings-box-verify/1.0"}
def get(u):
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa
            last = e; time.sleep(1.5 * (i + 1))
    raise RuntimeError('%s %s' % (u, last))

BAR = {'1m': '1m', '3m': '3m', '5m': '5m', '15m': '15m', '1h': '1H', '4h': '4H', '1d': '1Dutc'}
MS = {'1m': 1, '3m': 3, '5m': 5, '15m': 15, '1h': 60, '4h': 240, '1d': 1440}
def candles(tf, n):
    out, after = [], None
    while len(out) < n:
        u = 'https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT-SWAP&bar=%s&limit=100' % BAR[tf]
        if after: u += '&after=%d' % after
        d = get(u)['data']
        if not d: break
        for r in d:
            out.append({'t': int(r[0]), 'o': float(r[1]), 'h': float(r[2]), 'l': float(r[3]), 'c': float(r[4]), 'v': float(r[6] if len(r) > 6 else r[5]), 'done': r[-1] == '1'})
        after = int(d[-1][0]); time.sleep(0.12)
    out.sort(key=lambda c: c['t'])
    return [c for c in out if c['done']]

def ema(v, n):
    k = 2 / (n + 1.0); o = []; e = None
    for x in v:
        e = x if e is None else e + k * (x - e); o.append(e)
    return o
def rsi(v, n=14):
    g = l = 0.0
    for i in range(1, n + 1):
        d = v[i] - v[i - 1]; g += max(d, 0); l += max(-d, 0)
    g /= n; l /= n; out = [None] * (n + 1)
    for i in range(n + 1, len(v)):
        d = v[i] - v[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n; l = (l * (n - 1) + max(-d, 0)) / n
        out.append(100 - 100 / (1 + g / l) if l else 100)
    return out
def kst(t): return time.strftime('%m/%d %H:%M', time.gmtime(t / 1000 + 9 * 3600))

old = json.load(open('/tmp/calib-old.json'))['tf']
new = json.load(open('calib.json'))['tf']
import calendar
DAY0 = calendar.timegm((2026, 12, 7, 15, 0, 0)) * 1000  # KST 12/8 00:00

print('### 지금 시장 (%s KST)' % kst(time.time() * 1000))
for tf, n in (('15m', 400), ('1h', 400), ('4h', 400), ('1d', 300)):
    cs = candles(tf, n); cl = [c['c'] for c in cs]
    e12, e26 = ema(cl, 12), ema(cl, 26); mac = [a - b for a, b in zip(e12, e26)]; sig = ema(mac, 9)
    e50, e200 = ema(cl, 50), ema(cl, 200); r = rsi(cl)
    lastx = None
    for i in range(len(cs) - 1, 0, -1):
        if (mac[i] - sig[i]) * (mac[i - 1] - sig[i - 1]) < 0:
            lastx = ('골든' if mac[i] > sig[i] else '데드', kst(cs[i]['t'])); break
    gx = None
    for i in range(len(cs) - 1, 200, -1):
        if (e50[i] - e200[i]) * (e50[i - 1] - e200[i - 1]) < 0:
            gx = ('골든' if e50[i] > e200[i] else '데드', kst(cs[i]['t'])); break
    av = sum(c['v'] for c in cs[-21:-1]) / 20
    print('%s: 종가 %.0f · RSI %.0f · MACD %s (히스토그램 %+.0f, 마지막 교차 %s %s) · EMA50/200 %s (교차 %s) · 거래량 직전봉 %.1f배' % (
        tf, cl[-1], r[-1], '위' if mac[-1] > sig[-1] else '아래', mac[-1] - sig[-1], lastx[0] if lastx else '-', lastx[1] if lastx else '',
        '골든(50>200)' if e50[-1] > e200[-1] else '데드(50<200)', ('%s %s' % gx) if gx else '창 안에 없음', cs[-1]['v'] / av if av else 0))
try:
    tv = get('https://www.okx.com/api/v5/rubik/stat/taker-volume?ccy=BTC&instType=CONTRACTS&period=1H')['data'][:24]
    s = sum(float(x[1]) for x in tv); b = sum(float(x[2]) for x in tv)
    s4 = sum(float(x[1]) for x in tv[:4]); b4 = sum(float(x[2]) for x in tv[:4])
    print('테이커 매수/매도 (OKX 선물): 최근 24시간 매수 %.0f%% · 최근 4시간 매수 %.0f%%' % (b / (b + s) * 100, b4 / (b4 + s4) * 100))
except Exception as e: print('테이커 실패', e)
try:
    bk = get('https://www.okx.com/api/v5/market/books?instId=BTC-USDT-SWAP&sz=400')['data'][0]
    mid = (float(bk['asks'][0][0]) + float(bk['bids'][0][0])) / 2
    for pct in (0.25, 0.5):
        a = sum(float(x[1]) for x in bk['asks'] if float(x[0]) <= mid * (1 + pct / 100))
        b = sum(float(x[1]) for x in bk['bids'] if float(x[0]) >= mid * (1 - pct / 100))
        print('호가 ±%.2f%%: 매수벽 %.0f · 매도벽 %.0f 계약 (매수 비중 %.0f%%)' % (pct, b, a, b / (a + b) * 100))
except Exception as e: print('호가 실패', e)
try:
    fr = get('https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP')['data'][0]
    print('펀딩비 %.4f%%' % (float(fr['fundingRate']) * 100))
    ls = get('https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio?ccy=BTC&period=1H')['data'][:1]
    print('롱/숏 계정 비율 %s' % ls[0][1])
    oi = get('https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-volume?ccy=BTC&period=1H')['data']
    print('미결제약정 24시간 변화 %+.1f%%' % ((float(oi[0][1]) / float(oi[24][1]) - 1) * 100))
except Exception as e: print('파생 지표 실패', e)

print('\n### 오늘(KST 12/8 00시~) 봉별 재현 — 앱이 낸 자리와 결과')
C.AHEAD = 0
for tf in ('1m', '3m', '5m', '15m', '1h', '4h'):
    need = (int(time.time() * 1000) - DAY0) // (MS[tf] * 60000) + C.WIN + 260
    cs = candles(tf, need); S = C.Series(cs)
    cl = [c['c'] for c in cs]; e50, e200 = ema(cl, 50), ema(cl, 200)
    i0 = next(i for i, c in enumerate(cs) if c['t'] >= DAY0)
    day = cs[i0:]
    print('\n[%s] 오늘 시가 %.0f · 고가 %.0f · 저가 %.0f · 지금 %.0f (%+.2f%%)' % (tf, day[0]['o'], max(c['h'] for c in day), min(c['l'] for c in day), day[-1]['c'], (day[-1]['c'] / day[0]['o'] - 1) * 100))
    def outcome(i, up, entry, sl, tp, nf):
        filled = not nf
        for j in range(i, len(cs)):
            q = cs[j]; first = (j == i and not nf)
            if not filled:
                if (q['l'] <= entry) if up else (q['h'] >= entry): filled = first = True
                else: continue
            if (q['l'] <= sl) if up else (q['h'] >= sl): return '손절 %s' % kst(q['t'])
            if not first and ((q['h'] >= tp) if up else (q['l'] <= tp)): return '익절 %s' % kst(q['t'])
        return '진행중' if filled else '미체결'
    tally = {}
    for kind, evs in (('역추세', C.range_events(cs, S)), ('추세', C.break_events(cs, S))):
        key = 'range' if kind == '역추세' else 'brk'
        for e in evs:
            if e['i'] < i0: continue
            up = e['up']; g = 1 if up else -1; W = e['W']
            trend = '골든' if e50[e['i'] - 1] > e200[e['i'] - 1] else '데드'
            if kind == '역추세':
                entry = e['base'] + g * C.ENTRY * W; ii, nf = e['i'], False
            else:
                entry = e['edge'] - g * C.pullback(e['edge'], W) / 4.0; ii, nf = e['i'] + 1, True
            line = '  %s %s %s 진입 %.0f (EMA50/200 %s)' % (kst(cs[e['i']]['t']), kind, '롱' if up else '숏', entry, trend)
            for lab, row in (('예전', old[tf].get(key)), ('새', new[tf].get(key))):
                if not row or (kind == '추세' and e['vr'] < row.get('vol', 0)):
                    line += ' | %s: 안 냄' % lab; continue
                sl = (e['base'] if kind == '역추세' else e['edge']) - g * row['sl'] * W
                if row.get('scap'): sl = entry - g * min(abs(entry - sl), row['scap'] * entry)
                tgt = (e['base'] + g * C.T1 * W) if kind == '역추세' else (e['edge'] + g * C.BT1 * W)
                tp = entry + g * min(abs(tgt - entry), C.TCAP * entry)
                line += ' | %s(스윙): %s' % (lab, outcome(ii, up, entry, sl, tp, nf))
            sk = 'scR' if kind == '역추세' else 'scB'
            so = outcome(ii, up, entry, entry * (1 - g * C.SCALP), entry * (1 + g * C.SCALP), True)
            line += ' | 단타±0.32%%: %s (예전 측정 %s)' % (so, 'ok' if (old[tf].get(sk) or {}).get('roi', -1) > 0 else '막힘')
            print(line)
            k = (kind, '롱' if up else '숏'); tally[k] = tally.get(k, 0) + 1
    print('  자리 수: %s' % ', '.join('%s %s %d' % (a, b, n) for (a, b), n in sorted(tally.items())))
