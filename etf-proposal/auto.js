/* 자동 구성 규칙: 위험도(투자성향·연령·주식·금 비중, 모두 선택 사항)와 투자 기간으로 ETF와 비중을 정한다. 화면은 index.html, 계산은 이 파일.
   - 최근 수익률은 고르는 기준에 쓰지 않는다. 과거 변동성과 최대 하락만 계산해 보여 준다.
   - 주식·금 상한은 넣은 기준 가운데 가장 낮은 값을 따른다. 위험도를 모두 비우면 가운데 값(MID)으로 한다.
   - 성향별 상한(cap)은 미래에셋증권 DC·IRP 투자 가이드 2026년 11월판 12쪽 로보어드바이저 성향별 주식 비중.
   - 연령별 상한(ageCap)은 100에서 나이를 뺀 값. 널리 쓰는 경험칙이며 회사 기준이 아니다.
   - 허용 위험등급(g)은 미래에셋증권 간이투자설명서의 투자성향별 상품 위험등급 표(안정형 6, 안정추구형 5, 위험중립형 4, 성장추구형 2·3, 성장형 1).
   - 기간별 상한과 변동성 한도, 종류별 비율은 이 도구가 정한 값이다. 바꿀 때는 SITES.md 설명도 같이 고친다. */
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
const EQ={},RO={};for(const r in ROLE)for(const c of ROLE[r].c){EQ[c]=ROLE[r].eq;RO[c]=r}
const PLAIN=['us','kr','nq','gold'];   // 이 밖의 종류는 DC·IRP에서 100% 담을 수 있는 ETF만 쓴다

/* 위험등급: 운용사 공식 자료에서 확인한 값만 적는다(확인일 GD). 자료를 못 찾은 ETF는 후보에 넣지 않는다.
   TIGER=간이투자설명서, KODEX·ACE·RISE=상품 페이지, 459580=월간 운용보고서(2025-07-31)·운용사 뉴스룸, 0072R0=회사 DC·IRP 가이드 */
const GD='2026-12-27';
const G={'360750':2,'133690':2,'102110':2,'0072R0':2,'451540':5,'157450':6,'272580':6,'449170':6,
  '379800':2,'069500':2,'278530':2,'379810':2,'284430':4,'329660':4,'329650':5,'237370':5,'273130':5,'471230':5,'214980':6,'153130':6,'488770':5,'459580':4,
  '360200':2,'367380':2,'411060':2,'105190':2,'438080':4,'356540':5,'365780':4,'190620':6,'487340':5,
  '379780':2,'148020':2,'368590':2,'385540':5,'385550':6,'455890':5};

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
    if(l&&l[0]===fri)l[1]=tr;else wk.push([fri,tr]);
  }
  const m=new Map();for(let i=1;i<wk.length;i++)m.set(wk[i][0],wk[i][1]/wk[i-1][1]-1);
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
    return m;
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
  return{n,vol,mdd:mdd*100,d0:ymd(d0),d1:ymd(d1),from:ymd(ks[0]-7),to:ymd(ks[n-1])};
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
  return ROLE[role].c.filter(c=>{const e=M[c];if(!e||!e.lst||(now-dayOf(e.lst))/365.25<3||!(e.aum>=500)||!(G[c]>=min))return false;
    return dc?(PLAIN.includes(role)?e.dc==='risk'||e.dc==='safe':e.dc==='safe'):e.ps==='ok'}).sort((a,b)=>M[b].aum-M[a].aum);
}
const fail=m=>{throw Object.assign(new Error(m),{rule:true})};   // 자료 문제가 아니라 규칙에 맞는 답이 없는 경우
const norm=p=>{const s=Object.values(p).reduce((a,b)=>a+b,0),o={};for(const k in p)o[k]=p[k]/s;return o};

/* 자동 구성. q={type:'dc'|'ps',lv:0~4|null,pd:0~2,strict,age:나이|null,eq:%|null} → {items:[{c,w}],role:{코드:종류},cand:{코드:후보 수},st}
   lv가 null이면 등급 제한(strict)과 변동성 한도를 쓰지 않는다 */
async function plan(q,M,load,now){
  now=now||dayNow();
  const get=book(load);let [rk,sf,mx]=sleeves(q);
  const pick={},cand={},R={};
  await Promise.all([...Object.keys(rk),...Object.keys(sf)].map(async r=>{
    const L=cands(r,q,M,now);
    for(const c of L){try{R[c]=await get(c)}catch(e){if(e&&e.missing)continue;throw e}pick[r]=c;cand[c]=L.length;break}
  }));
  const keep=p=>{const o={};for(const r in p)if(pick[r])o[r]=p[r];return Object.keys(o).length?norm(o):null};
  rk=keep(rk)||{};sf=keep(sf);if(!Object.keys(rk).length)mx=0;
  if(!sf)fail('조건에 맞는 채권·금리형 ETF를 찾지 못했습니다');
  const lim=cap(q),vl=q.lv==null?Infinity:LV[q.lv].vol;
  for(let m=mx;m>=0;m-=5){
    const d={},role={},first=Object.keys(sf)[0];
    for(const part of [m?round5(rk,m):{},m<100?round5(100-m>10?sf:{[first]:1},100-m):{}])
      for(const r in part){d[pick[r]]=(d[pick[r]]||0)+part[r];role[pick[r]]=r}
    const cs=Object.keys(role);
    if(cs.reduce((s,c)=>s+d[c]*EQ[c],0)>lim+1e-9)continue;
    if(q.type==='dc'&&cs.reduce((s,c)=>s+(M[c].dc==='risk'?d[c]:0),0)>RISK)continue;
    const st=measure(d,R,now);
    if(!(st.vol<=vl))continue;
    // 숫자로만 된 코드는 객체에서 순서가 바뀌므로 종류 순서로 다시 놓는다
    const ord=[...Object.keys(rk),...Object.keys(sf)];
    cs.sort((a,b)=>ord.indexOf(role[a])-ord.indexOf(role[b]));
    return{items:cs.map(c=>({c,w:d[c]})),role,cand:Object.fromEntries(cs.map(c=>[c,cand[c]])),st};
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
return{LV,PD,ROLE,RO,G,GD,GUIDE,LOOK,MID,ageCap,cap,by,reach,need,plan,stat,eqOf};
})();
