var CACHE='kings-box-1798693241';
var SHELL=['./index.html','./manifest.webmanifest','./icon-192.png','./icon-512.png','./icon-maskable-512.png','./apple-touch-icon.png','./art.jpg','./art-sm.jpg'];
self.addEventListener('install',function(e){
  e.waitUntil(caches.open(CACHE).then(function(c){return c.addAll(SHELL);}).then(function(){return self.skipWaiting();}));});
self.addEventListener('activate',function(e){
  e.waitUntil(caches.keys().then(function(ks){return Promise.all(ks.filter(function(k){return k!==CACHE;})
    .map(function(k){return caches.delete(k);}));}).then(function(){return self.clients.claim();}));});
self.addEventListener('fetch',function(e){
  var u=new URL(e.request.url);
  if(u.origin!==self.location.origin) return;
  if(u.pathname.indexOf('/admin')===0) return;   // 관리자 앱은 자기 워커가 맡는다   // 거래소 시세는 캐시하지 않음
  if(e.request.method!=='GET') return;
  e.respondWith(fetch(e.request).then(function(r){
    var c2=r.clone(); caches.open(CACHE).then(function(c){c.put(e.request,c2);}); return r;
  }).catch(function(){return caches.match(e.request).then(function(m){return m||caches.match('./index.html');});}));});
// ── 킹의 추천 폰 알림 (보내는 쪽: supabase/functions/push-tick). 소리·진동은 폰 설정(벨/진동/무음)을 따른다
self.addEventListener('push',function(e){
  var d={}; try{ d=e.data?e.data.json():{}; }catch(x){ d={title:'킹스박스',body:e.data?e.data.text():''}; }
  // 켜 둔 앱이 있으면 새 글을 바로 다시 읽게 한다
  e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(function(ws){ ws.forEach(function(c){ c.postMessage({fresh:1}); }); }).catch(function(){}));
  e.waitUntil(self.registration.showNotification(d.title||'킹의 추천',{
    body:d.body||'', tag:d.tag||'kb', renotify:true, icon:'./icon-192.png', badge:'./icon-192.png',
    silent:!!d.silent, vibrate:d.silent?undefined:[250,120,250], requireInteraction:false, data:{url:d.url||'./'}
  }));
});
self.addEventListener('notificationclick',function(e){
  e.notification.close();
  var url=new URL((e.notification.data&&e.notification.data.url)||'./',self.registration.scope).href;
  var q=new URL(url).searchParams, pick=q.get('pick'), go=q.get('go');
  e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(function(ws){
    for(var i=0;i<ws.length;i++){ var w=ws[i]; if(w.url.indexOf(self.registration.scope)===0&&w.url.indexOf('/admin')<0&&'focus' in w){
      if(pick||go) w.postMessage({pick:pick,go:go}); return w.focus(); } }
    return clients.openWindow(url);
  }));
});
