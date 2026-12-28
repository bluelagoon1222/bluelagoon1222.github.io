/* 주식 제안서 자동 구성 규칙: 위험도(투자성향·연령·주식 비중, 모두 선택 사항)와 투자 기간으로 종목과 비중을 정한다. 화면은 index.html, 계산은 이 파일.
   성향표·ETF 위험등급·변동성 계산은 연금 ETF 제안서의 규칙 파일(../etf-proposal/auto.js, window.AUTO)을 함께 쓴다.
   - 업종: 나라마다 상장사 시가총액 합계가 큰 업종부터 하나씩. 직접 고른 업종은 먼저, 두 종목까지 담는다.
   - 종목: 업종 안에서 시가총액 상위 3곳 가운데 지난 1년 주가(원화)가 가장 덜 흔들린 곳. 최근 수익률은 쓰지 않는다.
   - 위험등급: 국내 주식 2등급, 해외 주식 1등급(미래에셋증권 투자자유형 및 금융투자상품 위험도 분류표, 2026-12-28 확인).
     그래서 성장추구형에는 미국 종목 대신 국내 상장 미국 ETF를 담고, 위험중립형 이하와 1년 이내는 연금 쪽 규칙으로 ETF만 담는다.
   - 업종 수, 종목당 비중, 채권 ETF 비율, 변동성 한도는 이 도구가 정한 값이다. 바꿀 때는 SITES.md 설명과 index.html의 auto.js?v= 숫자도 같이 고친다. */
window.SAUTO=(()=>{
'use strict';
const A=window.AUTO;if(!A||!A.measure)return null;
const {LV,PD}=A,MAXN=10,TOP=3,THMAX=4,MIN=20;   // 종목 수 상한, 업종마다 보는 회사 수, 직접 고르는 업종 수, 종목을 담는 최소 주식 비중(%)
const RISK_DOC='미래에셋증권 투자자유형 및 금융투자상품 위험도 분류표',RISK_DAY='2026.12.28';

/* 국내 업종표: 코스피200·코스닥150 구성 종목(Finviz-Korea 저장소의 sectors.csv, 2026-12-28 옮김). 지주회사와 회사·계열사 주식(미래에셋증권·생명·벤처투자)은 뺐다 */
const KR={
  '반도체':'005930 000660 042700 000990 036930 240810 058470 039030 403870 319660 095340 440110 084370 131290 064760 031980 080220 357780 095610 067310 005290 098460 140860 089030 131970 323280 089970 030530 420770 183300 166090 232140 036540 036830 101490 083450 252990 281740 356860 074600 094170 102710 161580 059090 122640 425420 053610 046890',
  'IT·전자부품':'009150 066570 011070 007660 353200 034220 489790 007810 222800 178320 010170 078600 218410 043260 204270 065350 031330 213420 327260 171090 032500',
  '자동차':'005380 000270 012330 161390 018880 005850 007340 204320 073240 011210',
  '2차전지':'373220 006400 003670 066970 450080 020150 361610 086520 247540 127120 417200 137400 121600',
  '제약·바이오':'207940 068270 0126Z0 326030 128940 000100 009420 302440 008930 006280 069620 196170 028300 214450 087010 298380 000250 141080 310210 145020 214370 347850 237690 226950 214150 140410 068760 0009K0 950160 007390 475830 096530 039200 290650 195940 115180 445680 476830 491000 086450 950260 041830 458870 085660 456160 328130 041960 476060 048410 174900 052020',
  '은행·증권·보험':'105560 032830 055550 086790 000810 316140 138040 024110 005830 071050 323410 005940 016360 039490 377300 175330 029780 138930 088350 001450 031210 139130 003690 279570 003540',
  '방산·항공우주':'012450 079550 064350 272210 047810 099320 189300',
  '전력기기·에너지':'034020 010120 267260 298040 000500 001440 062040 052690 103590 336260 051600 112610 322000 229640 032820 083650 082920 119850 033100',
  '조선·기계':'329180 042660 009540 010140 443060 267270 241560 082740 017800 439260 071970 097230 014620 044490 023160 019210',
  '인터넷·SW·게임':'035420 018260 035720 307950 259960 064400 036570 022100 251270 012750 181710 462870 023590 263750 124500 293490 032190 093320 225570 079940 060250 052400',
  '철강·비철':'010130 005490 004020 103140 001430 295310',
  '정유·유틸리티':'015760 096770 010950 036460 018670 475150',
  '통신':'017670 030200 032640',
  '운송·물류':'011200 086280 003490 180640 028670 089860 020560 000120',
  '화학·소재':'051910 009830 010060 002380 011790 011780 011170 014680 457190 120110 298020 093370',
  '유통·음식료':'033780 003230 271560 004170 097950 023530 026960 004370 282330 007070 069960 139480 006040 008770 003380',
  '화장품·소비재':'278470 090430 021240 051900 161890 111770 192820 483650 383220 081660 002790 009970 257720 241710 251970',
  '건설·부동산':'000720 028050 047040 006360 375500 395400 294870 060370 038500 006730',
  '미디어·엔터':'352820 035250 030000 041510 035900 122870 035760 253450',
  '로봇·자동화':'454910 277810 108490 319400 058610 437730 388720 090710 090360 466100 056190 222080'};
/* 미국 업종: 네이버 증권의 세부 업종을 12개로 묶는다 */
const US={
  '반도체':['반도체','반도체 장비 및 테스트'],
  '소프트웨어·IT서비스':['소프트웨어','IT 서비스 및 컨설팅'],
  'IT 기기':['전화 및 소형 장치','컴퓨터 하드웨어','통신 및 네트워킹','전자 장비 및 부품'],
  '인터넷·미디어':['온라인 서비스','방송'],
  '소비·유통':['백화점','자동차 및 트럭 제조','주택 개조 제품 및 서비스 소매','레스토랑 및 바','호텔, 모텔 및 크루즈 라인','여가 및 오락시설'],
  '필수소비재':['식품 소매 및 유통','할인점','개인 생활 필수 용품','무알콜 음료','담배','식품 가공','양조업'],
  '헬스케어':['제약','의료 관리','첨단 의료 장비 및 기술','의료 장비, 물품 및 유통','의료 시설 및 서비스','생명 공학 및 의학 연구'],
  '금융':['은행','투자 은행 및 중개 서비스','소비자 대출','복합보험 및 중개인','손해보험','투자 관리 및 펀드 운영','전문 정보 서비스','금융, 상품 시장 운영 및 서비스 제공','생명 및 건강 보험'],
  '에너지':['오일, 가스 정제 및 마케팅','통합 오일 및 가스','오일, 가스 탐사 및 생산','오일 및 가스 수송 서비스','오일 관련 서비스 및 장비'],
  '산업재':['항공우주 및 방위','중장비 및 차량','지상 화물 및 물류','전기 부품 및 장비','산업용 기계 및 장비','건설 및 엔지니어링','배달, 우편, 항공 화물 및 육상 물류','소비재 대기업','환경 서비스 및 장비'],
  '전력·유틸리티':['전력 유틸리티','복합 유틸리티'],
  '통신':['무선 통신 서비스','통합 통신 서비스']};
const KOF={},UOF={};for(const g in KR)for(const c of KR[g].split(' '))KOF[c]=g;for(const g in US)for(const s of US[g])UOF[s]=g;
const PAY={V:'금융',MA:'금융',AXP:'금융',PYPL:'금융'};   // 네이버 분류가 다른 결제 회사
const SKIP=new Set('GOOG FOX BRK.A BRK-A TTE RY TD BMO BNS CM UBS MFC SLF BN BAM TRI ENB CNQ TRP SU CP CNI WCN SHOP SPOT RACE STLA FER CCEP CPNG MELI NU ONON'.split(' '));   // 같은 회사의 다른 주식, 미국에 상장한 외국 회사
/* 업종 이름표. 'KR|반도체' 꼴로 적는다 */
const KEYS=[...Object.keys(KR).map(g=>'KR|'+g),...Object.keys(US).map(g=>'US|'+g)],keyOf=(mk,g)=>mk+'|'+g;
function sectorOf(x){
  if(!x||x.et)return null;
  if(x.mk==='KR')return KOF[x.c]||null;
  if(x.mk!=='US'||SKIP.has(x.s)||/ADR|Units|우선주/.test(x.n))return null;
  return PAY[x.s]||UOF[x.sec]||null;
}
/* 회사 기준 위험등급. 국내 ETF는 운용사 등급을 확인한 것만 적고, 모르면 null */
const grade=x=>x.et?(x.mk==='KR'?A.G[x.c]||null:1):x.mk==='KR'?2:1;
/* 주식 비율. ETF는 연금 쪽 표, 없으면 분류 이름으로 본다. 모르면 null */
function eqOf(x){
  if(!x.et)return 1;
  if(x.mk==='KR'){const v=A.eqOf({c:x.c});if(v!=null)return v;if(/혼합|TDF|TRF/.test(x.n))return null;return/주식형|업종|원자재/.test(x.sec||'')?1:/채권형/.test(x.sec||'')?0:null}
  return null;
}
/* ---------- 조건 → 상한과 구성 방식. q={lv,age,eq,pd,mk:'both'|'kr'|'us',th:[업종]}. lv·age·eq는 넣은 것만, 비우면 null */
const usOk=q=>q.mk!=='kr'&&(q.lv==null||q.lv===4);   // 미국 종목(1등급)을 담아도 되는가
const caps=q=>{const l=[];if(q.lv!=null)l.push(['lv',LV[q.lv].cap]);if(q.age!=null)l.push(['age',A.ageCap(q.age)]);if(q.eq!=null)l.push(['eq',q.eq]);
  if(!l.length)l.push(['mid',base(q)]);if(q.pd!=null)l.push(['pd',PD[q.pd].cap]);return l};
const base=q=>LV[q.mk==='kr'?3:4].cap;   // 위험도를 비우면 담는 종목의 등급에 맞는 성향의 상한: 국내만이면 성장추구형, 미국이 들어가면 성장형
const cap=q=>Math.min(...caps(q).map(x=>x[1])),by=q=>{const m=cap(q);return caps(q).find(x=>x[1]===m)[0]};
/* 개별 종목을 담지 않는 까닭. 담으면 '' */
const why=q=>q.pd===0?'pd':q.lv!=null&&q.lv<3?'lv':cap(q)<MIN?'low':'';
const etfQ=q=>({type:'ps',lv:q.lv,pd:q.pd,strict:q.lv!=null,age:q.age,eq:q.eq,sat:'none',th:[]});
/* 이 조건에서 실제로 담을 수 있는 주식 비중의 최대 */
const reach=q=>why(q)?Math.min(cap(q),A.reach(etfQ(q))):cap(q);
/* 주식 E%를 나라별 종목 수, 국내 종목 비중, 미국 ETF 비중으로 나눈다 */
function split(q,E){
  if(q.mk==='both'){
    if(usOk(q)){const n=Math.min(MAXN/2,Math.floor(E/10));return{KR:n,US:n,stk:E,etf:0}}
    const f=5*Math.round(E/10);return{KR:Math.min(MAXN/2,(E-f)/5),US:0,stk:E-f,etf:f};   // 미국 몫은 국내 상장 S&P500 ETF로
  }
  if(q.mk==='us'&&!usOk(q))return{KR:0,US:0,stk:0,etf:E};
  const n=Math.min(MAXN,Math.floor(E/5));return{KR:q.mk==='kr'?n:0,US:q.mk==='us'?n:0,stk:E,etf:0};
}
/* 채권 몫. 20%까지는 한 가지로, 넘으면 두 가지로 나눈다. 1~3년은 만기가 짧은 쪽을 더 담는다 */
const bond=(pd,b)=>b<=0?{}:b<=20?{[pd===2?'agg':'short']:b}:A.round5(pd===2?{agg:.6,short:.4}:{short:.6,agg:.4},b);
/* 업종 순서와 업종마다 담을 수: 고른 업종 먼저 하나씩, 자리가 남으면 고른 업종에 하나 더, 나머지는 큰 업종부터 */
function seats(P,th,mk,n){
  const own=th.filter(k=>k.startsWith(mk+'|')&&P[mk].some(s=>s.k===k)).slice(0,n),o=new Map(own.map(k=>[k,1]));let left=n-own.length;
  for(const k of own)if(left>0){o.set(k,2);left--}
  for(const s of P[mk])if(left>0&&!o.has(s.k)){o.set(s.k,1);left--}
  return[...o];
}
/* 나라별 업종 목록: 3년 넘게 거래된 회사만, 업종 시가총액 합계가 큰 순서로 */
let PL=null,PK=null;   // 같은 목록이면 다시 세지 않는다
function pool(list){
  if(PK===list)return PL;const o={KR:{},US:{}};
  for(const x of list){if(x.p==null||!x.mc||!x.r||x.r['3Y']==null)continue;const g=sectorOf(x);if(g)(o[x.mk][g]=o[x.mk][g]||[]).push(x)}
  const P={};for(const mk in o)P[mk]=Object.keys(o[mk]).map(g=>{const l=o[mk][g].sort((a,b)=>b.mc-a.mc);return{k:keyOf(mk,g),g,l,sum:l.reduce((s,x)=>s+x.mc,0)}}).sort((a,b)=>b.sum-a.sum);
  PK=list;return PL=P;
}

/* ---------- 주간 종가(배당 제외) → 원화 주간 수익률
   주간 종가는 마지막 날에서 7일씩 거꾸로 묶은 값이다. 국내는 추석처럼 하루도 안 열린 주가 빠져 있어 KODEX 200의 거래일로 자리를 맞추고 앞 주 값으로 채운다 */
const dayN=s=>Date.parse(s.slice(0,4)+'-'+s.slice(-5,-3)+'-'+s.slice(-2))/864e5;
function calendar(j){let d=dayN(j.d0);const o=[d];for(const g of j.dd)o.push(d+=g);return o}
function fxOf(j){const c=calendar(j);return d=>{let a=0,b=c.length-1;while(a<b){const m=(a+b+1)>>1;if(c[m]<=d)a=m;else b=m-1}return j.px[a]}}
function week(x,sp,X,ref){
  if(!sp||!sp.c||!sp.d0||!x.d||x.cur!=='KRW'&&x.cur!=='USD')return null;
  const end=dayN(x.d),n=Math.floor((end-dayN(sp.d0))/7)+1,at=[];
  if(x.mk==='KR'){const s=new Set();for(const d of X.days)if(d<=end)s.add(Math.floor((end-d)/7));for(let i=n-1;i>=0;i--)if(s.has(i))at.push(i)}else for(let i=n-1;i>=0;i--)at.push(i);
  if(at.length!==sp.c.length)return null;   // 자료가 끊겨 날짜를 맞출 수 없음
  const v=new Array(n).fill(null);at.forEach((b,k)=>{v[n-1-b]=sp.c[k]});for(let i=1;i<n;i++)if(v[i]==null)v[i]=v[i-1];
  if(x.cur==='USD')for(let i=0;i<n;i++)v[i]*=X.fx(end-7*(n-1-i));
  const m=new Map();for(let i=1;i<n;i++)m.set(ref-7*(n-1-i),v[i]/v[i-1]-1);
  return m;
}
/* 지난 1년(52주) 동안 흔들린 정도 */
const shake=m=>{const a=[...m.keys()].sort((x,y)=>x-y).slice(-52).map(k=>m.get(k)),v=a.reduce((x,y)=>x+y,0)/a.length;return Math.sqrt(a.reduce((x,y)=>x+(y-v)*(y-v),0)/(a.length-1))};
/* X = {list, get(종목)→자료, spark(종목들), sparkOf(종목)→주간 종가, load(코드)→일별 가격, ref:'기준일'} */
async function ready(X,usd){
  const[k,u]=await Promise.all([X.load('069500'),usd?X.load('USDKRW'):null]);
  X.days=calendar(k);if(u)X.fx=fxOf(u);
}
const fail=m=>{throw Object.assign(new Error(m),{rule:true})};

/* 자동 구성 → {mode:'stk'|'etf',items:[{s,w}],role:{종목:{mk,g,n:업종 안 순번}|{k:ETF 종류}},cand:{종목:[같은 업종 상위 종목]},st,ref:{ws,st}|null,
   why:ETF로만 담은 까닭('pd'|'lv'|'low'|'vol') 또는 '',out:[넣지 못한 업종]}. st.div = 분배금까지 넣어 계산함
   ref = 주식 비중은 같고 대표지수 ETF로만 담은 구성(견줘 보이는 용도) */
async function plan(q,X){
  const M={};for(const x of X.list)if(x.et&&x.mk==='KR'&&x.ei&&(A.RO[x.c]))M[x.c]={c:x.c,lst:x.ei.lst,aum:x.ei.aum,dc:x.ei.dc,ps:'ok',s:x.s};
  const asEtf=async()=>{const r=await A.plan(etfQ(q),M,X.load),sy=c=>M[c].s;return{mode:'etf',items:r.items.map(i=>({s:sy(i.c),w:i.w})),role:Object.fromEntries(r.items.map(i=>[sy(i.c),{k:r.role[i.c]}])),cand:{},st:{...r.st,div:true},ref:null,why:why(q)||'vol',out:q.th||[]}};
  if(why(q))return asEtf();
  const P=pool(X.list),th=q.th||[],top=split(q,cap(q)),ref=dayN(X.ref),R={},vol={},pick={KR:[],US:[]};
  await ready(X,q.mk!=='kr');
  const etf=k=>{const c=A.top(k,{...etfQ(q),strict:false},M);return c?M[c].s:null},E={kr:etf('kr'),us:etf('us'),agg:etf('agg'),short:etf('short')};
  const rd=async l=>{await X.spark(l);for(const s of l)if(R[s]===undefined){R[s]=week(X.get(s),X.sparkOf(s),X,ref);if(R[s]&&R[s].size>=156)vol[s]=shake(R[s]);else R[s]=null}};
  const plans=['KR','US'].map(mk=>[mk,seats(P,th,mk,top[mk])]),best=new Map();
  await rd([...plans.flatMap(([mk,l])=>l.flatMap(([k])=>P[mk].find(s=>s.k===k).l.slice(0,TOP).map(x=>x.s))),...Object.values(E).filter(Boolean)]);
  const choose=async(mk,k)=>{   // 업종 안 상위 3곳을 덜 흔들린 순서로. 가격 자료가 끊긴 회사는 건너뛰고 다음 회사를 본다
    if(best.has(k))return best.get(k);const l=P[mk].find(s=>s.k===k).l;let ok=l.slice(0,TOP).filter(x=>R[x.s]);
    for(let i=TOP;ok.length<TOP&&i<l.length&&i<TOP+4;i++){await rd([l[i].s]);if(R[l[i].s])ok.push(l[i])}
    const v=[...ok].sort((a,b)=>vol[a.s]-vol[b.s]);best.set(k,v);return v};
  if(!E.agg&&!E.short)fail('조건에 맞는 채권 ETF를 찾지 못했습니다');
  for(const need of ['agg','short','us','kr'])if(E[need]&&!R[E[need]])E[need]=null;
  const lim=q.lv==null?Infinity:LV[q.lv].vol;
  for(let e=cap(q);e>=MIN;e-=5){
    const sp=split(q,e),role={},cand={},ids={KR:[],US:[]};
    if(sp.etf&&!E.us)fail('조건에 맞는 미국 지수 ETF를 찾지 못했습니다');
    for(const mk of ['KR','US'])for(const[k,n]of seats(P,th,mk,sp[mk])){const v=await choose(mk,k);v.slice(0,n).forEach((x,i)=>{ids[mk].push(x.s);role[x.s]={mk,g:k.slice(3),n:i};cand[x.s]=P[mk].find(s=>s.k===k).l.filter(y=>v.includes(y)).map(y=>y.s)})}
    const all=[...ids.KR,...ids.US],n=all.length;if(!n&&!sp.etf)fail('조건에 맞는 종목을 찾지 못했습니다');
    const w={},b=n?Math.floor(sp.stk/n):0,mix=[];for(let i=0;i<Math.max(ids.KR.length,ids.US.length);i++)for(const mk of ['KR','US'])if(ids[mk][i])mix.push(ids[mk][i]);
    mix.forEach((s,i)=>{w[s]=b+(i<sp.stk-b*n?1:0)});   // 1% 단위로 똑같이, 남는 1%는 큰 업종부터 나라를 번갈아
    const tail={};if(sp.etf){tail[E.us]=sp.etf;role[E.us]={k:'us'}}
    const bd=bond(q.pd,100-e);for(const k in bd){const s=E[k]||E.agg||E.short;tail[s]=(tail[s]||0)+bd[k];role[s]={k:s===E.agg?'agg':'short'}}
    const ws={...w,...tail},st=A.measure(ws,R,ref);
    if(!(st.vol<=lim))continue;
    const rw={},add=(s,v)=>{if(s&&v)rw[s]=(rw[s]||0)+v},ix=q.mk==='kr'?{kr:e}:q.mk==='us'?{us:e}:{us:sp.etf||e/2,kr:sp.etf?sp.stk:e/2};for(const k in ix)add(E[k],ix[k]);for(const k in bd)add(E[k]||E.agg||E.short,bd[k]);
    const full=Math.abs(Object.values(rw).reduce((x,y)=>x+y,0)-100)<1e-9;
    return{mode:'stk',items:[...all,...Object.keys(tail)].map(s=>({s,w:ws[s]})),role,cand,st,ref:full&&n?{ws:rw,st:A.measure(rw,R,ref)}:null,why:'',out:th.filter(k=>!all.some(s=>keyOf(role[s].mk,role[s].g)===k))};
  }
  return asEtf();   // 변동성 한도 안에서는 종목을 담을 수 없는 경우
}
/* 지금 비중으로 다시 계산. ws={종목:%}. 계산할 수 없는 종목이 있으면 {miss:[종목]} */
async function stat(ws,X){
  const l=Object.keys(ws);await Promise.all([ready(X,l.some(s=>X.get(s)&&X.get(s).cur==='USD')),X.spark(l)]);
  const R={},miss=[],ref=dayN(X.ref);for(const s of l){const x=X.get(s);R[s]=x&&week(x,X.sparkOf(s),X,ref);if(!R[s])miss.push(s)}
  return miss.length?{miss}:A.measure(ws,R,ref);
}
/* 이 구성이 맞는 가장 낮은 투자성향. 등급·주식 비중·변동성을 함께 본다. over = 성장형 기준도 넘는가 */
function need(gs,eq,vol){const g=Math.min(...gs),i=LV.findIndex(l=>l.cap>=eq-1e-9&&l.g<=g&&!(vol>l.vol));return{lv:i<0?4:i,over:i<0}}
return{A,KEYS,THMAX,TOP,MAXN,MIN,RISK_DOC,RISK_DAY,sectorOf,grade,eqOf,usOk,cap,by,base,why,etfQ,reach,split,seats,pool,plan,stat,need};
})();
