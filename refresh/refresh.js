/* SJ Market Desk 공용 '새로고침' 버튼 (2026-12-21)
   - 모든 사이트가 /tour/tour.js·/feedback/feedback.js 를 통해 자동으로 불러옵니다(같은 origin). 직접 넣으려면:
       <script id="sjrf-js" src="/refresh/refresh.js?v=1" defer></script>
   - 화면 맨 위 오른쪽 모서리에 고정된 동그란 ↻ 버튼(마우스 올리면 '새로고침' 글자가 펼쳐짐). 사이트별 예외는 아래 POS 표.
   - 누르면 지금 보고 있는 페이지를 다시 불러와 최신 데이터를 보여 줍니다.
   - 페이지에서 직접 조정: window.SJ_RF={top:56,right:10} / {top:5,left:44} / {beside:true} / {hide:true}
   - 허브 '사이트 보기'(iframe) 안에서는 안쪽 사이트가 버튼을 그리고, 허브는 홈·가이드 화면에서만 그림(의견함과 같은 규칙). */
(function(){
'use strict';
if(window.SJRefresh)return;
window.SJRefresh={};
var O=window.SJ_RF||{};
if(O.hide)return;
var SEG=(location.pathname.split('/').filter(Boolean)[0]||''),KEY=/\.html?$/i.test(SEG)?'':SEG.toLowerCase();
var inHubFrame=false;try{inHubFrame=window.parent!==window&&/^\/(index\.html)?$/.test(window.parent.location.pathname)&&!!window.parent.document.getElementById('fr')}catch(e){}
function hubSiteView(){if(KEY)return false;var a=document.getElementById('app');return !!(a&&!a.hidden)}

var CSS=
'#sjrf-b{position:fixed;z-index:2147482900;top:calc(var(--sjrf-top,5px) + env(safe-area-inset-top,0px));left:calc(var(--sjrf-left,40px) + env(safe-area-inset-left,0px));'+
 'display:inline-flex;align-items:center;justify-content:flex-start;height:26px;max-width:26px;padding:0 0 0 5px;overflow:hidden;border-radius:999px;border:1.5px solid #F37321;background:#0B2D5B;color:#fff;box-sizing:border-box;'+
 'font:800 12px/1 Pretendard,"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif;letter-spacing:-.01em;cursor:pointer;white-space:nowrap;margin:0;'+
 'box-shadow:0 3px 10px rgba(0,0,0,.25);opacity:.96;-webkit-tap-highlight-color:transparent;transition:max-width .35s ease,padding .35s ease,opacity .2s}'+
'#sjrf-b svg{flex:none;width:13px;height:13px;display:block}'+
'#sjrf-b .t{margin-left:6px;opacity:0;transition:opacity .25s}'+
'#sjrf-b:focus-visible{max-width:130px;padding:0 11px 0 5px;outline:2px solid #F37321;outline-offset:2px}#sjrf-b:focus-visible .t{opacity:1}'+
'@media (hover:hover){#sjrf-b:hover{max-width:120px;padding:0 11px 0 5px;opacity:1}#sjrf-b:hover .t{opacity:1}}'+
'#sjrf-b.spin svg{animation:sjrfSpin .7s linear infinite}@keyframes sjrfSpin{to{transform:rotate(360deg)}}'+
'@media print{#sjrf-b{display:none!important}}';

/* ▼ 위치는 페이지마다 자동으로 고름(2026-12-21): 아래 후보를 차례로 보고, 글자·버튼·'오늘 N명' 배지·의견함 🙋 와
     겹치지 않는 첫 자리에 둠. 페이지 맨 위(스크롤 0)일 때만 다시 고르고, 스크롤 중에는 자리를 바꾸지 않음.
     후보: ① 배지 바로 왼쪽 ② 배지 바로 아래 ③ 오른쪽 위 모서리 ④ 🙋 오른쪽 ⑤ 🙋 아래 ⑥ 오른쪽 모서리 한 칸 아래 */
var b,SZ=26,pick=null;
function vw(){return document.documentElement.clientWidth||innerWidth}
function hit(R,r){return r.left<R.right-1&&r.right>R.left+1&&r.top<R.bottom-1&&r.bottom>R.top+1}
function mine(e){return e.closest&&e.closest('#sjrf-b,#sjfb-b,#sjfb,[id^="sjt"],.sjt')}
function busy(R){
  var v=badge(),f=fbBtn();
  if(v&&hit(R,v.getBoundingClientRect()))return 3;
  if(f&&hit(R,f.getBoundingClientRect()))return 3;
  if(R.left<0||R.top<0||R.right>vw())return 3;
  var W=vw(),seen=[],txt=0;
  for(var i=0;i<3;i++)for(var j=0;j<3;j++){
    var x=R.left+3+(R.right-R.left-6)*i/2,y=R.top+3+(R.bottom-R.top-6)*j/2,els=document.elementsFromPoint?document.elementsFromPoint(x,y):[];
    for(var k=0;k<els.length;k++){var e=els[k];if(seen.indexOf(e)>=0)continue;seen.push(e);
      if(e===document.body||e===document.documentElement||mine(e))continue;
      var er=e.getBoundingClientRect();
      if(e.matches('button,a,input,select,textarea,img,svg,canvas,video,label,[role=button],[onclick]')&&er.width<W*.9)return 2;
      for(var c=e.firstChild;c;c=c.nextSibling){if(c.nodeType!==3||!c.textContent.trim())continue;
        var rg=document.createRange();rg.selectNodeContents(c);var rs=rg.getClientRects();
        for(var q=0;q<rs.length;q++)if(rs[q].width>1&&hit(R,rs[q]))txt=1}
    }}
  return txt;
}
function fbBtn(){var f=document.getElementById('sjfb-b');return f&&getComputedStyle(f).display!=='none'?f:null}
function cands(){
  var W=vw(),L=[],v=badge(),f=fbBtn();
  if(v){var r=v.getBoundingClientRect();if(r.width){
    L.push({left:Math.round(r.left-6-SZ),top:Math.max(2,Math.round(r.top+r.height/2-SZ/2))});
    L.push({left:Math.round(r.right-SZ),top:Math.round(r.bottom+4)});}}
  L.push({left:W-5-SZ,top:5});
  var fr=f?f.getBoundingClientRect():{left:5,top:5,right:5-5,bottom:5};
  if(f){L.push({left:Math.round(fr.right+5),top:Math.round(fr.top),beside:1});L.push({left:Math.round(fr.left),top:Math.round(fr.bottom+5)})}
  L.push({left:W-5-SZ,top:40});
  return L;
}
function place(){
  if(!b)return;
  if(O.top!=null||O.left!=null||O.right!=null){
    b.style.setProperty('--sjrf-top',(O.top==null?5:O.top)+'px');
    if(O.right!=null){b.style.left='auto';b.style.right=O.right+'px'}else{b.style.right='';b.style.setProperty('--sjrf-left',(O.left==null?5:O.left)+'px')}
    return;
  }
  if((window.scrollY||0)<10||!pick){
    /* 빈자리가 없으면 버튼보다 글자 위에 겹치는 자리를 고름(0 빈자리 < 1 글자 < 2 버튼 < 3 배지·화면 밖) */
    var L=cands(),best=9;pick=L[0];
    for(var i=0;i<L.length;i++){var c=L[i],sc=busy({left:c.left,top:c.top,right:c.left+SZ,bottom:c.top+SZ});if(sc<best){best=sc;pick=c}if(!sc)break}
    /* 오른쪽 기준 자리는 화면 폭이 바뀌어도 따라가도록 right 로 저장 */
    pick=Object.assign({},pick,{r:vw()-pick.left-SZ});
  }
  b.style.setProperty('--sjrf-top',pick.top+'px');
  if(pick.left>vw()/2){b.style.left='auto';b.style.right=pick.r+'px'}
  else{b.style.right='';b.style.left='';b.style.setProperty('--sjrf-left',pick.left+'px')}
}
function badge(){var v=document.querySelector('.today-visits');if(!v||v.hidden||getComputedStyle(v).display==='none')return null;return v}
/* 의견함 버튼이 펼쳐질 때(깜빡임·마우스 올림) 겹치지 않게 옆으로 따라 움직임 */
var ro=null;
var rv=null;
function watch(){if(!window.ResizeObserver)return;
  var f=document.getElementById('sjfb-b');if(f&&!ro){ro=new ResizeObserver(place);ro.observe(f)}
  var v=document.querySelector('.today-visits');if(v&&!rv){rv=new ResizeObserver(place);rv.observe(v)}}
function sync(){if(!b)return;b.style.display=hubSiteView()?'none':'';place()}
/* 허브 '새로고침'과 같은 방식: 저장된 옛 화면(캐시)을 지우고 주소에 _r=시각 을 붙여 최신본을 다시 받음 */
function go(){
  b.classList.add('spin');b.disabled=true;
  var done=false,t=setTimeout(nav,2500);
  function nav(){if(done)return;done=true;clearTimeout(t);
    try{var u=new URL(location.href);u.searchParams.set('_r',Date.now());location.replace(u.toString())}catch(e){location.reload()}}
  (async function(){try{
    if('caches' in window){var ks=await caches.keys();await Promise.all(ks.map(function(k){return caches.delete(k)}))}
    if(navigator.serviceWorker&&navigator.serviceWorker.getRegistrations){var rs=await navigator.serviceWorker.getRegistrations();await Promise.all(rs.map(function(r){return r.update().catch(function(){})}))}
  }catch(e){}nav()})();
}
/* 새로고침 뒤 주소창에서 _r 꼬리표 지우기 */
try{var U=new URL(location.href);if(U.searchParams.has('_r')){U.searchParams.delete('_r');history.replaceState(history.state,'',U.pathname+U.search+U.hash)}}catch(e){}
function init(){
  /* 허브 '사이트 보기' 안에서는 허브 위쪽 막대의 ↻ 하나만 씀 */
  if(inHubFrame)return;
  if(document.getElementById('sjrf-b'))return;
  /* 자체 새로고침 버튼이 있는 페이지(허브 홈 #hardRefresh)는 중복이라 그리지 않음 */
  if(document.getElementById('hardRefresh'))return;
  var s=document.createElement('style');s.id='sjrf-css';s.textContent=CSS;document.head.appendChild(s);
  b=document.createElement('button');b.type='button';b.id='sjrf-b';
  b.setAttribute('aria-label','새로고침: 최신 내용으로 다시 불러오기');b.title='새로고침 (최신 내용으로 다시 불러오기)';
  b.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/></svg><span class="t">새로고침</span>';
  b.addEventListener('click',go);
  document.body.appendChild(b);
  sync();
  /* 의견함 버튼이 늦게 뜨는 경우 대비: 처음 몇 초간 위치 다시 맞춤 */
  var n=0,t=setInterval(function(){place();watch();if(++n>=40)clearInterval(t)},200);
  addEventListener('resize',function(){pick=null;place()});
  if(!KEY){addEventListener('hashchange',sync);setInterval(sync,1000)}
}
/* 뒤로가기 캐시(bfcache)로 돌아왔을 때 회전 표시 해제 */
addEventListener('pageshow',function(){if(b){b.classList.remove('spin');b.disabled=false}});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
