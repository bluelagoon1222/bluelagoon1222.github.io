/* SJ Market Desk 공용 사용법 투어 (etf-proposal 투어와 같은 방식)
   사용법: 페이지 끝에
     <script>window.SJ_TOUR={key:'사이트키', pages:{main:{label:'메인',steps:[{sel,k,h,p,ul}]}}, page:()=>'main', btn:'#어디'};</script>
     <script src="/tour/tour.js?v=7" defer></script>
   - 각 페이지(탭) 첫 진입 시 자동 안내, [다음]/[이전] 수동, 건너뛰기=그 페이지 다시 안 뜸, 완료=그 페이지 다시 안 뜸,
     다시 보지 않기=이 사이트 자동 안내 끔, [? 사용법]=현재 페이지 안내 다시 보기, 주소에 ?notour 있으면 자동 안내 안 함 */
(function(){
'use strict';
if(window.SJTour)return;
var C=null,TI=-1,PG=null,LIST=[],autoT=0,lastPage=null,waitT=0,host=null;
var CSS='.sjt-btn{font:inherit;font-weight:800;font-size:13px;line-height:1;cursor:pointer;white-space:nowrap;border-radius:999px;min-height:32px;padding:0 12px;display:inline-flex;align-items:center;gap:4px;border:1px solid rgba(11,45,91,.35);background:#fff;color:#0B2D5B;-webkit-tap-highlight-color:transparent}'+
'.sjt-btn:hover{background:#FFF3EA;border-color:#F37321}'+
'.sjt-btn.sjt-dark{background:rgba(255,255,255,.12);color:#fff;border-color:rgba(255,255,255,.45)}.sjt-btn.sjt-dark:hover{background:rgba(255,255,255,.22)}'+
'.sjt-btn.sjt-float{position:fixed;right:max(12px,env(safe-area-inset-right));bottom:max(12px,env(safe-area-inset-bottom));z-index:2147483000;background:#0B2D5B;color:#fff;border-color:#0B2D5B;box-shadow:0 4px 14px rgba(0,0,0,.25);opacity:.93}'+
'.sjt-btn.sjt-float:hover{opacity:1;background:#123d75}'+
'#sjt{position:fixed;inset:0;z-index:2147483600;font-family:inherit}#sjt[hidden]{display:none}'+
'#sjt .sjt-blk{position:fixed;inset:0;background:transparent}'+
'#sjt .sjt-hole{position:fixed;border-radius:12px;box-shadow:0 0 0 3px #F37321,0 0 0 9999px rgba(10,20,35,.62);pointer-events:none;transition:all .25s ease}'+
'#sjt .sjt-tip{position:fixed;background:#fff;color:#1f2937;border-radius:14px;box-shadow:0 10px 30px rgba(0,0,0,.3);padding:16px 16px 12px;width:min(360px,calc(100vw - 24px));max-height:calc(100vh - 16px);overflow:auto;box-sizing:border-box;text-align:left;letter-spacing:normal;word-break:keep-all;overflow-wrap:anywhere}'+
'#sjt .sjt-k{font-size:12px;font-weight:800;color:#F37321;letter-spacing:.02em}'+
'#sjt h3{margin:2px 0 6px;font-size:17px;line-height:1.35;color:#0B2D5B;font-weight:800}'+
'#sjt p{margin:0;font-size:14.4px;line-height:1.6;color:#1f2937}'+
'#sjt ul{margin:6px 0 0;padding-left:18px;font-size:14px;line-height:1.6;color:#1f2937}#sjt li{margin:0}'+
'#sjt .sjt-dots{display:flex;gap:5px;margin:12px 0 10px}#sjt .sjt-dots i{width:7px;height:7px;border-radius:50%;background:#d6dde8}#sjt .sjt-dots i.on{background:#F37321;width:18px;border-radius:4px}'+
'#sjt .sjt-bt{display:flex;align-items:center;gap:6px;flex-wrap:wrap}#sjt .sjt-sp{flex:1}'+
'#sjt .sjt-lk{background:none;border:0;color:#6b7280;font:inherit;font-size:13px;text-decoration:underline;padding:6px 4px;min-height:34px;cursor:pointer}'+
'#sjt .sjt-b{font:inherit;font-size:13.5px;font-weight:700;min-height:36px;padding:0 13px;border-radius:9px;border:1px solid #cfd8e3;background:#fff;color:#0B2D5B;cursor:pointer}'+
'#sjt .sjt-b.pri{background:#F37321;border-color:#F37321;color:#fff}'+
'#sjt .sjt-toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:#0B2D5B;color:#fff;padding:10px 16px;border-radius:10px;font-size:13.5px;z-index:2147483601;max-width:calc(100vw - 32px);box-shadow:0 6px 18px rgba(0,0,0,.25)}';

function $q(s){try{return document.querySelectorAll(s)}catch(e){return[]}}
function vis(el){if(!el||!el.isConnected)return false;var cs=getComputedStyle(el);if(cs.visibility==='hidden'||cs.display==='none'||!el.getClientRects().length)return false;if(el.closest('[hidden]'))return false;
  for(var p=el;p&&p!==document.body;p=p.parentElement){var s=getComputedStyle(p);if(s.display==='none'||(s.opacity==='0'&&p!==el))return false}
  var r=el.getBoundingClientRect();return r.width>0&&r.height>0}
/* sel: CSS 선택자(쉼표로 여러 개 가능) — 화면에 보이는 첫 번째 요소 사용 */
function find(st){if(st.when){try{if(!st.when())return null}catch(e){return null}}if(st._el&&vis(st._el))return st._el;var L=$q(st.sel);for(var i=0;i<L.length;i++)if(vis(L[i]))return L[i];return null}
function cfg(){try{return JSON.parse(localStorage.getItem(C.lsKey)||'{}')}catch(e){return{}}}
function setCfg(o){try{var c=cfg();for(var k in o)c[k]=o[k];localStorage.setItem(C.lsKey,JSON.stringify(c))}catch(e){}}
function curPage(){try{return String((C.page&&C.page())||'main')}catch(e){return'main'}}
function pageDef(p){var d=C.pages[p];if(!d)return null;return Array.isArray(d)?{label:'',steps:d}:d}
function toast(m,ms){var t=document.createElement('div');t.className='sjt-toast';t.textContent=m;document.documentElement.appendChild(t);setTimeout(function(){t.remove()},ms||3000)}
function esc(s){return String(s)}

function ensureUI(){
  if(!document.getElementById('sjt-css')){var st=document.createElement('style');st.id='sjt-css';st.textContent=CSS;document.head.appendChild(st)}
  var t=document.getElementById('sjt');
  if(!t){t=document.createElement('div');t.id='sjt';t.hidden=true;t.innerHTML='<div class="sjt-blk"></div><div class="sjt-hole"></div><div class="sjt-tip" role="dialog" aria-modal="true" aria-live="polite"></div>';document.documentElement.appendChild(t);/* body 밖에 둬서 body{zoom} 영향 안 받게 */
    t.querySelector('.sjt-blk').addEventListener('click',function(){go(TI+1,1)})}
  return t;
}
function btnSpot(){var e=typeof C.btn==='function'?C.btn():(C.btn?document.querySelector(C.btn):null);return e&&vis(e)?e:null}
function placeBtn(){
  var b=document.getElementById('sjt-btn');
  if(!b){b=document.createElement('button');b.type='button';b.id='sjt-btn';b.className='sjt-btn';b.setAttribute('aria-label','사용법 안내 다시 보기');b.innerHTML='? 사용법';
    b.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();open()})}
  var spot=btnSpot();
  if(spot){b.classList.remove('sjt-float');b.classList.toggle('sjt-dark',!!(typeof C.btnDark==='function'?C.btnDark():C.btnDark));
    if(C.btnWhere==='before')spot.parentNode.insertBefore(b,spot);else if(C.btnWhere==='after')spot.parentNode.insertBefore(b,spot.nextSibling);
    else if(C.btnWhere==='prepend')spot.insertBefore(b,spot.firstChild);else if(b.parentNode!==spot)spot.appendChild(b);
    if(C.btnStyle)b.style.cssText+=';'+C.btnStyle}
  else{b.classList.add('sjt-float');if(b.parentNode!==document.documentElement)document.documentElement.appendChild(b)}
}
function open(page){
  PG=page||curPage();var d=pageDef(PG);
  if(!d){toast('이 화면에는 별도 안내가 없습니다');return}
  LIST=d.steps.slice();var c0=cfg();if(!(c0.seen||[]).length&&!C.noBtnStep)LIST.push({sel:'#sjt-btn',k:'다시 보기',h:'사용법은 언제든 다시',p:'이 [? 사용법] 버튼을 누르면 지금 보고 있는 화면의 안내를 처음부터 다시 볼 수 있습니다. 다른 탭·화면에 처음 들어가면 그 화면 안내가 따로 나옵니다.'});if(!LIST.some(function(s){return find(s)})){toast('안내할 항목이 아직 화면에 없습니다. 잠시 후 다시 눌러 주세요');return}
  var t=ensureUI();t.hidden=false;go(0,1);
}
function mark(){var c=cfg(),s=c.seen||[];if(s.indexOf(PG)<0)s.push(PG);setCfg({seen:s})}
function close(mode){
  var t=document.getElementById('sjt');if(t)t.hidden=true;TI=-1;
  if(mode==='never'){setCfg({off:true});toast('자동 안내를 껐습니다. [? 사용법] 버튼으로 언제든 다시 볼 수 있습니다',4000)}
  else if(mode==='done'){mark();toast('언제든 [? 사용법] 버튼으로 다시 볼 수 있습니다',3000)}
}
function topCover(){/* 화면 위쪽을 덮는 고정/스티키 머리글 높이 */
  var h=0;try{var L=document.elementsFromPoint(innerWidth/2,2);for(var i=0;i<L.length;i++){for(var p=L[i];p&&p!==document.body&&p!==document.documentElement;p=p.parentElement){var ps=getComputedStyle(p).position;if(ps==='fixed'||ps==='sticky'){var r=p.getBoundingClientRect();if(r.top<=4&&r.height<innerHeight*.4)h=Math.max(h,r.bottom);break}}}}catch(e){}
  return h}
function isFixed(el){for(var p=el;p&&p!==document.body;p=p.parentElement){var ps=getComputedStyle(p).position;if(ps==='fixed')return true;if(ps==='sticky'&&getComputedStyle(p).top!=='auto')return 'sticky'}return false}/* 가로 고정(left만)인 sticky 칸은 일반 요소로 취급 */
/* 스크롤한 뒤에야 위에 붙는 막대(sticky)에 가려졌는지: 스크롤 전에는 topCover가 0이라 미리 알 수 없음 (2026-12-29) */
function under(el){return !isFixed(el)&&el.getBoundingClientRect().top<topCover()-2}
function scrollTo(el,tip){
  var fx=isFixed(el);
  /* 안쪽 스크롤 영역(표 등) 먼저 맞춤 */
  for(var p=el.parentElement;p&&p!==document.body&&p!==document.documentElement;p=p.parentElement){
    var cs=getComputedStyle(p),pr,r;
    if(/(auto|scroll)/.test(cs.overflowY)&&p.scrollHeight>p.clientHeight+2){pr=p.getBoundingClientRect();r=el.getBoundingClientRect();
      if(r.top<pr.top||r.bottom>pr.bottom)p.scrollTop+=(r.top-pr.top)-Math.max(0,(pr.height-r.height)/2)}
    if(/(auto|scroll)/.test(cs.overflowX)&&p.scrollWidth>p.clientWidth+2){pr=p.getBoundingClientRect();r=el.getBoundingClientRect();
      if(r.left<pr.left||r.right>pr.right)p.scrollLeft+=(r.left-pr.left)-8}
  }
  if(fx){return}
  var V=VP(),R=el.getBoundingClientRect(),th=tip.offsetHeight,cov=topCover(),vh=V.h;
  if(V.w<innerWidth-2&&(R.left<V.x||R.right>V.x+V.w))window.scrollTo({left:Math.max(0,scrollX+R.left-V.x-12),behavior:'auto'});
  var need=Math.min(R.height,vh*.45)+th+30,avail=vh-cov;
  var want=need<=avail-16?cov+Math.max(12,(avail-need)/2):cov+12;
  var dy=R.top-V.y-want;window.scrollTo({top:Math.max(0,scrollY+dy),behavior:Math.abs(dy)>vh*1.5?'auto':'smooth'});
}
function go(i,dir){
  if(i>=LIST.length){close('done');return}
  if(i<0)return;
  var st=LIST[i],el=find(st);
  if(!el)return go(i+(dir||1),dir);
  st._el=el;TI=i;
  var visL=LIST.filter(function(x){return find(x)}),n=visL.indexOf(st),last=!LIST.slice(i+1).some(function(x){return find(x)});
  var t=ensureUI(),tip=t.querySelector('.sjt-tip'),d=pageDef(PG),lab=(d&&d.label)?d.label+' 사용법':'사용법';
  tip.innerHTML='<div class="sjt-k">'+lab+' · '+(n+1)+' / '+visL.length+(st.k?' · '+st.k:'')+'</div><h3>'+esc(st.h)+'</h3>'+(st.p?'<p>'+st.p+'</p>':'')+(st.ul?'<ul>'+st.ul.map(function(x){return'<li>'+x+'</li>'}).join('')+'</ul>':'')+
    '<div class="sjt-dots">'+visL.map(function(_,k){return'<i class="'+(k===n?'on':'')+'"></i>'}).join('')+'</div>'+
    '<div class="sjt-bt"><button type="button" class="sjt-lk" data-tz="never">다시 보지 않기</button><span class="sjt-sp"></span>'+
    '<button type="button" class="sjt-b" data-tz="skip">건너뛰기</button>'+(n>0?'<button type="button" class="sjt-b" data-tz="prev">이전</button>':'')+
    '<button type="button" class="sjt-b pri" data-tz="next">'+(last?'완료':'다음 →')+'</button></div>';
  tip.onclick=function(e){var b=e.target.closest('[data-tz]');if(!b)return;var z=b.getAttribute('data-tz');
    if(z==='next')go(TI+1,1);else if(z==='prev')go(TI-1,-1);else if(z==='skip'){mark();close('skip');toast('이 화면 안내는 다시 뜨지 않습니다. [? 사용법] 버튼으로 언제든 다시 볼 수 있습니다',3000)}else close('never')};
  scrollTo(el,tip);
  var me=TI;place();setTimeout(place,380);
  [800,1500].forEach(function(ms){setTimeout(function(){if(TI!==me)return;if(place()==='bad'||under(el)){scrollTo(el,tip);setTimeout(place,450)}},ms)});
  setTimeout(function(){var nb=tip.querySelector('[data-tz=next]');if(nb)try{nb.focus({preventScroll:true})}catch(e){}},400);
}
/* 실제로 보이는 영역(모바일에서 페이지가 화면보다 넓으면 layout viewport ≠ 보이는 영역) */
function VP(){var v=window.visualViewport;if(v&&v.width>0)return{x:v.offsetLeft,y:v.offsetTop,w:v.width,h:v.height};return{x:0,y:0,w:innerWidth,h:innerHeight}}
function place(){
  if(TI<0)return;var t=document.getElementById('sjt');if(!t||t.hidden)return;
  var st=LIST[TI];var el=st&&find(st);if(!el)return;
  var V=VP(),R0=el.getBoundingClientRect(),pad=6,vw=V.w,vh=V.h;
  var R={left:R0.left-V.x,right:R0.right-V.x,top:R0.top-V.y,bottom:R0.bottom-V.y,height:R0.height,width:R0.width};
  var r={left:Math.max(R.left,-pad),right:Math.min(R.right,vw+pad),top:Math.max(R.top,-pad),bottom:Math.min(R.bottom,vh+pad)};
  var fx=getComputedStyle(el).position==='fixed';
  if(r.bottom-r.top>vh*.45&&!fx)r.bottom=Math.min(r.bottom,r.top+vh*.45);
  r.height=r.bottom-r.top;r.width=r.right-r.left;
  var hole=t.querySelector('.sjt-hole'),tip=t.querySelector('.sjt-tip');
  hole.style.left=(r.left-pad+V.x)+'px';hole.style.top=(r.top-pad+V.y)+'px';hole.style.width=(r.width+pad*2)+'px';hole.style.height=(r.height+pad*2)+'px';
  var tw=tip.offsetWidth,th=tip.offsetHeight,g=14,top,left;
  /* 옆에 자리 있으면(넓은 화면에서 세로로 긴 요소) 옆에 */
  var below=r.bottom+pad+g+th<=vh-8,above=r.top-pad-g-th>=8;
  if(below)top=r.bottom+pad+g;
  else if(above)top=r.top-pad-g-th;
  else if(r.right+pad+g+tw<=vw-8){left=r.right+pad+g;top=Math.max(8,Math.min(vh-th-8,r.top))}
  else if(r.left-pad-g-tw>=8){left=r.left-pad-g-tw;top=Math.max(8,Math.min(vh-th-8,r.top))}
  else{top=Math.max(8,vh-th-8);var bad=1}
  if(left==null)left=r.left+r.width/2-tw/2;
  left=Math.max(12,Math.min(vw-tw-12,left));
  tip.style.top=(top+V.y)+'px';tip.style.left=(left+V.x)+'px';
  return bad?'bad':'ok';
}
function parentBusy(){try{if(window.parent===window)return false;var pt=window.parent.SJTour;if(!pt&&window.parent.SJ_TOUR)return true;if(pt&&pt.busy&&pt.busy())return true;var pd=window.parent.document.getElementById('sjt');return !!(pd&&!pd.hidden)}catch(e){return false}}
function auto(){
  clearTimeout(autoT);clearInterval(waitT);WAIT=0;
  if(TI>=0||/[?&]notour\b/.test(location.search))return;
  var c=cfg();var p=curPage();if(c.off||(c.seen||[]).indexOf(p)>=0)return;
  var d=pageDef(p);if(!d)return;
  /* 데이터가 그려질 때까지 기다렸다가(최대 10초) 시작 */
  var t0=Date.now(),lastN=-1,stable=0;WAIT=1;
  waitT=setInterval(function(){
    if(curPage()!==p||TI>=0){clearInterval(waitT);WAIT=0;return}
    if(parentBusy()){t0=Date.now();stable=0;return}/* 허브 화면 안내가 떠 있으면 끝날 때까지 대기 */
    var n=d.steps.filter(function(s){return find(s)}).length,el=Date.now()-t0;
    if(n===lastN)stable+=400;else{stable=0;lastN=n}
    if((n===d.steps.length&&el>=(C.delay||700))||(n>0&&stable>=1600)||(n>0&&el>10000)){clearInterval(waitT);WAIT=0;open(p)}
    else if(el>12000){clearInterval(waitT);WAIT=0}
  },400);
}
function check(){var p=curPage();if(p!==lastPage){lastPage=p;if(TI>=0&&PG!==p)close('skip');auto()}var b=document.getElementById('sjt-btn');var sp=C.btn?btnSpot():null;if(!b||!b.isConnected||(sp&&b.classList.contains('sjt-float'))||(C.btn&&!b.classList.contains('sjt-float')&&(!vis(b)||(sp&&C.btnWhere!=='before'&&C.btnWhere!=='after'&&b.parentNode!==sp))))placeBtn()}
function init(conf){
  C=conf;C.lsKey='sjt-'+(C.key||location.pathname.split('/')[1]||'hub');
  ensureUI();placeBtn();
  addEventListener('resize',place);if(window.visualViewport){visualViewport.addEventListener('resize',place);visualViewport.addEventListener('scroll',place)}addEventListener('scroll',place,{passive:true,capture:true});
  addEventListener('keydown',function(e){if(TI<0)return;if(e.key==='Escape')close('skip');else if(e.key==='ArrowRight')go(TI+1,1);else if(e.key==='ArrowLeft')go(TI-1,-1)});
  addEventListener('hashchange',function(){setTimeout(check,250)});
  document.addEventListener('click',function(){setTimeout(check,350)},true);
  setInterval(check,800);
  lastPage=curPage();auto();
}
var WAIT=0;window.SJTour={busy:function(){return TI>=0||!!WAIT},init:init,open:open,close:close,reset:function(){try{localStorage.removeItem(C.lsKey)}catch(e){}}};
function boot(){if(window.SJ_TOUR)init(window.SJ_TOUR)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();
/* 공용 의견함 '이거 고쳐줘 🙋' — 투어를 쓰는 모든 사이트에 같이 붙임 (/feedback/feedback.js) */
(function(){try{if(window.SJFeedback||document.getElementById('sjfb-js'))return;var s=document.createElement('script');s.id='sjfb-js';s.src='/feedback/feedback.js?v=4';s.async=true;(document.head||document.documentElement).appendChild(s)}catch(e){}})();
/* 공용 '새로고침' 버튼 (/refresh/refresh.js) */
(function(){try{if(window.SJRefresh||document.getElementById('sjrf-js'))return;var s=document.createElement('script');s.id='sjrf-js';s.src='/refresh/refresh.js?v=5';s.async=true;(document.head||document.documentElement).appendChild(s)}catch(e){}})();
