/* Statement table reader: straighten the photo, find gray header bands, split cells, read each cell alone. */
(function(){
const TW=2400;
function toGray(c){const x=c.getContext('2d',{willReadFrequently:true});const d=x.getImageData(0,0,c.width,c.height).data;const g=new Uint8Array(c.width*c.height);for(let i=0,j=0;i<d.length;i+=4,j++)g[j]=(d[i]*299+d[i+1]*587+d[i+2]*114)/1000;return g}
function scaled(img,tw){tw=tw||TW;const w0=img.naturalWidth||img.width,h0=img.naturalHeight||img.height;const s=tw/w0;const c=document.createElement('canvas');c.width=tw;c.height=Math.round(h0*s);const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.drawImage(img,0,0,c.width,c.height);return c}
function skewAngle(g,W,H){
  const pts=[];for(let y=0;y<H;y+=2){let run=0;for(let x=0;x<W;x+=2){const v=g[y*W+x];if(v<228&&v>60){run++;if(run>=30&&(x&7)===0)pts.push(x,y)}else run=0}}
  if(pts.length<50)return 0;
  let best=0,bs=-1;for(let a=-4;a<=4.0001;a+=0.1){const t=Math.tan(a*Math.PI/180);const bins=new Float32Array(H+(W*0.2|0));const off=W*0.1;for(let i=0;i<pts.length;i+=2){const yy=Math.round(pts[i+1]-pts[i]*t+off);if(yy>=0&&yy<bins.length)bins[yy]++}let sc=0;for(const v of bins)sc+=v*v;if(sc>bs){bs=sc;best=a}}
  return best}
function skewBands(g,W,H){
  const B=bands(g,W,H);const sl=[];
  for(const b of B){if(b.x1-b.x0<W*0.25)continue;const xs=[],ys=[];for(let x=b.x0+20;x<b.x1-20;x+=8){let yt=null;for(let y=Math.max(0,b.y0-60);y<Math.min(H,b.y1+60);y++){const v=g[y*W+x];if(v<=225&&v>=100){let ok=0;for(let k=1;k<=6;k++){const u=g[(y+k)*W+x];if(u<=230)ok++}if(ok>=5){yt=y;break}}}if(yt!==null){xs.push(x);ys.push(yt)}}
    if(xs.length<20)continue;const n=xs.length;const mx=xs.reduce((p,q)=>p+q,0)/n,my=ys.reduce((p,q)=>p+q,0)/n;let sxy=0,sxx=0;for(let i=0;i<n;i++){sxy+=(xs[i]-mx)*(ys[i]-my);sxx+=(xs[i]-mx)**2}
    // robust: drop outliers once
    const k=sxy/sxx;const res=xs.map((x,i)=>Math.abs(ys[i]-(my+k*(x-mx))));const keep=res.map((r,i)=>r<6?i:-1).filter(i=>i>=0);if(keep.length<15)continue;
    const n2=keep.length;const mx2=keep.reduce((p,i)=>p+xs[i],0)/n2,my2=keep.reduce((p,i)=>p+ys[i],0)/n2;let a=0,b2=0;for(const i of keep){a+=(xs[i]-mx2)*(ys[i]-my2);b2+=(xs[i]-mx2)**2}sl.push(Math.atan(a/b2)*180/Math.PI)}
  if(!sl.length)return null;sl.sort((p,q)=>p-q);return sl[sl.length>>1]}
function rotate(c,a){if(Math.abs(a)<0.05)return c;const r=document.createElement('canvas');r.width=c.width;r.height=c.height;const x=r.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,r.width,r.height);x.translate(r.width/2,r.height/2);x.rotate(a*Math.PI/180);x.drawImage(c,-c.width/2,-c.height/2);return r}
function bands(g,W,H){
  const ys=[];for(let y=0;y<H;y++){let n=0;for(let x=0;x<W;x+=2){const v=g[y*W+x];if(v>=110&&v<=228)n++}if(n/(W/2)>0.35)ys.push(y)}
  const out=[];let s=null,p=null;for(const y of ys){if(s!==null&&y-p<=3)p=y;else{if(s!==null&&p-s>=16)out.push({y0:s,y1:p});s=p=y}}if(s!==null&&p-s>=16)out.push({y0:s,y1:p});
  for(const b of out){const fr=new Float32Array(W);const n=b.y1-b.y0+1;for(let x=0;x<W;x++){let c=0;for(let y=b.y0;y<=b.y1;y++){const v=g[y*W+x];if(v<=232)c++}fr[x]=c/n}
    let bs=0,bx0=0,bx1=0,cs=null,gapc=0;
    for(let x=0;x<=W;x++){const on=x<W&&fr[x]>=0.3;if(on){if(cs===null)cs=x;gapc=0}else if(cs!==null){gapc++;if(gapc>30||x===W){const e=x-gapc;if(e-cs>bs){bs=e-cs;bx0=cs;bx1=e}cs=null;gapc=0}}}
    b.x0=bx0;b.x1=bx1}
  return out.filter(b=>b.x1-b.x0>W*0.2)}
function seps(g,W,b){
  // header cells are split by thin lighter lines: find narrow brightness peaks across the band
  const y0=b.y0+4,y1=b.y1-4;const m=new Float32Array(W);for(let x=b.x0;x<b.x1;x++){let s=0,n=0;for(let y=y0;y<=y1;y++){s+=g[y*W+x];n++}m[x]=s/n}
  const pk=[];for(let x=b.x0+10;x<b.x1-10;x++){let mx=0;for(let d=-2;d<=2;d++)mx=Math.max(mx,m[x+d]);if(m[x]<mx)continue;const L=(m[x-7]+m[x-8]+m[x-9])/3,R=(m[x+7]+m[x+8]+m[x+9])/3;if(m[x]-Math.max(L,R)>=10&&m[x]>200)pk.push(x)}
  const out=[b.x0];for(const x of pk){if(x-out[out.length-1]<30)continue;out.push(x)}if(b.x1-out[out.length-1]>=30)out.push(b.x1);else out[out.length-1]=b.x1;return out}
function hRules(g,W,y0,y1,x0,x1){
  const out=[];for(let y=Math.round(y0);y<Math.round(y1);y++){let run=0,gap=0,best=0;for(let x=Math.round(x0);x<Math.round(x1);x++){const v=g[y*W+x];if(v<215&&v>40){run+=1+gap;gap=0;if(run>best)best=run}else if(run){gap++;if(gap>3){run=0;gap=0}}}if(best>=(x1-x0)*0.5)out.push(y)}
  const m=[];for(const y of out){if(m.length&&y-m[m.length-1].y1<=2)m[m.length-1].y1=y;else m.push({y0:y,y1:y})}return m.filter(r=>r.y1-r.y0<=8).map(r=>(r.y0+r.y1)/2)}
function textRows(g,W,y0,y1,x0,x1){
  const prof=[];for(let y=Math.round(y0);y<Math.round(y1);y++){let c=0;for(let x=Math.round(x0);x<Math.round(x1);x+=2)if(g[y*W+x]<130)c++;prof.push(c)}
  const on=prof.map(v=>v>3);const runs=[];let s=-1;for(let i=0;i<=on.length;i++){if(i<on.length&&on[i]){if(s<0)s=i}else if(s>=0){runs.push([s,i-1]);s=-1}}
  const m=[];for(const r of runs){if(m.length&&r[0]-m[m.length-1][1]<8)m[m.length-1][1]=r[1];else m.push(r)}
  const rows=m.filter(r=>r[1]-r[0]>=10).map(r=>[r[0]+Math.round(y0),r[1]+Math.round(y0)]);
  const out=[];for(let i=0;i<rows.length;i++){const a=i?(rows[i-1][1]+rows[i][0])/2:Math.max(y0,rows[i][0]-12);const b=i<rows.length-1?(rows[i][1]+rows[i+1][0])/2:Math.min(y1,rows[i][1]+12);out.push([a,b])}return out}
function localV(g,W,x,y0,y1,R){let best=null,bf=0;const n=Math.max(1,Math.floor((y1-y0-4)/2));for(let dx=-R;dx<=R;dx++){const xx=Math.round(x+dx);if(xx<1||xx>=W-1)continue;let c=0;for(let y=Math.round(y0+2);y<y1-2;y+=2){const v=Math.min(g[y*W+xx],g[y*W+xx-1],g[y*W+xx+1]);if(v<215&&v>40)c++}const f=c/n;if(f>bf+0.02){bf=f;best=xx}}return bf>=0.6?best:null}
function darkCount(g,W,x0,y0,x1,y1,thr){let c=0;for(let y=Math.max(0,Math.round(y0));y<Math.round(y1);y++)for(let x=Math.max(0,Math.round(x0));x<Math.round(x1);x++)if(g[y*W+x]<thr)c++;return c}
function otsu(g,W,x0,y0,x1,y1){const hst=new Float64Array(256);let n=0;for(let y=Math.round(y0);y<Math.round(y1);y++)for(let x=Math.round(x0);x<Math.round(x1);x++){hst[g[y*W+x]]++;n++}let sum=0;for(let i=0;i<256;i++)sum+=i*hst[i];let sB=0,wB=0,best=0,th=128;for(let i=0;i<256;i++){wB+=hst[i];if(!wB)continue;const wF=n-wB;if(!wF)break;sB+=i*hst[i];const mB=sB/wB,mF=(sum-sB)/wF;const v=wB*wF*(mB-mF)*(mB-mF);if(v>best){best=v;th=i}}return th}
function crop(g,W,x0,y0,x1,y1,thr,kk){if(thr==='auto')thr=Math.max(70,Math.min(165,otsu(g,W,x0,y0,x1,y1)-5));const w=Math.max(4,Math.round(x1-x0)),h=Math.max(4,Math.round(y1-y0));const k=kk||(h<70?2:1);const pad=14;
  const c=document.createElement('canvas');c.width=w*k+pad*2;c.height=h*k+pad*2;const x=c.getContext('2d');const id=x.createImageData(c.width,c.height);const d=id.data;d.fill(255);
  for(let yy=0;yy<h*k;yy++)for(let xx=0;xx<w*k;xx++){const sx=Math.round(x0)+Math.floor(xx/k),sy=Math.round(y0)+Math.floor(yy/k);const v=g[sy*W+sx];const o=((yy+pad)*c.width+(xx+pad))*4;const b=v<thr?0:255;d[o]=d[o+1]=d[o+2]=b}
  const CW=c.width,CH=c.height;for(let yy=0;yy<CH;yy++){let n=0;for(let xx=0;xx<CW;xx++)if(d[(yy*CW+xx)*4]===0)n++;if(n>CW*0.6)for(let xx=0;xx<CW;xx++){const o=(yy*CW+xx)*4;d[o]=d[o+1]=d[o+2]=255}}
  for(let xx=0;xx<CW;xx++){let n=0;for(let yy=0;yy<CH;yy++)if(d[(yy*CW+xx)*4]===0)n++;if(n>CH*0.6)for(let yy=0;yy<CH;yy++){const o=(yy*CW+xx)*4;d[o]=d[o+1]=d[o+2]=255}}
  x.putImageData(id,0,0);c._map={x0:Math.round(x0),y0:Math.round(y0),k,pad};return c}
function hRulesG(g,W,H,thr){
  const rows=[];for(let y=0;y<H;y++){let run=0,gap=0,best=0,bx0=0,bx1=0,sx=0;for(let x=0;x<W;x++){if(g[y*W+x]<thr){if(run===0)sx=x;run+=1+gap;gap=0;if(run>best){best=run;bx0=sx;bx1=x}}else if(run>0){gap++;if(gap>3){run=0;gap=0}}}if(best>=W*0.22){let sm=0,n=0;for(let x=bx0;x<=bx1;x+=4){sm+=g[y*W+x];n++}if(sm/n>70)rows.push({y,x0:bx0,x1:bx1})}}
  const out=[];let cur=null;for(const r of rows){if(cur&&r.y-cur.y1<=2){cur.y1=r.y;cur.x0=Math.min(cur.x0,r.x0);cur.x1=Math.max(cur.x1,r.x1)}else{if(cur)out.push(cur);cur={y0:r.y,y1:r.y,x0:r.x0,x1:r.x1}}}if(cur)out.push(cur);
  const rules=[];for(const b of out){if(b.y1-b.y0<=8)rules.push({y:(b.y0+b.y1)/2,x0:b.x0,x1:b.x1});else{rules.push({y:b.y0,x0:b.x0,x1:b.x1,band:1});rules.push({y:b.y1,x0:b.x0,x1:b.x1,band:2})}}
  return rules}
function vRulesG(g,W,y0,y1,x0,x1,thr){const n=Math.max(1,Math.floor((y1-y0)/2));const fr=new Float32Array(W);
  for(let x=Math.max(1,Math.round(x0)-10);x<Math.min(W-1,Math.round(x1)+10);x++){let c=0;for(let y=Math.ceil(y0);y<y1;y+=2){const v=Math.min(g[y*W+x],g[y*W+x-1],g[y*W+x+1]);if(v<thr&&v>40)c++}fr[x]=c/n}
  const xs=[];let s=-1;for(let x=0;x<=W;x++){if(x<W&&fr[x]>=0.5){if(s<0)s=x}else if(s>=0){xs.push((s+x-1)/2);s=-1}}
  const out=[];for(const x of xs){if(out.length&&x-out[out.length-1]<12)continue;out.push(x)}return out}
function fillKeys(cols){const ix=k=>cols.findIndex(c=>c.k===k);const nul=i=>i>=0&&i<cols.length&&!cols[i].k;
  if(ix('eval')>=0){if(ix('buy')<0&&nul(ix('eval')-1))cols[ix('eval')-1].k='buy';if(ix('pl')<0&&nul(ix('eval')+1))cols[ix('eval')+1].k='pl'}
  if(ix('buy')>=0&&ix('eval')<0&&nul(ix('buy')+1))cols[ix('buy')+1].k='eval';
  if(ix('qty')>=0&&ix('cprice')>=0&&ix('bprice')<0&&ix('cprice')-ix('qty')===2)cols[ix('qty')+1].k='bprice';
  if(ix('pl')>=0&&ix('rate')<0&&nul(ix('pl')+1))cols[ix('pl')+1].k='rate';
  if(ix('cprice')>=0&&ix('buy')<0&&nul(ix('cprice')+1)){cols[ix('cprice')+1].k='buy';if(nul(ix('buy')+1)&&ix('eval')<0)cols[ix('buy')+1].k='eval'}
  if(ix('rate')>=0&&ix('pl')<0&&nul(ix('rate')-1))cols[ix('rate')-1].k='pl';
  if(ix('acct')<0&&ix('name')===1&&nul(0))cols[0].k='acct'}
async function parse(img,worker,keyOf,log,tw){
  let c=scaled(img,tw);let g=toGray(c);const W=c.width;const H=c.height;
  // pick the angle that yields the most table rules
  const cands=[0];{const b=skewBands(g,W,H);if(b!==null)cands.push(b);const s2=skewAngle(g,W,H);cands.push(s2)}
  let best={n:-1};for(const an of [...new Set(cands.map(v=>Math.round(v*10)/10))]){const cc=rotate(c,an);const gg=an?toGray(cc):g;const n=hRulesG(gg,W,H,200).length;if(n>best.n)best={n,an,cc,gg}}
  const a=best.an;c=best.cc;g=best.gg;
  const out={angle:a,canvas:c,gray:g,tables:[],lines:[]};
  const T=async(cv,mode)=>{await worker.setParameters(mode==='num'?{tessedit_pageseg_mode:'7',tessedit_char_whitelist:'0123456789,.-'}:mode==='acct'?{tessedit_pageseg_mode:'7',tessedit_char_whitelist:'0123456789-'}:{tessedit_pageseg_mode:'7',tessedit_char_whitelist:''});const r=await worker.recognize(cv);return{t:r.data.text.replace(/\n/g,' ').trim(),c:r.data.confidence,words:r.data.words||[]}};
  // whole-page read (for account summary, non-account table, customer name)
  const pc=document.createElement('canvas');pc.width=W;pc.height=H;{const x=pc.getContext('2d');const id=x.createImageData(W,H);const d=id.data;for(let i=0;i<g.length;i++){const v=Math.max(0,Math.min(255,(g[i]-128)*1.35+128));d[i*4]=d[i*4+1]=d[i*4+2]=v;d[i*4+3]=255}x.putImageData(id,0,0)}
  await worker.setParameters({tessedit_pageseg_mode:'6',tessedit_char_whitelist:''});
  const pr=await worker.recognize(pc);out.lines=pr.data.lines||[];
  const PW=out.lines.flatMap(l=>(l.words||[]).map(w=>({t:w.text,x0:w.bbox.x0,x1:w.bbox.x1,y0:w.bbox.y0,y1:w.bbox.y1})));
  const grpW=ws=>{const ss=ws.slice().sort((p,q)=>p.x0-q.x0);const o=[];for(const w of ss){const cc=o[o.length-1];if(cc&&w.x0-cc.x1<Math.max(12,(w.y1-w.y0)*0.7)){cc.t+=w.t;cc.x1=w.x1}else o.push({t:w.t,x0:w.x0,x1:w.x1})}return o};
  const rules=hRulesG(g,W,H,200);
  const ys=rules.map(r=>r.y);const gaps=[];for(let i=1;i<ys.length;i++)gaps.push(ys[i]-ys[i-1]);const sg=gaps.filter(v=>v>20&&v<120).sort((p,q)=>p-q);const med=sg.length?sg[sg.length>>1]:50;
  const tables=[];let cur=[];rules.forEach(r=>{if(cur.length&&r.y-cur[cur.length-1].y>Math.max(med*1.8,80)){tables.push(cur);cur=[]}cur.push(r)});if(cur.length)tables.push(cur);
  log&&log('angle',a.toFixed(2),'rules',rules.map(r=>Math.round(r.y)).join(','));
  for(const tr of tables){
    if(tr.length<4)continue;
    let ry=[];tr.forEach(r=>{if(!ry.length||r.y-ry[ry.length-1]>14)ry.push(r.y)});if(ry.length<4)continue;
    {const hs=[];for(let i=0;i<ry.length-1;i++)hs.push(ry[i+1]-ry[i]);const hm=hs.slice().sort((p,q)=>p-q)[hs.length>>1];const ok=h=>h>=hm*0.6&&h<=hm*1.6;
     let bs=0,bi=0,cs=0;for(let i=0;i<hs.length;i++){if(ok(hs[i])){cs++;if(cs>bs){bs=cs;bi=i-cs+1}}else cs=0}
     let end=bi+bs;{const rb=tr.find(r=>Math.abs(r.y-ry[end+1])<3);if(end<hs.length&&hs[end]<=hm*1.9&&rb&&rb.band)end++}ry=ry.slice(bi,end+1);if(ry.length<4){log&&log('skip short',Math.round(tr[0].y));continue}}
    const yTop=ry[0],yBot=ry[ry.length-1];const trs=tr.filter(r=>r.y>=yTop-2&&r.y<=yBot+2);let xL=Math.min(...trs.map(r=>r.x0)),xR=Math.max(...trs.map(r=>r.x1));
    {const hk=grpW(PW.filter(w=>(w.y0+w.y1)/2>ry[0]-4&&(w.y0+w.y1)/2<ry[1]+4)).filter(c=>keyOf(c.t));if(hk.length){xL=Math.min(xL,Math.min(...hk.map(c=>c.x0))-40);xR=Math.max(xR,Math.max(...hk.map(c=>c.x1))+30)}}
    let vx=vRulesG(g,W,yTop,yBot,xL,xR,200);if(!vx.length||vx[0]-xL>25)vx.unshift(xL);if(xR-vx[vx.length-1]>25)vx.push(xR);
    if(vx.length<5){log&&log('skip vx',vx.length,Math.round(yTop));continue}
    const hy0=ry[0],hy1=ry[1];
    const hcl=grpW(PW.filter(w=>(w.y0+w.y1)/2>hy0-4&&(w.y0+w.y1)/2<hy1+4&&w.x1>xL-20&&w.x0<xR+20)).filter(c=>keyOf(c.t));
    for(let i=0;i<hcl.length-1;i++){const L=hcl[i],R=hcl[i+1];if(!vx.some(x=>x>L.x1-4&&x<R.x0+4)){vx.push((L.x1+R.x0)/2)}}
    vx.sort((p,q)=>p-q);
    const cols=[];for(let i=0;i<vx.length-1;i++)if(vx[i+1]-vx[i]>=14)cols.push({x0:vx[i],x1:vx[i+1]});
    await worker.setParameters({tessedit_pageseg_mode:'7',tessedit_char_whitelist:''});
    const hc=crop(g,W,xL+2,hy0+2,xR-2,hy1-2,'auto');const hr=await worker.recognize(hc);const mp=hc._map;
    const hw=(hr.data.words||[]).map(w=>({t:w.text,x:mp.x0+((w.bbox.x0+w.bbox.x1)/2-mp.pad)/mp.k}));
    for(const col of cols){const pk=hcl.filter(c=>{const m=(c.x0+c.x1)/2;return m>=col.x0&&m<col.x1});const t=hw.filter(w=>w.x>=col.x0&&w.x<col.x1).map(w=>w.t).join('');col.h=t;col.k=keyOf(t);if(pk.length===1&&keyOf(pk[0].t)){col.k=keyOf(pk[0].t);col.h=pk[0].t}
      if(!col.k){const dc=darkCount(g,W,col.x0+3,hy0+3,col.x1-3,hy1-3,140);if(dc>=20){const r=await T(crop(g,W,col.x0+3,hy0+2,col.x1-3,hy1-2,'auto'),'text');if(keyOf(r.t)){col.h=r.t;col.k=keyOf(r.t)}}}}
    fillKeys(cols);
    const has=k=>cols.some(c=>c.k===k);
    log&&log('table',Math.round(xL),Math.round(xR),'vx',vx.map(Math.round).join(','),'hcl',hcl.map(c=>c.t+'@'+Math.round(c.x0)).join(' '),'cols',cols.map(c=>(c.k||'-')+':'+c.h).join('|'));
    if(!has('name')||!(has('eval')||has('buy')))continue;
    const acctCol=cols.find(c=>c.k==='acct');
    const need=['name','buy','eval','pl','rate','cprice','g1','g2'];
    const rowsOut=[];const groups=[];let grp=-1;
    for(let i=1;i<ry.length-1;i++){const y0=ry[i],y1=ry[i+1];if(y1-y0<14)continue;const row={y0,y1,cells:{}};
      let boundary=true;if(acctCol&&i>1){let mr=0;for(let yy=Math.round(y0)-3;yy<=Math.round(y0)+3;yy++){let run=0,gap=0;for(let xx=Math.round(acctCol.x0+6);xx<Math.round(acctCol.x1-6);xx++){if(g[yy*W+xx]<218){run+=1+gap;gap=0;if(run>mr)mr=run}else if(run){gap++;if(gap>2){run=0;gap=0}}}}boundary=mr>(acctCol.x1-acctCol.x0-12)*0.85}
      if(boundary||grp<0){grp++;groups.push({y0,y1,rows:[]})}else groups[grp].y1=y1;row.group=grp;groups[grp].rows.push(row);
      const lv=cols.map(cc=>localV(g,W,cc.x0,y0,y1,22));const dr=lv.map((v,j)=>v==null?null:v-cols[j].x0).filter(v=>v!=null).sort((p,q)=>p-q);const drift=dr.length?dr[dr.length>>1]:0;
      const bx=j=>j<cols.length?(lv[j]!=null?lv[j]:cols[j].x0+drift):cols[cols.length-1].x1+drift;
      const nameJ=cols.findIndex(cc=>cc.k==='name');if(acctCol&&nameJ>0&&lv[nameJ]==null)row.merged=true;
      for(let j=0;j<cols.length;j++){const col=cols[j];if(!col.k||!need.includes(col.k))continue;const x0=bx(j),x1=bx(j+1);const mode=['name','g1','g2'].includes(col.k)?'text':'num';
        const dc=darkCount(g,W,x0+4,y0+4,x1-4,y1-4,mode==='text'?150:140);if(dc<25){row.cells[col.k]='';continue}
        let r=await T(crop(g,W,x0+4,y0+3,x1-4,y1-3,'auto',mode==='text'?3:0),mode);
        if(mode==='num'&&!/\d/.test(r.t)){const r2=await T(crop(g,W,x0+5,y0+5,x1-5,y1-5,120),mode);if(/\d/.test(r2.t))r=r2}
        row.cells[col.k]=r.t;row.conf=Math.min(row.conf??100,r.c)}
      const allT=Object.values(row.cells).join(' ');if(/합\s*계|총\s*계/.test(allT)||(row.merged&&!/[가-힣]{2,}|[A-Za-z]{3,}/.test(row.cells.name||'')))row.total=true;
      rowsOut.push(row)}
    if(rowsOut.length){const L=rowsOut[rowsOut.length-1];const lt=out.lines.filter(l=>{const cy=(l.bbox.y0+l.bbox.y1)/2;return cy>L.y0&&cy<L.y1}).map(l=>l.text).join(' ');if(!L.total&&!/[가-힣]{2,}|[A-Za-z]{3,}/.test(L.cells.name||'')&&(/합\s*계|소계|총계/.test(lt)||!String(L.cells.eval||'').replace(/\D/g,'')))L.total=true}
    if(acctCol){for(const gr of groups){const rs=gr.rows.filter(r=>!r.total);if(!rs.length)continue;const gy0=rs[0].y0,gy1=rs[rs.length-1].y1;const dc=darkCount(g,W,acctCol.x0+4,gy0+3,acctCol.x1-4,gy1-3,150);if(dc<25)continue;
      let best=null,bv=0;const step=6;for(let y=gy0+3;y<gy1-12;y+=step){const v=darkCount(g,W,acctCol.x0+4,y,acctCol.x1-4,y+step,150);if(v>bv){bv=v;best=y}}
      const rh=(rs[0].y1-rs[0].y0)||50;const cy=best??(gy0+gy1)/2;const ya=Math.max(gy0+3,cy-rh*0.45),yb=Math.min(gy1-3,cy+rh*0.55);
      const r=await T(crop(g,W,acctCol.x0+4,ya,acctCol.x1-4,yb,'auto'),'acct');rs.forEach(rw=>rw.acct=r.t.replace(/\s/g,''))}}
    if(acctCol&&groups.length===1){const rs=rowsOut.filter(r=>!r.total);if(rs.length>=3){
      const Y0=rs[0].y0,Y1=rs[rs.length-1].y1;const prof=[];for(let y=Math.round(Y0)+2;y<Y1-2;y++){prof.push([y,darkCount(g,W,acctCol.x0+6,y,acctCol.x1-6,y+1,150)])}
      const blobs=[];let cur=null;for(const[y,v]of prof){if(v>=3){if(!cur)cur={a:y,b:y};else cur.b=y}else if(cur&&y-cur.b>4){if(cur.b-cur.a>=8)blobs.push(cur);cur=null}}if(cur&&cur.b-cur.a>=8)blobs.push(cur);
      const labs=[];for(const bl of blobs){const r=await T(crop(g,W,acctCol.x0+4,bl.a-6,acctCol.x1-4,bl.b+6,'auto'),'acct');const t=r.t.replace(/\s/g,'');if(/\d{3}-?\d{5,}/.test(t))labs.push({c:(bl.a+bl.b)/2,t})}
      if(labs.length>=1){const n=rs.length,K=labs.length,rh=(rs[0].y1-rs[0].y0)||50;const INF=1e18;
        const seg=(a,b)=>{const D=Array.from({length:K+1},()=>Array(n+1).fill(INF)),P=Array.from({length:K+1},()=>Array(n+1).fill(0));D[0][a]=0;
          for(let k=1;k<=K;k++)for(let jj=a+k;jj<=b;jj++)for(let ii=a+k-1;ii<jj;ii++){if(D[k-1][ii]>=INF)continue;const sc=(rs[ii].y0+rs[jj-1].y1)/2;const v=D[k-1][ii]+Math.abs(sc-labs[k-1].c);if(v<D[k][jj]){D[k][jj]=v;P[k][jj]=ii}}return{v:D[K][b],P}};
        let bestR=null;for(let a=0;a<=n-K;a++)for(let b=a+K;b<=n;b++){const r=seg(a,b);const v=r.v+0.15*rh*(a+n-b);if(r.v<INF&&(!bestR||v<bestR.v))bestR={v,a,b,P:r.P}}
        if(bestR){const{a,b,P}=bestR;for(let q=0;q<a;q++){rs[q].acct='';rs[q].cont='prev'}for(let q=b;q<n;q++){rs[q].acct='';rs[q].cont='next'}let jj=b;for(let k=K;k>=1;k--){const ii=P[k][jj];for(let q=ii;q<jj;q++){rs[q].acct=labs[k-1].t;rs[q].group=k-1}jj=ii}}
        log&&log('acct DP '+JSON.stringify(blobs)+' '+labs.map(l=>l.t+'@'+l.c).join(' ')+' rows '+rs.map(r=>Math.round(r.y0)+'-'+Math.round(r.y1)).join(','))}}}
    out.tables.push({type:'prod',cols:cols.map(cc=>({k:cc.k,h:cc.h,x0:cc.x0,x1:cc.x1})),rows:rowsOut,y0:yTop,y1:yBot,x0:xL,x1:xR})}
  return out}
window.GridOCR={parse};
})();
