var CACHE='kings-box-1796372197';
var SHELL=['./index.html','./manifest.webmanifest','./icon-192.png','./icon-512.png','./apple-touch-icon.png','./art.jpg','./art-sm.jpg','./admin.html','./admin.webmanifest','./admin-192.png','./admin-512.png','./admin-touch.png'];
self.addEventListener('install',function(e){
  e.waitUntil(caches.open(CACHE).then(function(c){return c.addAll(SHELL);}).then(function(){return self.skipWaiting();}));});
self.addEventListener('activate',function(e){
  e.waitUntil(caches.keys().then(function(ks){return Promise.all(ks.filter(function(k){return k!==CACHE;})
    .map(function(k){return caches.delete(k);}));}).then(function(){return self.clients.claim();}));});
self.addEventListener('fetch',function(e){
  var u=new URL(e.request.url);
  if(u.origin!==self.location.origin) return;   // 거래소 시세는 캐시하지 않음
  if(e.request.method!=='GET') return;
  e.respondWith(fetch(e.request).then(function(r){
    var c2=r.clone(); caches.open(CACHE).then(function(c){c.put(e.request,c2);}); return r;
  }).catch(function(){return caches.match(e.request).then(function(m){return m||caches.match(u.pathname.indexOf('admin')>=0?'./admin.html':'./index.html');});}));});
