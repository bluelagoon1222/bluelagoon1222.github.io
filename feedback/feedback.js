/* SJ Market Desk 공용 의견함 '이거 고쳐줘 🙋'
   - 모든 사이트가 /tour/tour.js 를 통해 자동으로 불러옵니다(같은 origin). 직접 넣으려면:
       <script src="/feedback/feedback.js?v=1" defer></script>
   - 왼쪽 위 고정 동그란 🙋 버튼(마우스 올리면·깜빡일 때 '이거 고쳐줘' 글자가 펼쳐짐). 사이트마다 그날 첫 방문 때만 약 3초간 3번 깜빡임(localStorage 'sjfb-blink').
   - 누르면 안내 + 입력창. 보낸 내용은 구글 시트(Apps Script 웹 앱)에 쌓이고, 제작자만 봅니다.
   - 사이트별 위치 조정: 아래 POS 표 또는 페이지에서 window.SJ_FB={top:56,left:10} / {hide:true}
   - 허브 '사이트 보기'(iframe) 안에서는 안쪽 사이트가 버튼을 그리고, 허브는 홈·가이드 화면에서만 그림. */
(function(){
'use strict';
if(window.SJFeedback)return;

/* ▼ Apps Script 웹 앱 주소 (배포 후 여기에 붙여넣기). 비어 있으면 버튼이 안 보임(?fbtest 로 미리보기 가능) */
var API='https://script.google.com/macros/s/AKfycbzs3MDqPuCXI1m0xb9UvoQcoMiHdlRAsXBau1OhYnzLneofFlsDrM6WhG2kIJLVf_8d/exec';

var NAMES={'':'SJ Market Desk 허브','market-brief-korea':'미래에셋 텔레그램 시황 CHECK','fred-macro-desk':'MACRO CHART CHECK','finviz-korea':'한국 히트맵','leaders-us':'미국·한국 주도섹터 CHECK',
'finviz-us':'미국주식 AFTER, 데이마켓 가격 CHECK','feargreed-korea':'공포·탐욕 CHECK','theme-thermometer-us':'US Theme Thermometer','market-calendar-korea':'MARKET CALENDAR CHECK',
'samo-flow-korea':'사모펀드 수급 CHECK','credit-loan-korea':'신용·대차 CHECK','insider-korea':'내부자 매매 CHECK','buyback-korea':'자사주 CHECK','ipo-korea':'공모주 CHECK',
'index-rebalance-korea':'지수 정기변경 CHECK','guru-check-us':'GURU 포트폴리오','us-active-etf':'US ACTIVE ETF','short-squeeze-us':'SHORT SQUEEZE US',
'reddit-issue-korea':'REDDIT ISSUE KOREA','meme-us':'미국 meme 주식정보 check','ai-backlog-radar':'AI 백로그 레이더','ai-token-check':'AI TOKEN CHECK',
'ai-model-map':'AI MODEL MAP','memory-price-desk':'MEMORY PRICE CHECK','ai-bubble-check':'AI 거품 경고등','activeetf-check':'액티브 ETF CHECK','mirae-els-check':'MIRAE ELS/ELT CHECK',
'etf-dividend-korea':'ETF 분배금 플래너','etf-proposal':'연금 ETF 포트폴리오 제안서','stock-proposal':'세금까지 보는 주식·ETF 제안서','dca-planner':'적립식 투자 플래너','proposal-maker':'고객 제안서 메이커','seminar-desk':'대치WM Seminar Desk'};
/* ▼ 사이트별 버튼 위치 (px). 로고·메뉴와 겹치는 사이트만 적습니다 */
var POS={};

var Q=location.search||'',TEST=/[?&]fbtest\b/.test(Q);
var SEG=(location.pathname.split('/').filter(Boolean)[0]||''),REPO=/\.html?$/i.test(SEG)?'':SEG,KEY=REPO.toLowerCase();
var inHubFrame=false;try{inHubFrame=window.parent!==window&&/^\/(index\.html)?$/.test(window.parent.location.pathname)&&!!window.parent.document.getElementById('fr')}catch(e){}
var O=window.SJ_FB||{};
if(O.hide)return;
if(!API&&!TEST){window.SJFeedback={off:true};return}

var LS={get:function(k,d){try{var v=localStorage.getItem(k);return v==null?d:JSON.parse(v)}catch(e){return d}},set:function(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}};
function today(){try{return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())}catch(e){return new Date().toISOString().slice(0,10)}}
function cid(){var c=LS.get('sjfb-cid','');if(!c){c=Math.random().toString(36).slice(2,10)+Date.now().toString(36);LS.set('sjfb-cid',c)}return c}
function siteName(){return NAMES[KEY]||(document.title||'').split(/[·|—-]/)[0].trim()||REPO||'SJ Market Desk'}
function hubSiteView(){if(KEY)return false;var a=document.getElementById('app');return !!(a&&!a.hidden)}

var CSS=
'#sjfb-b{position:fixed;z-index:2147482900;top:calc(var(--sjfb-top,5px) + env(safe-area-inset-top,0px));left:calc(var(--sjfb-left,5px) + env(safe-area-inset-left,0px));'+
 'display:inline-flex;align-items:center;justify-content:flex-start;gap:0;height:26px;max-width:26px;padding:0 0 0 4px;overflow:hidden;border-radius:999px;border:1.5px solid #F37321;background:#0B2D5B;color:#fff;box-sizing:border-box;'+
 'font:800 12px/1 Pretendard,"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif;letter-spacing:-.01em;cursor:pointer;white-space:nowrap;'+
 'box-shadow:0 3px 10px rgba(0,0,0,.25);opacity:.96;-webkit-tap-highlight-color:transparent;transition:max-width .35s ease,padding .35s ease,opacity .2s,transform .15s}'+
'#sjfb-b .e{font-size:13px;line-height:1;flex:none;width:15px;text-align:center}#sjfb-b .t{margin-left:6px;opacity:0;transition:opacity .25s}'+
'#sjfb-b.wide,#sjfb-b:focus-visible{max-width:160px;padding:0 12px 0 7px}#sjfb-b.wide .t,#sjfb-b:focus-visible .t{opacity:1}'+
'@media (hover:hover){#sjfb-b:hover{max-width:160px;padding:0 12px 0 7px;opacity:1}#sjfb-b:hover .t{opacity:1}}'+
'#sjfb-b.blink{animation:sjfbBlink 1s ease-in-out 3}'+
'@keyframes sjfbBlink{0%,100%{box-shadow:0 3px 10px rgba(0,0,0,.25);background:#0B2D5B}45%{box-shadow:0 0 0 6px rgba(243,115,33,.35),0 0 18px 4px rgba(243,115,33,.75);background:#F37321}}'+
'@media (prefers-reduced-motion:reduce){#sjfb-b.blink{animation-duration:1.6s}}'+
'@media print{#sjfb-b,#sjfb{display:none!important}}'+
'#sjfb{position:fixed;inset:0;z-index:2147483500;font-family:Pretendard,"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif;color:#1f2937;letter-spacing:normal;text-align:left}#sjfb[hidden]{display:none}'+
'#sjfb .bg{position:absolute;inset:0;background:rgba(10,20,35,.45)}'+
'#sjfb .cd{position:absolute;top:calc(52px + env(safe-area-inset-top,0px));left:12px;width:min(420px,calc(100vw - 24px));max-height:calc(100vh - 70px);overflow:auto;box-sizing:border-box;background:#fff;border-radius:16px;box-shadow:0 14px 40px rgba(0,0,0,.3);padding:18px 18px 14px;word-break:keep-all;overflow-wrap:anywhere}'+
'@media (max-width:560px){#sjfb .cd{top:auto;bottom:0;left:0;width:100%;max-height:92vh;border-radius:18px 18px 0 0;padding-bottom:calc(14px + env(safe-area-inset-bottom,0px))}}'+
'#sjfb .x{position:absolute;top:8px;right:8px;width:36px;height:36px;border:0;background:none;font-size:22px;color:#6b7280;cursor:pointer;border-radius:8px}#sjfb .x:hover{background:#f3f4f6}'+
'#sjfb h3{margin:0 0 6px;font-size:19px;font-weight:800;color:#0B2D5B}'+
'#sjfb .ld{margin:0;font-size:15px;font-weight:700;color:#F37321;line-height:1.5}'+
'#sjfb .sb{margin:4px 0 12px;font-size:13.6px;line-height:1.6;color:#374151}'+
'#sjfb .st{display:flex;flex-wrap:wrap;gap:4px;align-items:center;font-size:12.5px;color:#475569;background:#f1f5f9;border-radius:8px;padding:6px 9px;margin-bottom:10px}#sjfb .st b{color:#0B2D5B}'+
'#sjfb .ch{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}'+
'#sjfb .ch button{font:inherit;font-size:13px;font-weight:700;min-height:34px;padding:0 11px;border-radius:999px;border:1px solid #cfd8e3;background:#fff;color:#0B2D5B;cursor:pointer}'+
'#sjfb .ch button.on{background:#0B2D5B;border-color:#0B2D5B;color:#fff}'+
'#sjfb textarea,#sjfb input[type=text]{display:block;width:100%;box-sizing:border-box;font:inherit;font-size:15px;line-height:1.5;border:1px solid #cfd8e3;border-radius:10px;padding:9px 11px;color:#111827;background:#fff}'+
'#sjfb textarea{min-height:118px;resize:vertical}#sjfb textarea:focus,#sjfb input:focus{outline:2px solid #F37321;outline-offset:0;border-color:#F37321}'+
'#sjfb .ct{text-align:right;font-size:11.5px;color:#94a3b8;margin:3px 2px 8px}'+
'#sjfb label.cl{display:block;font-size:12.5px;color:#475569;margin:0 0 4px}'+
'#sjfb .hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}'+
'#sjfb .bt{display:flex;gap:8px;align-items:center;margin-top:12px}#sjfb .bt .sp{flex:1}'+
'#sjfb .go{font:inherit;font-size:15px;font-weight:800;min-height:42px;padding:0 18px;border-radius:10px;border:0;background:#F37321;color:#fff;cursor:pointer}#sjfb .go:disabled{opacity:.55;cursor:default}'+
'#sjfb .ms{font-size:13px;color:#b91c1c;min-height:18px}#sjfb .ms.ok{color:#047857}'+
'#sjfb .dn{text-align:center;padding:18px 4px 8px}#sjfb .dn .big{font-size:40px}#sjfb .dn p{margin:6px 0 0;font-size:15px;line-height:1.6}';

var b,box,opened=false,cat='';
var CATS=[['bug','🐞 안 돼요'],['wrong','🔢 숫자·내용 이상'],['idea','💡 이런 기능 원해요'],['talk','🗣 쓴소리·조언']];

function css(){if(document.getElementById('sjfb-css'))return;var s=document.createElement('style');s.id='sjfb-css';s.textContent=CSS;document.head.appendChild(s)}
function pos(){var p=O.top!=null||O.left!=null?O:(POS[KEY]||{});var w=innerWidth;var q=(w<=560&&p.m)?p.m:p;
  if(q.top!=null)b.style.setProperty('--sjfb-top',q.top+'px');if(q.left!=null)b.style.setProperty('--sjfb-left',q.left+'px')}
function btn(){
  b=document.createElement('button');b.type='button';b.id='sjfb-b';b.setAttribute('aria-label','이거 고쳐줘: 불편한 점·바라는 점 보내기');
  b.innerHTML='<span class="e" aria-hidden="true">🙋</span><span class="t">이거 고쳐줘</span>';b.title='이거 고쳐줘: 불편한 점·바라는 점·쓴소리 보내기';
  b.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();open()});
  document.documentElement.appendChild(b);/* body{zoom} 사이트 영향 안 받게 html 직속 */
  pos();addEventListener('resize',pos);
}
function sync(){if(!b)return;var hide=hubSiteView();b.style.display=hide?'none':'';if(hide&&opened)close()}
function tourBusy(){try{if(window.SJTour&&SJTour.busy&&SJTour.busy())return true;var d=document.getElementById('sjt');if(d&&!d.hidden)return true;
  if(window.parent!==window){var pt=window.parent.SJTour;if(pt&&pt.busy&&pt.busy())return true;var pd=window.parent.document.getElementById('sjt');if(pd&&!pd.hidden)return true}}catch(e){}return false}
function blink(){
  var k='sjfb-blink',m=LS.get(k,{}),t=today(),id=KEY||'hub',first=!LS.get('sjfb-seen',0);
  if(m[id]===t&&!/[?&]fbblink\b/.test(Q))return;
  var t0=Date.now();
  (function wait(){if(!b||b.style.display==='none'||(tourBusy()&&Date.now()-t0<90000)){if(Date.now()-t0<90000)setTimeout(wait,700);return}
    setTimeout(function(){b.classList.add('blink');var m2=LS.get(k,{});for(var x in m2)if(m2[x]!==t)delete m2[x];m2[id]=t;LS.set(k,m2);LS.set('sjfb-seen',1);
      setTimeout(function(){b.classList.remove('blink')},3100);setTimeout(function(){b.classList.remove('wide')},first?6500:3600)},800)})();
}
function el(h){var d=document.createElement('div');d.innerHTML=h;return d.firstChild}
function open(){
  css();if(opened)return;opened=true;cat='';
  if(box)box.remove();
  var page=document.title&&document.title.indexOf(siteName())<0?' · '+document.title.slice(0,40):'';
  box=el('<div id="sjfb" role="dialog" aria-modal="true" aria-labelledby="sjfb-h"><div class="bg"></div><div class="cd">'+
   '<button type="button" class="x" aria-label="닫기">×</button>'+
   '<h3 id="sjfb-h">이거 고쳐줘 🙋</h3>'+
   '<p class="ld">불편한 점·바라는 점·쓴소리, 다 받습니다.</p>'+
   '<p class="sb">“여기 숫자 이상해요”, “이런 기능 있으면 좋겠어요” 한 줄이면 충분해요. 편하게 막 시켜 주세요. 제작자가 직접 읽고 적극 반영합니다.</p>'+
   '<div class="st">📍 <b></b><span class="pg"></span></div>'+
   '<div class="ch">'+CATS.map(function(c){return'<button type="button" data-c="'+c[0]+'">'+c[1]+'</button>'}).join('')+'</div>'+
   '<textarea maxlength="1000" placeholder="무엇이 불편했나요? 무엇을 바꾸면 좋을까요?"></textarea><div class="ct">0 / 1000</div>'+
   '<label class="cl" for="sjfb-c">답변 받을 연락처나 이름 (선택, 안 적어도 됩니다)</label><input type="text" id="sjfb-c" maxlength="60" autocomplete="off">'+
   '<div class="hp" aria-hidden="true"><input type="text" tabindex="-1" autocomplete="off" name="website"></div>'+
   '<div class="bt"><span class="ms" role="status"></span><span class="sp"></span><button type="button" class="go">보내기</button></div>'+
   '</div></div>');
  box.querySelector('.st b').textContent=siteName();box.querySelector('.st .pg').textContent=page;
  document.documentElement.appendChild(box);
  var ta=box.querySelector('textarea'),ct=box.querySelector('.ct'),ms=box.querySelector('.ms'),go=box.querySelector('.go'),t0=Date.now();
  var draft=LS.get('sjfb-draft',null);if(draft&&draft.k===KEY&&draft.v){ta.value=draft.v}ct.textContent=ta.value.length+' / 1000';
  ta.addEventListener('input',function(){ct.textContent=ta.value.length+' / 1000';LS.set('sjfb-draft',{k:KEY,v:ta.value})});
  box.querySelector('.ch').addEventListener('click',function(e){var x=e.target.closest('button');if(!x)return;var on=!x.classList.contains('on');
    box.querySelectorAll('.ch button').forEach(function(y){y.classList.remove('on')});if(on){x.classList.add('on');cat=x.getAttribute('data-c')}else cat=''});
  box.querySelector('.bg').addEventListener('click',close);box.querySelector('.x').addEventListener('click',close);
  box.addEventListener('keydown',function(e){if(e.key==='Escape')close()});
  go.addEventListener('click',function(){send(ta,box.querySelector('#sjfb-c'),box.querySelector('.hp input'),ms,go,t0)});
  if(matchMedia('(hover:hover) and (pointer:fine)').matches)setTimeout(function(){try{ta.focus({preventScroll:true})}catch(e){}},60);
}
function close(){opened=false;if(box){box.remove();box=null}}
function send(ta,ci,hp,ms,go,t0){
  var v=ta.value.trim();ms.className='ms';
  if(v.length<2){ms.textContent='한두 글자라도 적어 주세요';ta.focus();return}
  var log=LS.get('sjfb-log',[]),now=Date.now();log=log.filter(function(t){return now-t<864e5});
  if(log.length&&now-log[log.length-1]<15000){ms.textContent='조금 뒤에 다시 보내 주세요';return}
  if(log.length>=10){ms.textContent='오늘은 이 기기에서 10건까지 보낼 수 있어요';return}
  if(!API){ms.className='ms ok';ms.textContent='미리보기 모드: 실제로 보내지 않았습니다';return}
  go.disabled=true;go.textContent='보내는 중…';
  var body={action:'submit',site:siteName(),repo:REPO||'hub',page:(document.title||'').slice(0,80),url:(location.origin+location.pathname+location.hash).slice(0,300),
    cat:cat,text:v.slice(0,1000),contact:(ci.value||'').trim().slice(0,60),hp:hp.value,ms:now-t0,cid:cid(),
    dev:(/Mobi|Android|iPhone/i.test(navigator.userAgent)?'모바일':/iPad|Tablet/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)?'태블릿':'PC')+' '+innerWidth+'px'};
  var done=false,to=setTimeout(function(){if(!done){done=true;fail('응답이 늦습니다. 잠시 뒤 다시 눌러 주세요')}},15000);
  fetch(API,{method:'POST',headers:{'Content-Type':'text/plain;charset=utf-8'},body:JSON.stringify(body)}).then(function(r){return r.json()}).then(function(j){
    if(done)return;done=true;clearTimeout(to);
    if(!j||!j.ok){fail(j&&j.msg||'보내지 못했습니다. 잠시 뒤 다시 시도해 주세요');return}
    log.push(Date.now());LS.set('sjfb-log',log);LS.set('sjfb-draft',null);
    var cd=box&&box.querySelector('.cd');if(cd)cd.innerHTML='<button type="button" class="x" aria-label="닫기">×</button><div class="dn"><div class="big">🙇</div><p><b>접수됐습니다. 고맙습니다!</b></p><p>확인하고 고쳐서 반영하겠습니다.<br>또 생각나면 언제든 눌러 주세요.</p><div class="bt" style="justify-content:center"><button type="button" class="go">닫기</button></div></div>';
    if(cd){cd.querySelector('.x').onclick=close;cd.querySelector('.go').onclick=close}
  }).catch(function(){if(done)return;done=true;clearTimeout(to);fail('보내지 못했습니다. 인터넷 연결을 확인하고 다시 눌러 주세요')});
  function fail(m){go.disabled=false;go.textContent='보내기';ms.className='ms';ms.textContent=m}
}
function init(){
  /* 허브 '사이트 보기' 안: 버튼은 허브 위쪽 막대(🙋)가 대신 그리고, 여기선 창(open)만 제공 */
  if(inHubFrame){window.SJFeedback={open:open,close:close,name:siteName,framed:true};return}
  css();btn();sync();
  if(!KEY){addEventListener('hashchange',sync);setInterval(sync,1000)}
  blink();
}
if(!window.SJFeedback)window.SJFeedback={open:open,close:close,name:siteName};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
/* 공용 '새로고침' 버튼도 같이 붙임 (tour.js 없는 페이지 대비, 중복 로드 방지) */
(function(){try{if(window.SJRefresh||document.getElementById('sjrf-js'))return;var s=document.createElement('script');s.id='sjrf-js';s.src='/refresh/refresh.js?v=5';s.async=true;(document.head||document.documentElement).appendChild(s)}catch(e){}})();
