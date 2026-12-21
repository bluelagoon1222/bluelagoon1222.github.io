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
var inHubFrame=false;try{inHubFrame=window.parent!==window&&!!window.parent.SJRefresh}catch(e){}
function hubSiteView(){if(KEY)return false;var a=document.getElementById('app');return !!(a&&!a.hidden)}

var CSS=
'#sjrf-b{position:fixed;z-index:2147482900;top:calc(var(--sjrf-top,5px) + env(safe-area-inset-top,0px));left:calc(var(--sjrf-left,40px) + env(safe-area-inset-left,0px));'+
 'display:inline-flex;align-items:center;justify-content:flex-start;height:30px;max-width:30px;padding:0 0 0 6px;overflow:hidden;border-radius:999px;border:1.5px solid #F37321;background:#0B2D5B;color:#fff;box-sizing:border-box;'+
 'font:800 13px/1 Pretendard,"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif;letter-spacing:-.01em;cursor:pointer;white-space:nowrap;margin:0;'+
 'box-shadow:0 3px 10px rgba(0,0,0,.25);opacity:.96;-webkit-tap-highlight-color:transparent;transition:max-width .35s ease,padding .35s ease,opacity .2s}'+
'#sjrf-b svg{flex:none;width:15px;height:15px;display:block}'+
'#sjrf-b .t{margin-left:6px;opacity:0;transition:opacity .25s}'+
'#sjrf-b:focus-visible{max-width:130px;padding:0 12px 0 6px;outline:2px solid #F37321;outline-offset:2px}#sjrf-b:focus-visible .t{opacity:1}'+
'@media (hover:hover){#sjrf-b:hover{max-width:130px;padding:0 12px 0 6px;opacity:1}#sjrf-b:hover .t{opacity:1}}'+
'#sjrf-b.spin svg{animation:sjrfSpin .7s linear infinite}@keyframes sjrfSpin{to{transform:rotate(360deg)}}'+
'@media print{#sjrf-b{display:none!important}}';

/* ▼ 사이트별 위치. 기본은 화면 오른쪽 위 모서리(top 5px, right 5px): 2026-12-21 허브 33개 페이지 PC·모바일 검사에서 거의 모두 빈자리.
     오른쪽 위에 버튼이 있는 화면만 예외. pc=561px 이상, m=560px 이하. {beside:true}=의견함 🙋 바로 오른쪽(펼쳐지면 따라 이동) */
var POS={
  'finviz-korea':{pc:{top:40,right:5}},      /* 오른쪽 위 ◐ 테마 버튼 */
  'finviz-us':{pc:{beside:true}},            /* 오른쪽 위 전일 종가·애프터·데이마켓 탭 */
  'proposal-maker':{m:{beside:true}}         /* 모바일 오른쪽 위 '설정' 버튼 */
};
var b;
function spec(){
  if(O.top!=null||O.left!=null||O.right!=null||O.beside)return O;
  var p=POS[KEY]||{};return (innerWidth<=560?p.m:p.pc)||{top:5,right:5};
}
function place(){
  if(!b)return;
  var q=spec(),top=q.top,left=q.left,right=q.right;
  if(q.beside||(left==null&&right==null)){
    var f=document.getElementById('sjfb-b'),r=f&&getComputedStyle(f).display!=='none'?f.getBoundingClientRect():null;
    if(r&&r.width){left=Math.round(r.right+5);if(top==null)top=Math.round(r.top)}
    else left=5;
  }
  b.style.setProperty('--sjrf-top',(top==null?5:top)+'px');
  if(right!=null&&!q.beside){b.style.left='auto';b.style.right='calc('+right+'px + env(safe-area-inset-right,0px))'}
  else{b.style.right='';b.style.left='';b.style.setProperty('--sjrf-left',left+'px')}
}
/* 의견함 버튼이 펼쳐질 때(깜빡임·마우스 올림) 겹치지 않게 옆으로 따라 움직임 */
var ro=null;
function watch(){if(ro||!window.ResizeObserver)return;var f=document.getElementById('sjfb-b');if(!f)return;ro=new ResizeObserver(place);ro.observe(f)}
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
  if(inHubFrame&&!KEY)return;
  if(document.getElementById('sjrf-b'))return;
  var s=document.createElement('style');s.id='sjrf-css';s.textContent=CSS;document.head.appendChild(s);
  b=document.createElement('button');b.type='button';b.id='sjrf-b';
  b.setAttribute('aria-label','새로고침: 최신 내용으로 다시 불러오기');b.title='새로고침 (최신 내용으로 다시 불러오기)';
  b.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66"/><path d="M20 4v5h-5"/></svg><span class="t">새로고침</span>';
  b.addEventListener('click',go);
  document.body.appendChild(b);
  sync();
  /* 의견함 버튼이 늦게 뜨는 경우 대비: 처음 몇 초간 위치 다시 맞춤 */
  var n=0,t=setInterval(function(){place();watch();if(++n>=15)clearInterval(t)},200);
  addEventListener('resize',place);
  if(!KEY){addEventListener('hashchange',sync);setInterval(sync,1000)}
}
/* 뒤로가기 캐시(bfcache)로 돌아왔을 때 회전 표시 해제 */
addEventListener('pageshow',function(){if(b){b.classList.remove('spin');b.disabled=false}});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
