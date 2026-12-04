#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KING'S BOX 회원앱·관리자앱 자동 점검.

로컬에 저장소를 띄우고, 거래소·Supabase·TradingView 응답을 가짜로 바꾼 뒤
화면폭 3종 x 박스 3종 x 분봉 7종 x 역추세/추세 x 스윙/단타를 전부 돌린다.
자바스크립트 오류, 차트 라벨 겹침, 가로 넘침을 세어서 보고한다. 눈으로 보고 넘기지 않는다.

필요한 것:  pip install playwright && playwright install chromium
사용법:     python3 tools/qa.py        (저장소 루트에서)

라벨 겹침은 index.html 의 flushLab() 이 window.__LBL 에 남기는 좌표로 센다.
그 변수를 지우면 이 점검도 같이 못 쓰게 된다.
"""

import asyncio, json, random, time, http.server, socketserver, threading, functools, urllib.request
from playwright.async_api import async_playwright
PORT=8791  # 쓰는 포트가 겹치면 바꾸세요
h=functools.partial(http.server.SimpleHTTPRequestHandler, directory='.')
class Q(socketserver.TCPServer): allow_reuse_address=True
srv=Q(("127.0.0.1",PORT),h); threading.Thread(target=srv.serve_forever,daemon=True).start()
BOXES=[(50368.0,52748.0,50700.0),(51302.0,57610.0,50560.0),(60100.0,60900.0,60500.0)]
def klines(LO,HI,PX,seed):
    out=[];t=int(time.time()*1000)-400*900000;random.seed(seed)
    for i in range(400):
        c=LO+(HI-LO)*(0.5+0.55*random.uniform(-1,1)); o=c*(1+random.uniform(-.0015,.0015))
        out.append([t+i*900000,f"{o:.1f}",f"{max(o,c)*1.0015:.1f}",f"{min(o,c)*0.9985:.1f}",f"{c:.1f}",
                    f"{random.uniform(50,900):.1f}",0,"0",0,"0","0","0"])
    out[-1][4]=f"{PX:.1f}"; return out
OI=[{"sumOpenInterest":f"{80000+i*90:.2f}"} for i in range(25)]
LS=[{"longAccount":"0.62","shortAccount":"0.38"}]
PI={"lastFundingRate":"0.00042","nextFundingTime":int(time.time()*1000)+3*3600*1000}
OVER="""(()=>{var L=window.__LBL||[];var bad=[];
for(var i=0;i<L.length;i++)for(var j=i+1;j<L.length;j++){var a=L[i],b=L[j];
 if(!(a.x+a.w+1<b.x||b.x+b.w+1<a.x) && Math.abs(a.y-b.y)<13) bad.push([i,j]);}
return bad.length;})()"""
async def main():
    errs=[]; combos=0; overlaps=0; over_w=0; bad404=[]
    async with async_playwright() as pw:
        b=await pw.chromium.launch()
        for vw,vh in ((390,900),(820,1200),(1700,1100)):
            ctx=await b.new_context(viewport={'width':vw,'height':vh})
            pg=await ctx.new_page()
            pg.on('pageerror',lambda e:errs.append(f'{vw}px PAGEERROR: {e}'))
            pg.on('response',lambda r: bad404.append(f'{r.status} {r.url.split("/")[-1]}')
                  if r.status>=400 and '127.0.0.1' in r.url else None)
            st={'i':0}
            async def route(rt):
                u=rt.request.url; LO,HI,PX=BOXES[st['i']]
                if 'premiumIndex' in u: body=PI
                elif 'openInterestHist' in u: body=OI
                elif 'globalLongShortAccountRatio' in u: body=LS
                elif 'ticker/price' in u: body={'price':f'{PX:.1f}'}
                else: body=klines(LO,HI,PX,st['i']+1)
                await rt.fulfill(status=200,content_type='application/json',body=json.dumps(body))
            await pg.route('**binance.com/**',route)
            await pg.route('**supabase.co/**',lambda rt: asyncio.ensure_future(
                rt.fulfill(status=200,content_type='application/json',body='{"ok":true}')))
            await pg.route('**tradingview.com/**',lambda rt: asyncio.ensure_future(
                rt.fulfill(status=200,content_type='application/javascript',body='/*x*/')))
            await pg.add_init_script("window.WebSocket=function(u){this.url=u;};"
                                     "window.WebSocket.prototype.close=function(){};")
            await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(600)
            assert await pg.is_visible('#gate'), '게이트가 안 보임'
            await pg.fill('#gcode','T1'*5); await pg.click('#gbtn'); await pg.wait_for_timeout(1800)
            assert not await pg.is_visible('#gate'), '코드 넣어도 안 열림'
            await pg.click('#auto'); await pg.wait_for_timeout(200)
            for ci in range(len(BOXES)):
                st['i']=ci; LO,HI,PX=BOXES[ci]
                for tf in ('1m','3m','5m','15m','1h','4h','1d'):
                    await pg.click(f'[data-tf="{tf}"]'); await pg.wait_for_timeout(380)
                    await pg.fill('#f-hi',str(HI)); await pg.fill('#f-lo',str(LO))
                    await pg.fill('#f-acc','3000'); await pg.fill('#f-seed','100')
                    for mode in ('range','break'):
                        await pg.click(f'[data-mode="{mode}"]'); await pg.wait_for_timeout(170)
                        for lset in ('swing','scalp'):
                            await pg.click(f'[data-lset="{lset}"]'); await pg.wait_for_timeout(140)
                            combos+=1
                            overlaps += await pg.evaluate(OVER)
                            if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
            # 둘 다 보기
            await pg.click('[data-only="0"]'); await pg.wait_for_timeout(400)
            both = (await pg.is_visible('#su-l')) and (await pg.is_visible('#su-s'))
            await pg.click('[data-only="1"]'); await pg.wait_for_timeout(400)
            one = (await pg.is_visible('#su-l')) != (await pg.is_visible('#su-s'))
            # 코인 전환
            await pg.click('[data-coin="ETH"]'); await pg.wait_for_timeout(900)
            eth = (await pg.inner_text('#chtitle'))
            await pg.click('[data-coin="BTC"]'); await pg.wait_for_timeout(700)
            print(f'[{vw}px] 둘다보기 {both} · 한쪽만 {one} · 이더전환 "{eth}" · 시장상태 {await pg.is_visible("#su-mk")}'
                  f' · 시장읽기 {await pg.is_visible("#brief") or await pg.is_visible(".side.l .pnl")}')
            await ctx.close()
        # 관리자
        ctx=await b.new_context(viewport={'width':430,'height':900})
        pg=await ctx.new_page(); pg.on('pageerror',lambda e:errs.append('admin PAGEERROR: '+str(e)))
        await pg.route('**supabase.co/**',lambda rt: asyncio.ensure_future(
            rt.fulfill(status=200,content_type='application/json',body='{"access_token":"T","refresh_token":"R"}')))
        await pg.goto(f'http://127.0.0.1:{PORT}/admin.html'); await pg.wait_for_timeout(900)
        print(f'[관리자] 주소 {pg.url.split("/")[-1] or "/admin/"} · 제목 "{await pg.title()}"'
              f' · 넘침 {await pg.evaluate("document.documentElement.scrollWidth>window.innerWidth")}')
        await ctx.close(); await b.close()
    srv.shutdown()
    print(f'\n조합 {combos}가지 · 라벨 겹침 {overlaps}건 · 가로 넘침 {over_w}건')
    print('404/500:', sorted(set(bad404)) or '없음')
    print('오류:', errs if errs else '없음')
asyncio.run(main())
