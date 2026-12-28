/* 자동 구성 규칙: 위험도(투자성향·연령·주식·금 비중, 모두 선택 사항)와 투자 기간으로 ETF와 비중을 정한다. 화면은 index.html, 계산은 이 파일.
   - 최근 수익률은 고르는 기준에 쓰지 않는다. 과거 변동성과 최대 하락만 계산해 보여 준다.
   - 주식·금 상한은 넣은 기준 가운데 가장 낮은 값을 따른다. 위험도를 모두 비우면 가운데 값(MID)으로 한다.
   - 성향별 상한(cap)은 미래에셋증권 DC·IRP 투자 가이드 2026년 11월판 12쪽 로보어드바이저 성향별 주식 비중.
   - 연령별 상한(ageCap)은 100에서 나이를 뺀 값. 널리 쓰는 경험칙이며 회사 기준이 아니다.
   - 허용 위험등급(g)은 미래에셋증권 간이투자설명서의 투자성향별 상품 위험등급 표(안정형 6, 안정추구형 5, 위험중립형 4, 성장추구형 2·3, 성장형 1).
   - 섹터·액티브(SAT)는 주식·금의 절반까지만 섞는다. 직접 고르지 않으면 기술주·반도체 쏠림을 줄이는 BASE 순서로 넣는다.
   - 기간별 상한과 변동성 한도, 종류별 비율은 이 도구가 정한 값이다. 바꿀 때는 SITES.md 설명도 같이 고친다.
   - 주식 제안서(stock-proposal/auto.js)도 이 파일의 성향표·위험등급·계산을 함께 쓴다. 이름을 바꾸면 그쪽도 고친다.
   - 이 파일을 고치면 두 제안서 index.html의 auto.js?v= 숫자를 올린다(브라우저가 예전 파일을 쓰지 않게). */
window.AUTO=(()=>{
'use strict';
const LV=[
  {k:'안정형',cap:20,vol:4,g:6},
  {k:'안정추구형',cap:35,vol:7,g:5},
  {k:'위험중립형',cap:50,vol:10,g:4},
  {k:'성장추구형',cap:65,vol:14,g:2},
  {k:'성장형',cap:80,vol:18,g:1}];
const PD=[{k:'1년 이내',cap:20},{k:'1~3년',cap:50},{k:'3년 이상',cap:100}];
const GUIDE='미래에셋증권 DC·IRP 투자 가이드(2026년 11월)';
const MID=LV[2].cap,RISK=70;   // 위험도를 비웠을 때의 주식·금 비중, 퇴직연금 위험자산 한도

/* 종류별 후보. eq = ETF 안의 주식·금 비율. t = 종류 이름, y = 맡은 역할 */
const ROLE={
  us:{eq:1,t:'미국 대표지수(S&P500)',y:'미국 대형주 500개에 나눠 담는 주식 부분의 중심',c:['360750','379800','360200','379780']},
  kr:{eq:1,t:'국내 대표지수(코스피200)',y:'국내 대표 200종목. 원화 자산이라 달러 쏠림을 줄임',c:['069500','102110','278530','148020','105190']},
  nq:{eq:1,t:'미국 기술주(나스닥100)',y:'미국 기술주를 더해 성장 부분을 맡음',c:['133690','379810','367380','368590']},
  gold:{eq:1,t:'금 현물',y:'주식·채권과 다른 자산을 더해 쏠림을 줄임',c:['411060','0072R0']},
  us50:{eq:.5,t:'미국 주식·단기국채 50:50',y:'S&P500과 미국 단기국채를 절반씩 담음',c:['438080']},
  kr50:{eq:.5,t:'국내 주식·미국 국채 50:50',y:'코스피200과 미국 국채를 절반씩 담음',c:['284430']},
  trf50:{eq:.5,t:'선진국 주식·국내 채권 50:50',y:'선진국 주식과 국내 채권을 절반씩 담음',c:['329660']},
  trf30:{eq:.3,t:'선진국 주식·국내 채권 30:70',y:'선진국 주식 30%와 국내 채권 70%를 담음',c:['329650']},
  div30:{eq:.3,t:'국내 배당주·국고채 30:70',y:'국내 배당성장주 30%와 국고채 70%를 담음',c:['237370']},
  agg:{eq:0,t:'국내 종합채권',y:'국내 우량 채권에 넓게 나눠 담아 이자 수익을 맡음',c:['273130','385540','356540','451540']},
  ktb10:{eq:0,t:'국고채 10년',y:'만기가 긴 국채. 금리가 내리면 값이 오르고 오르면 내림',c:['471230','365780']},
  short:{eq:0,t:'단기채권',y:'만기가 짧은 채권으로 값의 흔들림을 줄임',c:['214980','157450','153130','272580','190620','385550']},
  money:{eq:0,t:'초단기 금리',y:'초단기 금리를 따라가 값의 흔들림이 가장 작음',c:['488770','459580','455890','449170','487340']}};
/* 섹터·액티브 후보. s = 묶음: calm 쏠림 줄이기, grow 성장 업종, act 액티브, area 나라. k = 화면에 붙이는 이름표 */
const SAT={
  udiv:{s:'calm',k:'배당',t:'미국 배당주',y:'오래 배당해 온 미국 기업 100개. 기술주 비중이 작아 쏠림을 줄임',c:['458730','402970']},
  uhc:{s:'calm',k:'섹터',t:'미국 헬스케어',y:'미국 제약·의료 대형주. 기술주와 다르게 움직여 쏠림을 줄임',c:['453640']},
  kdiv:{s:'calm',k:'배당',t:'국내 고배당주',y:'배당이 많은 국내 기업. 코스피200의 반도체 쏠림을 줄임',c:['161510','279530']},
  reit:{s:'calm',k:'리츠',t:'국내 리츠·인프라',y:'부동산·인프라의 임대료와 이용료가 수익원',c:['329200']},
  utech:{s:'grow',k:'섹터',t:'미국 빅테크',y:'미국 대형 기술주 10개 안팎에 집중',c:['381170','465580']},
  usemi:{s:'grow',k:'섹터',t:'미국 반도체',y:'미국 상장 반도체 기업에 집중',c:['381180','390390']},
  ksemi:{s:'grow',k:'섹터',t:'국내 반도체',y:'국내 반도체 기업에 집중. 코스피200과 겹치는 종목이 많음',c:['396500','091160']},
  kdef:{s:'grow',k:'섹터',t:'방산·우주',y:'국내 방위산업·항공우주 기업에 집중',c:['449450','463250']},
  ship:{s:'grow',k:'섹터',t:'조선·해운',y:'국내 조선·해운 기업에 집중',c:['441540']},
  nuke:{s:'grow',k:'섹터',t:'원자력·전력기기',y:'국내 원자력·전력기기 기업에 집중',c:['434730','433500']},
  kfin:{s:'grow',k:'섹터',t:'국내 은행',y:'국내 은행·금융지주에 집중',c:['466940','091170']},
  batt:{s:'grow',k:'섹터',t:'2차전지',y:'국내 2차전지 기업에 집중',c:['305720','305540']},
  auto:{s:'grow',k:'섹터',t:'자동차',y:'국내 자동차·부품 기업에 집중',c:['091180']},
  kbio:{s:'grow',k:'섹터',t:'국내 바이오',y:'국내 제약·바이오 기업에 집중',c:['364970','244580']},
  aai:{s:'act',k:'액티브',t:'글로벌 AI 액티브',y:'운용사가 AI 관련 종목을 직접 고름',c:['456600','466950']},
  robo:{s:'act',k:'액티브',t:'국내 로봇 액티브',y:'운용사가 국내 로봇 관련 종목을 직접 고름',c:['445290']},
  aus:{s:'act',k:'액티브',t:'미국 S&P500 액티브',y:'S&P500을 기준으로 운용사가 종목과 비중을 조절',c:['426020']},
  anq:{s:'act',k:'액티브',t:'미국 나스닥100 액티브',y:'나스닥100을 기준으로 운용사가 종목과 비중을 조절',c:['426030']},
  akr:{s:'act',k:'액티브',t:'코스피 액티브',y:'코스피를 기준으로 운용사가 종목과 비중을 조절',c:['385720']},
  adiv:{s:'act',k:'액티브',t:'국내 배당 액티브',y:'운용사가 국내 배당주를 직접 고름',c:['441800']},
  jp:{s:'area',k:'나라',t:'일본(니케이225)',y:'일본 대표 기업 225개',c:['241180']},
  ind:{s:'area',k:'나라',t:'인도(니프티50)',y:'인도 대표 기업 50개',c:['453810','453870']},
  cn:{s:'area',k:'나라',t:'중국 기술주(항셍테크)',y:'홍콩에 상장된 중국 기술 기업에 집중',c:['371160']}};
for(const r in SAT)SAT[r].eq=1;
const BASE=['udiv','uhc','kdiv'],SATMAX=4;
const ALL={...ROLE,...SAT},EQ={},RO={};for(const r in ALL)for(const c of ALL[r].c){EQ[c]=ALL[r].eq;RO[c]=r}
const PLAIN=['us','kr','nq','gold',...Object.keys(SAT)];   // 이 밖의 종류는 DC·IRP에서 100% 담을 수 있는 ETF만 쓴다

/* 위험등급: 운용사 공식 자료에서 확인한 값만 적는다(확인일 GD). 자료를 못 찾은 ETF는 후보에 넣지 않는다.
   TIGER·PLUS=간이투자설명서, KODEX·ACE·RISE·TIME·HANARO=상품 페이지, 459580=월간 운용보고서(2025-07-31)·운용사 뉴스룸, 0072R0=회사 DC·IRP 가이드 */
const GD='2026-12-27',GDL='2026.12.27~28';   // GD는 6개월 알림의 기준(가장 이른 날), GDL은 화면에 적는 날짜
const G={'360750':2,'133690':2,'102110':2,'0072R0':2,'451540':5,'157450':6,'272580':6,'449170':6,
  '379800':2,'069500':2,'278530':2,'379810':2,'284430':4,'329660':4,'329650':5,'237370':5,'273130':5,'471230':5,'214980':6,'153130':6,'488770':5,'459580':4,
  '360200':2,'367380':2,'411060':2,'105190':2,'438080':4,'356540':5,'365780':4,'190620':6,'487340':5,
  '379780':2,'148020':2,'368590':2,'385540':5,'385550':6,'455890':5,
  /* 섹터·액티브(2026-12-28 확인) */
  '458730':2,'402970':3,'453640':2,'161510':2,'279530':3,'329200':3,'381170':2,'465580':2,'381180':1,'390390':1,'396500':1,'091160':1,
  '449450':2,'463250':2,'441540':1,'434730':1,'433500':1,'466940':2,'091170':1,'305720':1,'305540':1,'091180':2,'364970':1,'244580':2,
  '456600':2,'466950':2,'445290':2,'426020':2,'426030':1,'385720':2,'441800':2,'241180':2,'453810':2,'453870':2,'371160':1};

/* 편입 비율이 최근에 바뀐 혼합형은 옛 가격이 지금보다 덜 흔들려 보인다. 지금 비율로 섞어 다시 계산한다 */
const LOOK={'438080':[['360200',.5],['329750',.5]],'438100':[['367380',.5],['329750',.5]],'284430':[['069500',.5],['305080',.5]],'435420':[['133690',.5],['302190',.5]]};

const MIXW={us:.45,kr:.25,nq:.15,gold:.15};
const SAFE=[{money:.6,short:.4},{short:.5,agg:.3,money:.2},{agg:.4,ktb10:.3,short:.3}];
/* 주식·금 상한을 정하는 기준: 넣은 것만 모아 가장 낮은 값을 따른다. pd가 없으면 기간을 빼고 본다 */
const ageCap=a=>Math.max(0,Math.min(LV[4].cap,Math.floor((100-a)/5)*5));
const caps=q=>{const l=[];if(q.lv!=null)l.push(['lv',LV[q.lv].cap]);if(q.age!=null)l.push(['age',ageCap(q.age)]);if(q.eq!=null)l.push(['eq',q.eq]);
  if(!l.length)l.push(['mid',MID]);if(q.pd!=null)l.push(['pd',PD[q.pd].cap]);return l};
const cap=q=>Math.min(...caps(q).map(x=>x[1]));
const by=q=>{const m=cap(q);return caps(q).find(x=>x[1]===m)[0]};   // 상한을 정한 기준. 같으면 앞의 것
/* 위험 부분, 안전 부분, 위험 부분의 최대 비중 */
function sleeves(q){
  if(q.strict&&q.lv===0)return[{},q.pd===0?{money:.6,short:.4}:{short:.6,money:.4},0];
  const safe=q.pd===2&&cap(q)<=LV[0].cap?SAFE[1]:SAFE[q.pd];   // 주식·금이 20% 이하면 오래 맡겨도 긴 채권을 덜 담는다
  if(q.strict&&q.lv===1)return[{trf30:.7,div30:.3},safe,[40,60,70][q.pd]];
  if(q.strict&&q.lv===2)return[{trf50:.4,us50:.4,kr50:.2},safe,90];
  return[MIXW,safe,100];
}
/* 실제로 담을 수 있는 최대: 고른 등급의 혼합형으로 채울 수 있는 만큼, DC·IRP는 위험자산 한도까지 */
const reach=q=>{const[rk,,mx]=sleeves(q),ks=Object.keys(rk),t=ks.reduce((s,r)=>s+rk[r],0)||1,plain=ks.some(r=>PLAIN.includes(r));
  return Math.min(cap(q),Math.round(ks.reduce((s,r)=>s+rk[r]/t*ROLE[r].eq,0)*mx*10)/10,plain&&q.type==='dc'?RISK:100)};
/* 섹터·액티브를 넣을 수 있는 조건인가: 1년 이내이거나, 맞는 등급만 담는 위험중립형 이하면 넣지 않는다 */
const satOk=q=>q.pd!==0&&!(q.strict&&q.lv!=null&&q.lv<3);
const satAsk=q=>q.sat==='auto'?BASE:q.sat==='pick'?(q.th||[]).filter(r=>SAT[r]).slice(0,SATMAX):[];
const satList=q=>satOk(q)?satAsk(q):[];
/* 주식·금이 m%일 때 섹터·액티브 n종류의 [넣는 종류 수, 종류마다 %]. 주식·금 20%부터, 절반을 넘지 않게 5%씩. 65% 이상이고 절반 안이면 10%씩 */
const satW=(n,m)=>{if(m<20)return[0,0];n=Math.min(n,Math.floor(m/10));return[n,m>=65&&n*20<=m?10:5]};
/* 위험등급(gs)과 주식·금 비중(eq)으로 본, 이 구성이 맞는 가장 낮은 투자성향 */
const need=(gs,eq)=>{const g=Math.min(...gs),i=LV.findIndex(l=>l.cap>=eq-1e-9&&l.g<=g);return i<0?4:i};
const dayNow=()=>Math.floor((Date.now()+324e5)/864e5);   // 한국 날짜
const dayOf=s=>Date.UTC(+s.slice(0,4),+s.slice(-4,-2)-1,+s.slice(-2))/864e5;
const ymd=d=>new Date(d*864e5).toISOString().slice(0,10);

/* ---------- 가격 → 주간 수익률(분배금 포함) */
function weekly(j){
  const wk=[],dv={};let d=dayOf(j.d0.replace(/-/g,'')),tr=1;
  for(const [i,a] of j.dv||[])dv[i]=(dv[i]||0)+a;
  for(let i=0;i<j.px.length;i++){
    if(i){d+=j.dd[i-1];tr*=(j.px[i]+(dv[i]||0))/j.px[i-1]}
    const fri=d+(11-(d+3)%7)%7,l=wk[wk.length-1];   // 그 주 금요일로 묶고 마지막 값만 남긴다
    if(l&&l[0]===fri){l[1]=tr;l[2]=d}else wk.push([fri,tr,d]);
  }
  const m=new Map();for(let i=1;i<wk.length;i++)m.set(wk[i][0],wk[i][1]/wk[i-1][1]-1);
  m.day=new Map(wk.map(x=>[x[0],x[2]]));   // 금요일 → 그 주 마지막 거래일(금요일이 휴장일이면 다르다). 화면에 날짜를 적을 때 쓴다
  return m;
}
/* load(code) → 가격 자료. 자료가 없으면 {missing:true} 오류를 던진다 */
function book(load){
  const mem={};
  const one=c=>mem[c]||(mem[c]=load(c).then(weekly).catch(e=>{delete mem[c];throw e}));
  return async c=>{
    if(!LOOK[c])return one(c);
    const L=await Promise.all(LOOK[c].map(([x])=>one(x))),m=new Map();
    for(const k of L[0].keys())if(L.every(z=>z.has(k)))m.set(k,LOOK[c].reduce((s,[,w],i)=>s+w*L[i].get(k),0));
    m.day=L[0].day;return m;
  };
}
/* ---------- 변동성·최대 하락: 최근 156주 */
const sd=a=>{const m=a.reduce((x,y)=>x+y,0)/a.length;return Math.sqrt(a.reduce((x,y)=>x+(y-m)*(y-m),0)/(a.length-1))};
function measure(ws,R,now){
  const cs=Object.keys(ws),ks=[...R[cs[0]].keys()].filter(k=>k<=now&&cs.every(c=>R[c].has(k))).sort((a,b)=>a-b).slice(-156),n=ks.length;
  if(n<52)return{n};
  const p=ks.map(k=>cs.reduce((s,c)=>s+ws[c]/100*R[c].get(k),0));
  let a=1,A=0,q=0;for(let i=n-1;i>=0;i--){A+=a;q+=a*p[i]*p[i];a*=.94}
  const vol=Math.max(sd(p.slice(-52)),sd(p),Math.sqrt(q/A))*Math.sqrt(52)*100;   // 최근 1년·3년·최근 가중 가운데 가장 큰 값
  let e=1,hi=1,hd=ks[0]-7,mdd=0,d0=hd,d1=hd;
  p.forEach((r,i)=>{e*=1+r;if(e>hi){hi=e;hd=ks[i]}const x=e/hi-1;if(x<mdd){mdd=x;d0=hd;d1=ks[i]}});
  const day=R[cs[0]].day,at=k=>ymd(day&&day.get(k)||k);
  return{n,vol,mdd:mdd*100,d0:at(d0),d1:at(d1),from:at(ks[0]-7),to:at(ks[n-1])};
}
/* 5% 단위로 나눈다: 버림 뒤 남은 5%를 소수점이 큰 순서로 하나씩 */
function round5(p,total){
  const ks=Object.keys(p),raw=ks.map(k=>p[k]*total/5),fl=raw.map(x=>Math.floor(x+1e-9));
  const need=Math.round(total/5)-fl.reduce((a,b)=>a+b,0),fr=raw.map((x,i)=>Math.round((x-fl[i])*1e9));
  ks.map((_,i)=>i).sort((a,b)=>fr[b]-fr[a]||a-b).slice(0,need).forEach(i=>fl[i]++);
  const o={};ks.forEach((k,i)=>{if(fl[i]>0)o[k]=fl[i]*5});return o;
}
/* 조건을 통과한 후보를 순자산이 큰 순서로 */
function cands(role,q,M,now){
  const dc=q.type==='dc',min=q.strict?LV[q.lv].g:1;
  return ALL[role].c.filter(c=>{const e=M[c];if(!e||!e.lst||(now-dayOf(e.lst))/365.25<3||!(e.aum>=500)||!(G[c]>=min))return false;
    return dc?(PLAIN.includes(role)?e.dc==='risk'||e.dc==='safe':e.dc==='safe'):e.ps==='ok'}).sort((a,b)=>M[b].aum-M[a].aum);
}
const top=(role,q,M,now)=>cands(role,q,M,now||dayNow())[0]||null;   // 고르는 화면에서 미리 보여 줄 ETF
const fail=m=>{throw Object.assign(new Error(m),{rule:true})};   // 자료 문제가 아니라 규칙에 맞는 답이 없는 경우
const norm=p=>{const s=Object.values(p).reduce((a,b)=>a+b,0),o={};for(const k in p)o[k]=p[k]/s;return o};

/* 자동 구성. q={type:'dc'|'ps',lv:0~4|null,pd:0~2,strict,age:나이|null,eq:%|null,sat:'auto'|'pick'|'none',th:[종류]}
   → {items:[{c,w}],role:{코드:종류},cand:{코드:후보 수},st,out:[고른 종류 가운데 넣지 못한 것],
      ref:{ws,st}|null = 주식·금 비중은 같고 섹터·액티브만 뺀 구성(효과를 견줘 보이는 용도)}
   lv가 null이면 등급 제한(strict)과 변동성 한도를 쓰지 않는다 */
async function plan(q,M,load,now){
  now=now||dayNow();
  const get=book(load);let [rk,sf,mx]=sleeves(q);
  const pick={},cand={},R={},want=satList(q);
  await Promise.all([...Object.keys(rk),...want,...Object.keys(sf)].map(async r=>{
    const L=cands(r,q,M,now);
    for(const c of L){try{R[c]=await get(c)}catch(e){if(e&&e.missing)continue;throw e}pick[r]=c;cand[c]=L.length;break}
  }));
  const keep=p=>{const o={};for(const r in p)if(pick[r])o[r]=p[r];return Object.keys(o).length?norm(o):null};
  rk=keep(rk)||{};sf=keep(sf);if(!Object.keys(rk).length)mx=0;
  if(!sf)fail('조건에 맞는 채권·금리형 ETF를 찾지 못했습니다');
  const have=want.filter(r=>pick[r]),lim=cap(q),vl=q.lv==null?Infinity:LV[q.lv].vol;
  for(let m=mx;m>=0;m-=5){
    const role={},first=Object.keys(sf)[0],[n,w]=satW(have.length,m),sat=have.slice(0,n),low=m<100?round5(100-m>10?sf:{[first]:1},100-m):{};
    const mix=(...ps)=>{const o={};for(const part of ps)for(const r in part){o[pick[r]]=(o[pick[r]]||0)+part[r];role[pick[r]]=r}return o};
    const old=n?mix(m?round5(rk,m):{},low):null;for(const c in role)delete role[c];
    const d=mix(m?round5(rk,m-n*w):{},Object.fromEntries(sat.map(r=>[r,w])),low);
    const cs=Object.keys(role);
    if(cs.reduce((s,c)=>s+d[c]*EQ[c],0)>lim+1e-9)continue;
    if(q.type==='dc'&&cs.reduce((s,c)=>s+(M[c].dc==='risk'?d[c]:0),0)>RISK)continue;
    const st=measure(d,R,now);
    if(!(st.vol<=vl))continue;
    // 숫자로만 된 코드는 객체에서 순서가 바뀌므로 종류 순서로 다시 놓는다
    const ord=[...Object.keys(rk),...sat,...Object.keys(sf)];
    cs.sort((a,b)=>ord.indexOf(role[a])-ord.indexOf(role[b]));
    return{items:cs.map(c=>({c,w:d[c]})),role,cand:Object.fromEntries(cs.map(c=>[c,cand[c]])),st,out:q.sat==='pick'?satAsk(q).filter(r=>!sat.includes(r)):[],ref:old?{ws:old,st:measure(old,R,now)}:null};
  }
  fail('조건에 맞는 구성을 만들지 못했습니다');
}
/* 지금 비중으로 다시 계산. ws={코드:%} */
async function stat(ws,load,now){
  const get=book(load),R={},miss=[];
  await Promise.all(Object.keys(ws).map(async c=>{try{R[c]=await get(c)}catch(e){if(e&&e.missing)miss.push(c);else throw e}}));
  return miss.length?{miss}:measure(ws,R,now||dayNow());
}
/* ETF 안의 주식·금 비율. 알 수 없으면 null */
const eqOf=e=>EQ[e.c]!=null?EQ[e.c]:['국내주식','해외주식','원자재','리츠','커버드콜'].includes(e.cls)?1:['채권','금리형'].includes(e.cls)?0:null;
return{LV,PD,ROLE:ALL,SAT,BASE,SATMAX,RO,G,GD,GDL,GUIDE,LOOK,MID,ageCap,cap,by,reach,need,plan,stat,eqOf,satOk,satAsk,satList,satW,top,measure,round5,dayNow,dayOf};
})();
