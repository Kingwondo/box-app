#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KING'S BOX 회원앱·관리자앱 자동 점검.

로컬에 저장소를 띄우고, 거래소·Supabase·TradingView 응답을 가짜로 바꾼 뒤
화면폭 3종 x 박스 3종 x 분봉 7종 x 역추세/추세 x 스윙/단타를 전부 돌린다.
자바스크립트 오류, 차트 라벨 겹침, 가로 넘침을 세어서 보고한다. 눈으로 보고 넘기지 않는다.

필요한 것:  pip install playwright && playwright install chromium
사용법:     python3 tools/qa.py        (저장소 루트에서)
            QA_FAST=1 python3 tools/qa.py   (PC 폭 하나·배율 둘만, 빠른 확인)
            QA_VW=390, QA_PORT=8792     (폭 하나만 · 나란히 돌릴 때 포트를 다르게)
            QA_PART=0/2, 1/2          (상자를 몇 조각으로 나눠 동시에)
            QA_SHOW=wv,pat,fib,ob,fvg,vp,vw,ma,rsi   (차트 보기 목록을 켠 채로)
            QA_CHROME=/경로/chromium        (playwright 기본 브라우저가 없을 때)

라벨 겹침은 index.html 의 flushLab() 이 window.__LBL 에 남기는 좌표로 센다.
그 변수를 지우면 이 점검도 같이 못 쓰게 된다.

일치 점검: 조합마다 index.html 의 window.__CONS() 를 불러, 킹의 추천 배너·판정 상자·롱/숏 카드·
차트 라벨·단타 상자·거래량 급등 칸이 같은 방향·같은 진입 여부·같은 측정 수치·같은 손절가를
말하는지 센다. 레버리지 20/50/100 x 교차/격리, 박스 자동/직접 입력도 돈다.
하나라도 엇갈리면 끝에 "일치 점검 실패"를 찍고 종료 코드 1로 끝난다.
"""

import os, asyncio, json, random, time, http.server, socketserver, threading, functools, urllib.request
from playwright.async_api import async_playwright
QK,QN=map(int,os.environ.get('QA_PART','0/1').split('/'))  # 상자를 나눠 동시에 돌리기
PORT=int(os.environ.get('QA_PORT','8791'))
h=functools.partial(http.server.SimpleHTTPRequestHandler, directory='.')
class Q(socketserver.TCPServer): allow_reuse_address=True
srv=Q(("127.0.0.1",PORT),h); threading.Thread(target=srv.serve_forever,daemon=True).start()
# (하단, 상단, 현재가, 마지막 마감봉 종가 강제, 그 봉 거래량 배수) — 진입 자리·돌파·약한 돌파·박스 밖이 다 나오게
BOXES=[(50368.0,52748.0,50700.0,None,None),(51302.0,57610.0,50560.0,None,None),(60100.0,60900.0,60500.0,None,None),
       (50000.0,52000.0,50150.0,None,None),                 # 역추세 롱 1차 도달
       (50000.0,52000.0,51850.0,None,None),                 # 역추세 숏 1차 도달
       (50000.0,52000.0,52050.0,52100.0,4.0),               # 상단 돌파 + 거래량 강함 + 되돌림 구간
       (50000.0,52000.0,49960.0,49900.0,0.6),               # 하단 돌파 + 거래량 약함
       (50000.0,52000.0,49800.0,None,None)]                 # 박스 밖(하단 아래, 손절선 위)
def klines(LO,HI,PX,seed,FC=None,FV=None):
    out=[];t=int(time.time()*1000)-400*900000;random.seed(seed)
    for i in range(400):
        c=LO+(HI-LO)*(0.5+0.4*random.uniform(-1,1)); o=c*(1+random.uniform(-.0015,.0015))
        out.append([t+i*900000,f"{o:.1f}",f"{max(o,c)*1.0015:.1f}",f"{min(o,c)*0.9985:.1f}",f"{c:.1f}",
                    f"{random.uniform(300,600):.1f}",0,"0",0,"0","0","0"])
    if seed%2: # 절반은 예전처럼 박스 밖으로도 자주 나가는 봉
        for r in out[:-2]:
            c=LO+(HI-LO)*(0.5+0.55*random.uniform(-1,1)); r[4]=f"{c:.1f}"; r[2]=f"{max(float(r[1]),c)*1.0015:.1f}"; r[3]=f"{min(float(r[1]),c)*0.9985:.1f}"
    if FC is not None:
        out[-2][4]=f"{FC:.1f}"; out[-2][2]=f"{max(float(out[-2][1]),FC)*1.001:.1f}"; out[-2][3]=f"{min(float(out[-2][1]),FC)*0.999:.1f}"
        out[-2][5]=f"{450*FV:.1f}"
    out[-1][4]=f"{PX:.1f}"; out[-1][2]=f"{max(float(out[-1][1]),PX)*1.0005:.1f}"; out[-1][3]=f"{min(float(out[-1][1]),PX)*0.9995:.1f}"
    return out
OI=[{"sumOpenInterest":f"{80000+i*90:.2f}"} for i in range(25)]
LS=[{"longAccount":"0.62","shortAccount":"0.38"}]
PI={"lastFundingRate":"0.00042","nextFundingTime":int(time.time()*1000)+3*3600*1000}
OVER="""(()=>{var L=window.__LBL||[];var bad=[];
for(var i=0;i<L.length;i++)for(var j=i+1;j<L.length;j++){var a=L[i],b=L[j];
 if(!(a.x+a.w+1<b.x||b.x+b.w+1<a.x) && Math.abs(a.y-b.y)<13) bad.push([i,j]);}
return bad.length;})()"""
async def main():
    errs=[]; combos=0; overlaps=0; over_w=0; bad404=[]; incons=[]; states={}
    async with async_playwright() as pw:
        b=await pw.chromium.launch(**({'executable_path':os.environ['QA_CHROME']} if os.environ.get('QA_CHROME') else {}))
        VWS=((1700,1100),) if os.environ.get('QA_FAST') else ((390,900),(820,1200),(1700,1100))
        if os.environ.get('QA_VW'): VWS=[v for v in VWS if str(v[0])==os.environ['QA_VW']]   # 폭 하나만 (QA_PORT 를 다르게 주면 나란히 돌릴 수 있다)
        for vw,vh in VWS:
            ctx=await b.new_context(viewport={'width':vw,'height':vh})
            pg=await ctx.new_page()
            pg.on('pageerror',lambda e:errs.append(f'{vw}px PAGEERROR: {e}'))
            pg.on('response',lambda r: bad404.append(f'{r.status} {r.url.split("/")[-1]}')
                  if r.status>=400 and '127.0.0.1' in r.url else None)
            st={'i':0}
            async def route(rt):
                u=rt.request.url; LO,HI,PX,FC,FV=BOXES[st['i']]
                if 'premiumIndex' in u: body=PI
                elif 'openInterestHist' in u: body=OI
                elif 'globalLongShortAccountRatio' in u: body=LS
                elif 'ticker/price' in u: body={'price':f'{PX:.1f}'}
                else: body=klines(LO,HI,PX,st['i']+1,FC,FV)
                await rt.fulfill(status=200,content_type='application/json',body=json.dumps(body))
            await pg.route('**binance.com/**',route)
            await pg.route('**supabase.co/**',lambda rt: asyncio.ensure_future(
                rt.fulfill(status=200,content_type='application/json',body='{"ok":true}')))
            await pg.route('**tradingview.com/**',lambda rt: asyncio.ensure_future(
                rt.fulfill(status=200,content_type='application/javascript',body='/*x*/')))
            await pg.add_init_script("window.WebSocket=function(u){this.url=u;};"
                                     "window.WebSocket.prototype.close=function(){};"
                                     f"try{{if(!localStorage.getItem('bx_tour2'))localStorage.setItem('bx_tour2','1');localStorage.setItem('bx_vw','{os.environ.get('QA_SHOW','')}');localStorage.setItem('bx_ixk',JSON.stringify(Object.fromEntries('wv tri pat fib ob fvg vp vw ma bb rsi'.split(' ').map(k=>[k,false]))))}}catch(e){{}}")   # 지표 알림 배너는 가짜 봉마다 떠서 단추를 가리므로 끈다
            await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(600)
            assert await pg.is_visible('#gate'), '게이트가 안 보임'
            await pg.fill('#gcode','T1'*5); await pg.click('#gbtn'); await pg.wait_for_timeout(1800)
            assert not await pg.is_visible('#gate'), '코드 넣어도 안 열림'
            if await pg.is_visible('#setb-t'): await pg.click('#setb-t')   # 휴대폰에서는 설정 칸이 접혀 있다
            await pg.click('#auto'); await pg.wait_for_timeout(200)
            # 레버리지·마진: 휴대폰 폭은 기본(교차 50배)만, PC 폭은 20/100배·격리까지
            levs=[(50,'cross')] if vw<1000 else [(50,'cross'),(20,'cross'),(100,'iso'),(50,'iso')]
            if os.environ.get('QA_FAST'): levs=[(50,'cross'),(100,'iso')]
            for lev,mm in levs:
              await pg.click(f'[data-lev="{lev}"]'); await pg.click(f'[data-mm="{mm}"]'); await pg.wait_for_timeout(120)
              for ci in range(len(BOXES)):
                if ci%QN!=QK: continue
                st['i']=ci; LO,HI,PX,FC,FV=BOXES[ci]
                for tf in ('1m','3m','5m','15m','30m','1h','4h','1d'):
                    await pg.click(f'[data-tf="{tf}"]'); await pg.wait_for_timeout(380)
                    await pg.fill('#f-hi',str(HI)); await pg.fill('#f-lo',str(LO))
                    sd=('','') if ci%4==2 else ('3000','100' if ci%3 else '20')   # ci%4==2: 시드를 안 넣은 회원(Free 기본)
                    await pg.fill('#f-acc',sd[0]); await pg.fill('#f-seed',sd[1])
                    await pg.wait_for_timeout(3100 if tf=='1m' else 0)  # 현재가(3초마다)가 새 상자 값으로 들어오게
                    for mode in ('range','break'):
                        await pg.click(f'[data-mode="{mode}"]'); await pg.wait_for_timeout(170)
                        for lset in ('swing','scalp'):
                            await pg.click(f'[data-lset="{lset}"]'); await pg.wait_for_timeout(140)
                            combos+=1
                            overlaps += await pg.evaluate(OVER)
                            if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
                            r=await pg.evaluate('window.__CONS()')
                            k=r['st']+('·진입' if r['go'] else ''); states[k]=states.get(k,0)+1
                            for x in r['bad']: incons.append(f'{vw}px {lev}배{mm} 상자{ci} {tf} {mode} {lset}: {x}')
            await pg.click('[data-lev="50"]'); await pg.click('[data-mm="cross"]')
            # 박스 자동 찾기로도 한 바퀴 (카드 박스 = 추천 박스인지)
            await pg.click('#auto'); await pg.wait_for_timeout(200)
            for tf in ('3m','15m','1h','4h'):
                await pg.click(f'[data-tf="{tf}"]'); await pg.wait_for_timeout(450)
                for mode in ('range','break'):
                    await pg.click(f'[data-mode="{mode}"]'); await pg.wait_for_timeout(170)
                    for lset in ('swing','scalp'):
                        await pg.click(f'[data-lset="{lset}"]'); await pg.wait_for_timeout(140)
                        combos+=1; r=await pg.evaluate('window.__CONS()')
                        for x in r['bad']: incons.append(f'{vw}px 자동박스 {tf} {mode} {lset}: {x}')
            await pg.click('#auto'); await pg.wait_for_timeout(200)
            # 추천 고정(진행 중·끝) — 서버 kb_reco 응답을 흉내 내고, 어느 봉·방식에서도 화면이 그 추천 하나만 말하는지
            async def reco(cur,last,alts=(),done=(),eth=(None,None)):
                now=int(time.time()*1000)
                v={'BTC':{'cur':cur,'last':last,'alts':list(alts),'done':list(done)},'ETH':{'cur':eth[0],'last':eth[1]}}
                await pg.unroute('**supabase.co/**')
                await pg.route('**supabase.co/**',lambda rt: asyncio.ensure_future(rt.fulfill(status=200,content_type='application/json',
                    body=json.dumps({'v':v,'age':5,'now':now}) if 'kb_reco' in rt.request.url else '{"ok":true}')))
                await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(500)
            # y = 추천 사유 값 (종류별 문장, 흐름 반대·같은 방향, 값이 없는 옛 추천)
            WHY=dict(lo=44876.46,hi=47332.62,p=90,vr=None,h1=1,h4=None,d=3.3,wr=59)
            for ci,L,new,km,kl,y in ((3,True,False,'range','swing',WHY),(4,False,False,'ev','ev',dict(WHY,p=-13,vr=4.4,h1=-1,d=-7.7,wr=82,**{'in':dict(wv=-1,ob=-1,vw=-1,ma=1)})),
                                     (3,False,True,'break','scalp',dict(WHY,vr=1.3,h4=-1,d=0.2)),(5,True,True,'break','scalp',dict(WHY,p=108,vr=2.1,h1=None,d=None,wr=34)),(3,True,False,'range','swing',None),(4,False,True,'pb','ev',dict(WHY,lo=None,hi=None,p=None,h1=-1,vq=1,wr=65)),(3,True,True,'ev','ev',dict(WHY,p=104,vr=2.6,bl=2.6)),(3,True,False,'dp','ev',dict(WHY,lo=None,hi=None,p=None,lv=47348.2,lc=3)),(4,False,True,'tp','ev',dict(WHY,lo=None,hi=None,p=None,h1=-1,lv=1552.1,lc=4))):
                st['i']=ci; PX=BOXES[ci][2]; g=1 if L else -1; ms=int(time.time()*1000)
                e=PX-g*(20 if new else 100)   # 단타·스윙은 지금 추천 규칙, 역추세는 바꾸기 전에 시작한 옛 추천(제한 시간·승률 칸 없음)
                cur=dict(**({'break':dict(t='15m',ls='scalp',name='15분 단타 추세',tp=e*(1+g*.003),sl=e*(1-g*.005),roi=1.2,wr=69,n=1396,mx=7200000,xr=2),
                             'ev':dict(t='1h',ls='ev',name='1시간 %s 이탈 경보 · 스윙'%('상단' if L else '하단'),tp=e*(1+g*.007),sl=e*(1-g*.007),roi=1.3,wr=58,n=5773,mx=43200000,xr=2,hd=1),
                             'pb':dict(t='15m',ls='ev',name='15분 반등 꺾임 · 스윙',tp=e*(1+g*.007),sl=e*(1-g*.007),roi=1.3,wr=58,n=5773,mx=43200000,xr=2,hd=1),
                             'dp':dict(t='15m',ls='ev',name='15분 %s · 스윙'%('눌림 반등' if L else '올림 꺾임'),tp=e*(1+g*.007),sl=e*(1-g*.007),roi=1.3,wr=58,n=5773,mx=43200000,xr=2,hd=1),
                             'tp':dict(t='15m',ls='ev',name='15분 %s 두드림 · 스윙'%('저항' if L else '지지'),tp=e*(1+g*.007),sl=e*(1-g*.007),roi=1.3,wr=58,n=5773,mx=43200000,xr=2,hd=1),
                             'range':dict(t='1h',ls=kl,name='1시간 스윙 역추세',tp=PX+g*400,sl=PX-g*600,roi=4.4,n=183)}[km]),
                    m=km,y=y,L=L,e=e,e2=round(PX-g*230,2) if ci==3 else None,at=ms-(60000 if new else 3720000),b=0,h=0,l=0,chk=0)
                if not new and km!='range': cur['un']=1          # 1시간 뒤 약익절 대기 중
                if km=='ev' and not L: cur.update(hs=1,sl=round(e*(1-g*.003),2))   # 흐름이 같은 쪽이라 손절가를 −15%로 줄이고 더 가는 중
                if km=='break' and ci==5: cur.update(bs=1,sl=round(e*(1+g*.0012),2))   # 단타: 손절가를 +6% 자리로 옮긴 뒤
                await pg.wait_for_timeout(3200)
                prev=dict(cur,L=(not L) if ci!=5 else L,r='cut' if ci==3 else 'small',x=e,at=ms-9*3600000,end=ms-8*3600000)   # 앞 추천: 반대 방향이면 이어 주는 한 줄, 같은 방향이면 없음
                await reco(cur,prev)
                await pg.click('#kvbtn'); await pg.wait_for_timeout(110)   # 카드는 킹의 추천 탭에서만 그려진다
                for q in ('#lk-pv','#k-pv'):
                    if ('끝났고' in (await pg.text_content(q)))!=(ci!=5): incons.append(f'{vw}px 이전 추천 안내 {q} 가 방향과 안 맞음 (상자{ci})')
                if ('정리' in await pg.inner_text('#lk-p'))!=bool(cur.get('xr')): incons.append(f'{vw}px 중간 정리 안내가 추천과 다름')
                for tf in ('5m','30m','1h','4h'):
                    await pg.click(f'[data-tf="{tf}"]'); await pg.wait_for_timeout(420)
                    for mode in ('range','break'):
                        await pg.click(f'[data-mode="{mode}"]'); await pg.wait_for_timeout(120)
                        for lset in ('swing','scalp'):
                            if not await pg.is_visible('#lsetgrp'): await pg.click(f'[data-mode="{mode}"]')
                            await pg.click(f'[data-lset="{lset}"]')
                            for only in ('0','1'):   # 0 = 직접 보기, 1 = 킹의 추천 탭
                                await pg.click('#kvbtn' if only=='1' else f'[data-mode="{mode}"]'); await pg.wait_for_timeout(110)
                                combos+=1; overlaps+=await pg.evaluate(OVER); r=await pg.evaluate('window.__CONS()')
                                states[r['st']]=states.get(r['st'],0)+1
                                if r['st']!=('추천new' if new else '추천run')+('' if only=='1' else '·직접'): incons.append(f'{vw}px 추천 진행 중인데 고정 화면이 아님')
                                for x in r['bad']: incons.append(f'{vw}px 진행 중({"롱" if L else "숏"}) 상자{ci} {tf} {mode} {lset} 보기{only}: {x}')
                                if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
                # 직접 보기 스윙·단타: 다른 배율·격리에서도 %가 가격과 맞고, 자리가 없으면 숫자도 없는지
                for lev,mm in ((20,'cross'),(100,'iso')):
                    await pg.click(f'[data-lev="{lev}"]'); await pg.click(f'[data-mm="{mm}"]')
                    for tf,mode,lset in (('15m','range','swing'),('1h','break','swing'),('30m','range','scalp')):
                        await pg.click(f'[data-tf="{tf}"]'); await pg.wait_for_timeout(420); await pg.click(f'[data-mode="{mode}"]'); await pg.click(f'[data-lset="{lset}"]'); await pg.wait_for_timeout(110)
                        combos+=1; overlaps+=await pg.evaluate(OVER); r=await pg.evaluate('window.__CONS()')
                        for x in r['bad']: incons.append(f'{vw}px 직접 보기 {lev}배{mm} 상자{ci} {tf} {mode} {lset}: {x}')
                await pg.click('[data-lev="50"]'); await pg.click('[data-mm="cross"]')
                # 포지션 종료: 누른 회원만 대기로 → 되돌리기 → 다시 종료 → 진행 중에 나온 새 자리(alts)로 별개 진행 → 앞 추천 결과 배너는 안 뜸
                async def xs(want,where):
                    r=await pg.evaluate('window.__CONS()'); got=await pg.evaluate("(()=>{var x=document.getElementById('hl-x');return x?x.className:''})()")
                    for x in r['bad']: incons.append(f'{vw}px 종료 {where}: {x}')
                    if got!=want: incons.append(f'{vw}px 종료 줄 {where}: "{got}" (있어야 할 것 "{want}")')
                    if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): incons.append(f'{vw}px 종료 {where}: 가로 넘침')
                await pg.click('#kvbtn'); await xs('run','진행 중'); await pg.click('#hl-x [data-x=ask]'); await xs('ask','확인')
                await pg.click('#hl-x [data-x=yes]'); await pg.wait_for_timeout(150); await xs('back','종료 뒤')
                if await pg.is_visible('#hl-k') or '직접 종료' not in await pg.inner_text('#k-lr'): incons.append(f'{vw}px 종료했는데 추천이 남음')
                await pg.click('#hl-x [data-x=back]'); await pg.wait_for_timeout(150); await xs('run','되돌린 뒤')
                await pg.click('#hl-x [data-x=ask]'); await pg.click('#hl-x [data-x=yes]')
                ms=int(time.time()*1000); alt=dict(cur,L=not L,t='30m',name='30분 다른 자리',e=PX,e2=None,tp=PX*(1-g*.007),sl=PX*(1+g*.007),at=ms+500)
                for k in ('un','bs','hs'): alt.pop(k,None)
                await reco(cur,prev,[alt]); await xs('run','새 자리')
                if '30분 다른 자리' not in await pg.inner_text('#hl-k') or '직접 종료' not in await pg.inner_text('#lk-pv'): incons.append(f'{vw}px 종료 뒤 새 자리가 안 뜸')
                z=dict(cur,r='lose',x=cur['sl'],end=int(time.time()*1000)); await reco(None,z,[alt],[z])
                if await pg.query_selector('#rb'): incons.append(f'{vw}px 종료한 추천의 결과 배너가 뜸')
                await xs('run','앞 추천이 끝난 뒤')
                za=dict(alt,r='win',x=alt['tp'],end=int(time.time()*1000)); await reco(None,z,[],[z,za])
                if not await pg.query_selector('#rb.win'): incons.append(f'{vw}px 새 자리의 결과 배너가 안 뜸')
                else: await pg.click('#rb button')
                await xs('','새 자리도 끝난 뒤'); await reco(cur,prev); await pg.evaluate("localStorage.removeItem('bx_out')"); await pg.evaluate('window.__outReset()'); await reco(cur,prev)   # 앞 결과를 먼저 치우고 되돌린다 (순서가 반대면 3초마다 도는 시세 갱신이 그 사이 앞 결과 배너를 띄운다)
                if km=='ev':   # 손절가 옮기기: 옮기기 전(흐름 같은 쪽·반대쪽)과 +25% 뒤 +10%로 올린 상태
                    for ex in (dict(hs=0,hd=1,sl=e*(1-g*.007)),dict(hs=0,hd=0,un=0,sl=e*(1-g*.007)),dict(hs=0,bs=1,sl=round(e*(1+g*.002),2)),dict(hs=1,bs=1,sl=round(e*(1+g*.002),2)),dict(hs=1,e2=None,nx2=1),dict(hs=1,bs=1,e2=None,nx2=1,sl=round(e*(1+g*.002),2))):
                        await reco(dict(cur,**ex),prev); await pg.click('#kvbtn'); await pg.wait_for_timeout(120); combos+=1
                        for x in (await pg.evaluate('window.__CONS()'))['bad']: incons.append(f'{vw}px 손절가 옮기기 {ex}: {x}')
                        if ('정리' not in await pg.inner_text('#lk-p')) or await pg.evaluate('/NaN|undefined/.test(document.getElementById("hl-k").textContent)'): incons.append(f'{vw}px 손절가 옮기기 안내 문장 {ex}')
                        if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
                for res in ('win','lose','time','small','cut'):
                    ms=int(time.time()*1000)
                    await reco(None,dict(cur,**({'small':dict(bs=1,hs=0),'cut':dict(hs=0)}.get(res,{}) if km=='ev' else {}),r=res,x={'win':cur['tp'],'small':e*(1+g*.0012),'cut':e*(1-g*.0006)}.get(res,cur['sl']),end=ms-5000,at=ms-{'win':1,'lose':2,'time':3,'small':4,'cut':5}[res]*3600000))
                    shown=await pg.evaluate("(()=>{var r=document.getElementById('rb');if(!r)return '';var b=r.getBoundingClientRect(),t=r.querySelector('.rb-tx').getBoundingClientRect();return r.className+(/small|cut/.test(r.className)&&!/정리했습니다\\. 규칙에/.test(r.querySelector('.rb-y').textContent)?'!설명':'')+(/NaN|undefined/.test(r.textContent)?'!값':'')+(window.__CONS().bad.some(x=>/배너/.test(x))?'!결과%':'')+(b.left<0||b.right>innerWidth||t.top<b.top-1||t.bottom>b.bottom+1?'!넘침':'')})()")
                    if shown!={'time':'','small':'lose even small','cut':'lose cut'}.get(res,res): incons.append(f'{vw}px 결과 배너 {res}: "{shown}"')
                    if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
                    if await pg.is_visible('#k-run') or await pg.is_visible('#hl-k'): incons.append(f'{vw}px 끝났는데 진행 중 칸이 남음')
                    d=await pg.inner_text('#k-le') if await pg.is_visible('#k-ltr') and await pg.is_visible('#k-ler') else ''   # 직전 추천 시작·종료 시각
                    if not d.endswith('· %s 만에'%{'win':'1시간','lose':'2시간','time':'3시간','small':'4시간','cut':'5시간'}[res]): incons.append(f'{vw}px 직전 추천 시각 {res}: "{d}"')
                    if await pg.query_selector('#rb'): await pg.click('#rb button')
                    for tab in ('[data-mode="range"]','[data-mode="break"]','#kvbtn'):   # 추천 대기 중 탭 셋
                        await pg.click(tab); await pg.wait_for_timeout(110); combos+=1; overlaps+=await pg.evaluate(OVER); r=await pg.evaluate('window.__CONS()')
                        states[r['st']]=states.get(r['st'],0)+1
                        for x in r['bad']: incons.append(f'{vw}px 대기({res}) {tab}: {x}')
                    if await pg.query_selector('#rb'): await pg.click('#rb button')
                    if await pg.query_selector('#rb'): incons.append(f'{vw}px 배너가 안 닫힘')
            # 다른 코인 소식: 비트를 보는 동안 이더의 결과·새 자리. 비트 추천이 진행 중이면 새 자리는 안 띄운다
            async def oth(want,name):
                await pg.wait_for_timeout(300)
                got=await pg.evaluate("(()=>{var e=document.getElementById('oth');return e.hidden?'':document.getElementById('oth-b').textContent})()")
                if got!=want: incons.append(f'{vw}px 다른 코인 소식 {name}: "{got}"')
                for x in (await pg.evaluate('window.__CONS()'))['bad']: incons.append(f'{vw}px 다른 코인 소식 {name}: {x}')
                if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): incons.append(f'{vw}px 다른 코인 소식 {name}: 가로 넘침')
                if got: await pg.click('#oth-x')
            idle=dict(cur,r='time',x=e,end=int(time.time()*1000)-9*3600000)
            for i,res in enumerate(('win','small','cut','lose','time')):
                ms=int(time.time()*1000)
                z=dict(cur,e2=None if i%2 else round(PX*(1-g*.003),2),h2=1,r=res,x={'win':cur['tp'],'lose':cur['sl']}.get(res,e),at=ms-3600000,end=ms-60000+i*5000)
                await reco(None if i%2 else cur,idle,eth=(None,z))
                await oth({'win':'이더리움은 수익 도달!','small':'이더리움 추천은 약익절로 정리','cut':'이더리움 추천은 약손절로 정리','lose':'이더리움 추천은 손절가 도달','time':''}[res],res)
                await reco(None if i%2 else cur,idle,eth=(None,z)); await oth('',res+' 두 번째')
            ms=int(time.time()*1000); n=dict(cur,e=PX,at=ms-60000)
            await reco(dict(cur,at=ms-3600000),idle,eth=(n,None)); await oth('','새 자리(비트 진행 중)')
            await reco(None,idle,eth=(dict(n,e=PX*1.01),None)); await oth('','새 자리(이미 벗어남)')
            n=dict(n,at=ms-50000); await reco(None,idle,eth=(n,None)); await oth('이더리움은 현재 자리 발생!','새 자리')
            await reco(None,idle,eth=(n,None)); await oth('','새 자리 두 번째')
            # 서버가 멈추면(응답 없음) 예전 방식으로 돌아오는지
            await pg.unroute('**supabase.co/**')
            await pg.route('**supabase.co/**',lambda rt: asyncio.ensure_future(rt.fulfill(status=200,content_type='application/json',body='{"ok":true}')))
            await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(500)
            r=await pg.evaluate('window.__CONS()')
            if await pg.is_visible('#kvbtn') or not await pg.is_visible('#onlygrp'): incons.append(f'{vw}px 서버 없는데 예전 화면이 아님')
            for x in r['bad']: incons.append(f'{vw}px 서버 없음: {x}')
            # 처음 둘러보기·사용법: 짚을 칸이 모두 있고, 테두리와 설명이 화면 안에서 서로 안 겹치는지
            await pg.evaluate('window.__GUIDE.start()'); await pg.wait_for_timeout(200)
            miss=await pg.evaluate('window.__GUIDE.miss()')
            if miss: incons.append(f'{vw}px 둘러보기가 짚을 칸이 없음: {miss}')
            for i in range(20):
                nx=pg.locator('#tr .tr-f .m')
                if not await nx.count() or (await nx.inner_text()) in ('마치기','받을 소식 고르기'): break
                await nx.click(); await pg.wait_for_timeout(900)
                x=await pg.evaluate("(()=>{var c=document.getElementById('tr-c').getBoundingClientRect(),r=document.getElementById('tr-r').getBoundingClientRect(),t=document.getElementById('tr-t').textContent;return (c.top<0||c.bottom>innerHeight||c.left<0||c.right>innerWidth?t+' 화면 밖 ':'')+(r.height<20||r.bottom<20||r.top>innerHeight-20?t+' 테두리 안 보임 ':'')+(r.height+c.height+40<innerHeight&&r.top<c.bottom-2&&c.top<r.bottom-2&&r.left<c.right-2&&c.left<r.right-2?t+' 겹침':'')})()")
                if x: incons.append(f'{vw}px 둘러보기 {x}')
            if i<11: incons.append(f'{vw}px 둘러보기가 {i}단계에서 끝남')
            await pg.keyboard.press('Escape'); await pg.wait_for_timeout(200)
            if await pg.evaluate("!document.getElementById('vwp').hidden||!document.getElementById('pushsheet').hidden||document.getElementById('gd').open"): incons.append(f'{vw}px 튜토리얼을 닫았는데 창이 남음')
            await pg.click('#gdb'); await pg.wait_for_timeout(300)
            if await pg.evaluate("(()=>{var b=document.getElementById('gd-b');return b.children.length<5||b.querySelectorAll('.gi').length<10||[].some.call(b.querySelectorAll('.gi'),function(d){d.open=true;return !d.querySelector('svg path')||d.scrollWidth>d.clientWidth})||b.scrollWidth>b.clientWidth||/NaN|undefined/.test(b.textContent)})()"): incons.append(f'{vw}px 사용법 창이 비었거나 넘침')
            await pg.click('#gd-x')
            # 둘 다 보기
            await pg.click('[data-only="0"]'); await pg.wait_for_timeout(400)
            both = (await pg.is_visible('#su-l')) and (await pg.is_visible('#su-s'))
            await pg.click('[data-only="1"]'); await pg.wait_for_timeout(400)
            one = (await pg.is_visible('#su-l')) != (await pg.is_visible('#su-s'))
            # 선 긋기 9가지 + 확대 양 끝: 선이 저장되고, 라벨·판정·가로 폭이 그대로인지
            await pg.click('#dwb'); await pg.wait_for_timeout(300)
            for i,k in enumerate(('tr','ray','inf','ext','ang','h','hr','v','x')):
                await pg.click(f'[data-dw="{k}"]'); await pg.evaluate("document.querySelector('#cv').scrollIntoView({block:'center'})")
                bx=await (await pg.query_selector('#cv')).bounding_box(); pt=lambda u,v:(bx['x']+bx['width']*u,bx['y']+bx['height']*v)
                await pg.mouse.click(*pt(.08+i*.03,.75-i*.05))
                if i<5: await pg.mouse.move(*pt(.4+i*.05,.3+i*.04)); await pg.mouse.click(*pt(.4+i*.05,.3+i*.04))
                await pg.wait_for_timeout(80)
            nd=await pg.evaluate("(JSON.parse(localStorage.getItem('bx_dw')||'{}').BTC||[]).length")
            if nd!=9: incons.append(f'{vw}px 선 긋기 9가지 중 {nd}개만 저장됨')
            for z,want in (('#zin','최근 8봉'),('#zout','봉 보는 중')):
                for _ in range(12):
                    if not await pg.is_disabled(z): await pg.click(z)
                await pg.wait_for_timeout(300); combos+=1; overlaps+=await pg.evaluate(OVER)
                if want not in await pg.inner_text('#cmeta'): incons.append(f'{vw}px 확대 끝({z}): '+await pg.inner_text('#cmeta'))
                if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
                for x in (await pg.evaluate('window.__CONS()'))['bad']: incons.append(f'{vw}px 선·확대({z}): {x}')
            await pg.click('#dwc'); await pg.click('#dwb'); await pg.wait_for_timeout(100)
            # 내 평단: 줄이 생기고, 코인별로 따로 남고, 멀면 이름표만, 엉뚱한 값은 안 그리고, 지우면 사라지는지
            avl="(window.__LBLT||[]).filter(t=>t.indexOf('내 평단')===0).join('|')"
            now=await pg.evaluate("parseFloat(document.getElementById('lp').textContent.replace(/,/g,''))")
            for mul,want in ((1.001,'내 평단 '),(1.3,'화면 위쪽'),(.7,'화면 아래쪽'),(.03,'')):
                await pg.fill('#f-av',f'{now*mul:.1f}'); await pg.press('#f-av','Enter'); await pg.wait_for_timeout(120)
                got=await pg.evaluate(avl); combos+=1; overlaps+=await pg.evaluate(OVER)
                if (want not in got) if want else (got or not await pg.is_visible('#avm')): incons.append(f'{vw}px 내 평단 x{mul}: "{got}"')
                if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
                for x in (await pg.evaluate('window.__CONS()'))['bad']: incons.append(f'{vw}px 내 평단: {x}')
            await pg.fill('#f-av',f'{now:.1f}'); await pg.click('[data-coin="ETH"]'); await pg.wait_for_timeout(500)
            if await pg.input_value('#f-av'): incons.append(f'{vw}px 내 평단이 이더로 넘어감')
            await pg.click('[data-coin="BTC"]'); await pg.wait_for_timeout(700)
            if not await pg.input_value('#f-av'): incons.append(f'{vw}px 내 평단이 코인 전환 뒤 사라짐')
            # 평단 줄 색: 고른 색이 남고, 지표설정의 컬러 칸과 서로 안 엉키고, 처음 색으로 돌아오는지
            cs="[localStorage.getItem('bx_vc')||'',getComputedStyle(document.documentElement).getPropertyValue('--avc').trim(),document.querySelector('#vcp').offsetParent!==null].join()"
            await pg.click('#avc'); await pg.click('#vcp [data-h="#FFFFFF"]'); await pg.wait_for_timeout(120); c1=await pg.evaluate(cs)
            if await pg.evaluate('document.documentElement.scrollWidth>window.innerWidth'): over_w+=1
            await pg.click('#vwb'); await pg.click('.vwc:has(#v-fib) .vcb'); await pg.click('#vcx'); await pg.click('#vwb')
            await pg.click('#avc'); await pg.click('#vc0'); await pg.wait_for_timeout(120); c2=await pg.evaluate(cs)
            if c1!='{"av0":"#FFFFFF"},#FFFFFF,true' or c2!='{},#FF6A00,true': incons.append(f'{vw}px 평단 색: {c1} / {c2}')
            await pg.click('#avx'); await pg.wait_for_timeout(120)
            if await pg.is_visible('#vcp'): incons.append(f'{vw}px 평단을 지웠는데 색 칸이 남음')
            if await pg.evaluate(avl) or await pg.input_value('#f-av'): incons.append(f'{vw}px 내 평단이 안 지워짐')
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
    print('판정 분포:', dict(sorted(states.items())))
    print(f'일치 점검: 엇갈림 {len(incons)}건')
    for x in incons[:40]: print('  ', x)
    if incons or errs or overlaps or over_w:
        print('일치 점검 실패' if incons else '점검 실패'); raise SystemExit(1)
asyncio.run(main())
