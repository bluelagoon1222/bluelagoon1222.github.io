/* SJ Market Desk 공용 '새로고침' 버튼 (2026-12-21)
   - 모든 사이트가 /tour/tour.js·/feedback/feedback.js 를 통해 자동으로 불러옵니다(같은 origin). 직접 넣으려면:
       <script id="sjrf-js" src="/refresh/refresh.js?v=1" defer></script>
   - 맨 위에 고정된 동그란 ↻ 버튼(마우스 올리면 '새로고침' 글자가 펼쳐짐). 의견함 🙋·'오늘 N명'과 한 줄로 묶어 빈자리에 자동 배치.
   - 누르면 지금 보고 있는 페이지를 다시 불러와 최신 데이터를 보여 줍니다.
   - 🏠 단추(2026-12-29): 단독 주소로 연 페이지에서 허브(모든 페이지 목록)로 갑니다. 페이지 위쪽에 허브 링크가 이미 보이면 그리지 않습니다.
   - 페이지에서 직접 조정: window.SJ_RF={top:56,right:10} / {top:5,left:44} / {hide:true}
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
'#sjrf-b,#sjrf-h{position:fixed;z-index:2147482900;top:calc(var(--sjrf-top,5px) + env(safe-area-inset-top,0px));left:calc(var(--sjrf-left,40px) + env(safe-area-inset-left,0px));'+
 'display:inline-flex;align-items:center;justify-content:flex-start;height:26px;max-width:26px;padding:0 0 0 5px;overflow:hidden;border-radius:999px;border:1.5px solid #F37321;background:#0B2D5B;color:#fff;box-sizing:border-box;'+
 'font:800 12px/1 Pretendard,"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif;letter-spacing:-.01em;cursor:pointer;white-space:nowrap;margin:0;text-decoration:none;'+
 'box-shadow:0 3px 10px rgba(0,0,0,.25);opacity:.96;-webkit-tap-highlight-color:transparent;transition:max-width .35s ease,padding .35s ease,opacity .2s}'+
'#sjrf-h{left:calc(72px + env(safe-area-inset-left,0px))}'+
'#sjrf-b svg,#sjrf-h svg{flex:none;width:13px;height:13px;display:block}'+
'#sjrf-b .t,#sjrf-h .t{margin-left:6px;opacity:0;transition:opacity .25s}'+
'#sjrf-b:focus-visible,#sjrf-h:focus-visible{max-width:130px;padding:0 11px 0 5px;outline:2px solid #F37321;outline-offset:2px}#sjrf-b:focus-visible .t,#sjrf-h:focus-visible .t{opacity:1}'+
'@media (hover:hover){#sjrf-b:hover,#sjrf-h:hover{max-width:120px;padding:0 11px 0 5px;opacity:1}#sjrf-b:hover .t,#sjrf-h:hover .t{opacity:1}}'+
'#sjrf-b.spin svg{animation:sjrfSpin .7s linear infinite}@keyframes sjrfSpin{to{transform:rotate(360deg)}}'+
'@media print{#sjrf-b,#sjrf-h{display:none!important}}';

/* ▼ 맨 위 작은 버튼 묶음 자동 배치 (2026-12-21)
     [🏠 허브 홈][🙋 의견함][↻ 새로고침][오늘 N명] 을 한 줄 묶음으로 보고, 페이지 글자·버튼과 겹치지 않는 자리를 골라 둠.
     후보: 오른쪽 위(5px) → 오른쪽 한 줄 아래(38px) → 두 줄 아래(72px).
     빈자리가 없으면 페이지 맨 위에 36px 빈 줄을 만들어 그 줄에 둠.
     페이지 맨 위(스크롤 0)일 때만 다시 고르고, 스크롤 중에는 자리를 바꾸지 않음.
     '오늘 N명' 배지가 머리글 안에 놓인 사이트(position:static, 예: 한국 히트맵)는 배지를 그대로 두고 장애물로 봄. */
var b,hb=null,SZ=26,GAP=6,pick=null,t0=Date.now();
function vw(){return document.documentElement.clientWidth||innerWidth}
function hit(R,r){return r.left<R.right-1&&r.right>R.left+1&&r.top<R.bottom-1&&r.bottom>R.top+1}
function badge(){var v=document.querySelector('.today-visits');if(!v||v.hidden||getComputedStyle(v).display==='none')return null;return v}
function fbBtn(){var f=document.getElementById('sjfb-b');return f&&getComputedStyle(f).display!=='none'?f:null}
function floatBadge(v){return v&&getComputedStyle(v).position==='fixed'}
function mine(e,own){if(!e.closest)return false;if(e.closest('#sjrf-b,#sjrf-h,#sjfb-b,#sjfb,[id^="sjt"]:not(#sjt-btn),.sjt'))return true;for(var i=0;i<own.length;i++)if(own[i]&&own[i].contains(e))return true;return false}
function busy(R,own){
  if(R.left<0||R.top<0||R.right>vw()+1)return 3;
  var W=vw(),seen=[],txt=0;
  for(var o=0;o<own.length;o++){var x0=own[o];if(x0&&x0.classList&&x0.classList.contains('today-visits')&&!floatBadge(x0)&&hit(R,x0.getBoundingClientRect()))return 2}
  for(var i=0;i<4;i++)for(var j=0;j<3;j++){
    var x=R.left+2+(R.right-R.left-4)*i/3,y=R.top+2+(R.bottom-R.top-4)*j/2,els=document.elementsFromPoint?document.elementsFromPoint(x,y):[];
    for(var k=0;k<els.length;k++){var e=els[k];if(seen.indexOf(e)>=0)continue;seen.push(e);
      if(e===document.body||e===document.documentElement||mine(e,own))continue;
      var er=e.getBoundingClientRect();
      if(e.matches('button,a,input,select,textarea,img,svg,canvas,video,label,[role=button],[onclick]')&&er.width<W*.9)return 2;
      for(var c=e.firstChild;c;c=c.nextSibling){if(c.nodeType!==3||!c.textContent.trim())continue;
        var rg=document.createRange();rg.selectNodeContents(c);var rs=rg.getClientRects();
        for(var q=0;q<rs.length;q++)if(rs[q].width>1&&hit(R,rs[q]))txt=1}
    }}
  return txt;
}
function layout(){
  if(!inHubFrame&&(!b||b.style.display==='none'))return;
  if(b&&(O.top!=null||O.left!=null||O.right!=null)){
    b.style.top=(O.top==null?5:O.top)+'px';
    if(O.right!=null){b.style.left='auto';b.style.right=O.right+'px'}else{b.style.right='auto';b.style.left=(O.left==null?5:O.left)+'px'}
    if(hb){hb.style.top=b.style.top;if(O.right!=null){hb.style.left='auto';hb.style.right=(O.right+SZ+GAP)+'px'}else{hb.style.right='auto';hb.style.left=((O.left==null?5:O.left)+SZ+GAP)+'px'}}
    return;
  }
  if((window.scrollY||0)>=10){if(pick)apply(pick);return}
  /* 화면에 아직 안 그려졌거나(허브가 사이트를 불러오는 중) 너무 좁으면 고르지 않고 다음 차례에 다시 */
  try{if(vw()<200||!document.elementsFromPoint(vw()/2,5).length)return}catch(e){return}
  var f=inHubFrame?null:fbBtn(),v=badge(),fv=floatBadge(v)?v:null,W=vw();
  var items=[];if(hb)items.push({el:hb,w:SZ});if(f)items.push({el:f,w:SZ});if(b)items.push({el:b,w:SZ});
  if(fv)fv.style.removeProperty('visibility');
  if(!items.length&&!fv)return;if(fv)items.push({el:fv,w:Math.ceil(fv.getBoundingClientRect().width)});
  var T=items.reduce(function(s,x){return s+x.w},0)+GAP*(items.length-1),own=[hb,f,b,v];
  var C=[{x:W-8-T,y:5},{x:W-8-T,y:38},{x:W-8-T,y:72}],best=9,bp=null;
  for(var i=0;i<C.length;i++){var sc=0,x=C[i].x;
    for(var k=0;k<items.length;k++){var it=items[k];var r={left:x,top:C[i].y,right:x+it.w,bottom:C[i].y+SZ};sc=Math.max(sc,busy(r,own));x+=it.w+GAP}
    if(sc<best){best=sc;bp=C[i]}if(!sc)break}
  /* 빈자리가 하나도 없으면 페이지 맨 위에 36px 빈 줄을 만들고 그 줄 오른쪽에 묶음을 둠(제목·버튼을 가리지 않게) */
  if(best>0){pad();bp={x:W-8-T,y:5}}
  pick={x:bp.x,y:bp.y,items:items,T:T,W:W};apply(pick);
}
function topColor(){/* 빈 줄을 페이지 맨 위 머리글 색으로 칠해 머리글이 위로 늘어난 것처럼 보이게 */
  try{var W=vw(),els=document.elementsFromPoint(W/2,12);for(var i=0;i<els.length;i++){var e=els[i];if(mine(e,[]))continue;
    var c=getComputedStyle(e).backgroundColor;if(c&&c!=='transparent'&&!/rgba\([^)]*,\s*0\)$/.test(c))return c}}catch(e){}return ''}
/* 모바일은 스크롤할 때 주소창이 줄어들며 resize 가 자주 옴: 화면 폭이 바뀔 때만 자리 다시 고름 */
var lastW=0;function onResize(){var w=vw();if(w===lastW)return;lastW=w;pick=null;layout()}
function pad(){if(document.getElementById('sjrf-pad'))return;var c=topColor(),st=document.createElement('style');st.id='sjrf-pad';
  st.textContent='html{padding-top:36px!important'+(c?';background-color:'+c+'!important':'')+'}';(document.head||document.documentElement).appendChild(st)}
function apply(p){
  var x=p.x,right=p.x>p.W/2;
  for(var k=0;k<p.items.length;k++){var it=p.items[k],el=it.el;
    if(el===b||el===hb){el.style.top=p.y+'px';if(right){el.style.left='auto';el.style.right=(p.W-x-SZ)+'px'}else{el.style.right='auto';el.style.left=x+'px'}}
    else if(el.id==='sjfb-b'){el.style.setProperty('--sjfb-top',p.y+'px');if(right){el.style.setProperty('--sjfb-left','auto');el.style.left='auto';el.style.right=(p.W-x-SZ)+'px'}else{el.style.right='';el.style.left='';el.style.setProperty('--sjfb-left',x+'px')}}
    else{var h=el.getBoundingClientRect().height||20;el.style.top=Math.round(p.y+SZ/2-h/2)+'px';el.style.bottom='auto';
      if(right){el.style.left='auto';el.style.right=(p.W-x-it.w)+'px'}else{el.style.right='auto';el.style.left=x+'px'}}
    x+=it.w+GAP}
}
var place=layout;
var ro=null,rv=null;
function watch(){if(!window.ResizeObserver)return;
  var v=document.querySelector('.today-visits');if(v&&!rv){rv=new ResizeObserver(function(){if((window.scrollY||0)<10){pick=null;layout()}});rv.observe(v)}}
function sync(){if(!b)return;var h=hubSiteView();b.style.display=h?'none':'';if(!h)layout()}
/* 🏠 허브로 가는 단추: 페이지 위쪽에 이미 보이는 허브 링크가 없을 때만. 머리글을 늦게 그리는 페이지가 있어 자리를 고를 때마다 다시 봄 */
function hubLink(){
  var A=document.querySelectorAll('a[href]');
  for(var i=0;i<A.length;i++){var a=A[i];
    if(a===hb||a.origin!==location.origin||!/^\/(index\.html)?$/.test(a.pathname)||a.hash.length>2)continue;
    var r=a.getBoundingClientRect();
    if(r.width&&r.top+(window.scrollY||0)<300&&getComputedStyle(a).visibility!=='hidden')return true}
  return false;
}
function home(){
  if(!KEY||!b)return;
  var has=hubLink();
  if(has&&hb){hb.remove();hb=null}
  if(has||hb)return;
  hb=document.createElement('a');hb.id='sjrf-h';hb.href='/';hb.target='_top';
  hb.setAttribute('aria-label','SJ Market Desk 홈: 모든 페이지 보기');hb.title='SJ Market Desk 홈 (모든 페이지 보기)';
  hb.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11.5 12 4l9 7.5"/><path d="M6 10v10h12V10"/></svg><span class="t">홈으로</span>';
  document.body.insertBefore(hb,b);
}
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
/* 허브 안: '오늘 N명' 배지만 빈자리에 자동 배치(사용법 버튼은 숨김, 🙋·↻는 허브 막대) */
function frameBadge(){var n=0,t=setInterval(function(){watch();if((window.scrollY||0)<10){pick=null;layout()}if(++n>=20)clearInterval(t)},1000);
  setTimeout(function(){pick=null;layout()},300);addEventListener('resize',onResize)}
function framedCss(){if(document.getElementById('sjrf-fr'))return;var st=document.createElement('style');st.id='sjrf-fr';
  st.textContent='#sjt-btn,#bTour{display:none!important}';(document.head||document.documentElement).appendChild(st)}
if(inHubFrame)framedCss();
function init(){
  /* 허브 '사이트 보기' 안에서는 허브 위쪽 막대의 🙋·↻·? 사용법 하나씩만 씀:
     사이트 자체 '? 사용법' 버튼과 '오늘 N명' 배지는 숨김(방문자 집계는 그대로). 사용법은 허브 막대 버튼이 이 사이트 안내를 띄움 */
  if(inHubFrame){framedCss();frameBadge();return}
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
  /* 의견함·배지·사용법 버튼이 늦게 뜨는 경우 대비: 처음 20초 동안 맨 위에 있을 때 자리 다시 고름 */
  var n=0,t=setInterval(function(){watch();if((window.scrollY||0)<10){home();pick=null;layout()}if(++n>=20)clearInterval(t)},1000);
  setTimeout(function(){home();pick=null;layout()},300);
  addEventListener('resize',onResize);
  if(!KEY){addEventListener('hashchange',sync);setInterval(sync,1000)}
}
/* 뒤로가기 캐시(bfcache)로 돌아왔을 때 회전 표시 해제 */
addEventListener('pageshow',function(){if(b){b.classList.remove('spin');b.disabled=false}});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
