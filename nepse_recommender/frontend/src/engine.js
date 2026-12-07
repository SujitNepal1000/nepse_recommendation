/* Analysis engine: indicators, market regime, verdicts, price-action plans. Same rules as backend/app/engine.py and priceaction.py. */
/* ---------- engine (same rules as the Python pipeline) ---------- */
const C={};const sma=(a,m)=>{const n=a.length,r=Array(n).fill(NaN);let t=0;for(let i=0;i<n;i++){t+=a[i];if(i>=m)t-=a[i-m];if(i>=m-1)r[i]=t/m}return r};
const rmax=(a,m)=>a.map((_,i)=>i<m?NaN:Math.max(...a.slice(i-m,i))),rmin=(a,m)=>a.map((_,i)=>i<m?NaN:Math.min(...a.slice(i-m,i)));
function ind(k){if(C[k])return C[k];const s=ST[k],{o,h,l,c,v}=s,n=c.length,tr=c.map((x,i)=>i?Math.max(h[i]-l[i],Math.abs(h[i]-c[i-1]),Math.abs(l[i]-c[i-1])):h[i]-l[i]);
const atr=sma(tr,14),a60=sma(atr.map(x=>x||0),60);return C[k]={o,h,l,c,v,n,atr,s50:sma(c,50),s200:sma(c,200),hh20:rmax(h,20),hh10:rmax(h,10),ll10:rmin(l,10),ll20:rmin(l,20),
hi:c.map((_,i)=>i<120?NaN:Math.max(...c.slice(Math.max(0,i-249),i+1))),r60:c.map((x,i)=>i<60?NaN:x/c[i-60]-1),clv:c.map((x,i)=>h[i]>l[i]?(x-l[i])/(h[i]-l[i]):.5),
ar:atr.map((x,i)=>x/a60[i]),ins:c.map((_,i)=>i>=2&&h[i-1]<h[i-2]&&l[i-1]>l[i-2])}}
let six;const reg=i=>D.idx[i]>six[i]&&D.breadth[i]>P.br/100;
function mk(k,i){const I=ind(k),c=I.c[i],core=c>I.s50[i]&&I.s50[i]>I.s200[i]&&c/I.hi[i]-1>-P.band/100;
const A=c>I.hh20[i]&&I.clv[i]>=.6,B=I.ins[i]&&c>I.h[i-1]&&I.clv[i]>=.6,Cc=I.ar[i]<.85&&c>I.hh10[i]&&I.clv[i]>=.6,ok=I.r60[i]<=P.ret/100&&I.atr[i]/c<=P.atrp/100;
return{core,A,B,C:Cc,sig:core&&(A||B||Cc)&&ok,watch:core&&ok&&c<=I.hh20[i]&&c>=I.hh20[i]*.97,avoid:c<I.ll10[i]&&c<I.s50[i]}}
const FEE=.00415,SLIP=.003;
function track(k,i,hz=40){const I=ind(k),e=i+1;if(e>=I.n)return null;if(I.o[e]>=I.c[i]*1.06)return null;const ep=I.o[e],stop=ep-P.stop*I.atr[i],R=ep-stop,t1=ep+P.t*R,end=Math.min(I.n-1,e+hz),net=x=>x*(1-SLIP-FEE)/(ep*(1+SLIP+FEE))-1;
for(let j=e;j<=end;j++){if(I.l[j]<=stop)return{s:'STOP',r:net(j>e?Math.min(I.o[j],stop):stop),j,e,ep,stop,t1};if(I.h[j]>=t1)return{s:'HIT',r:net(t1),j,e,ep,stop,t1}}
return{s:end-e>=hz?'EXP':'OPEN',r:net(I.c[end]),j:end,e,ep,stop,t1}}
function lab(onlyReg){const out=[];for(const k of SY){const I=ind(k);for(let i=210;i<N-1;i++){if(onlyReg!==undefined&&reg(i)!==onlyReg)continue;if(mk(k,i).sig){const t=track(k,i);if(t&&t.s!='OPEN')out.push({k,i,...t})}}}return out}
const stat=a=>({n:a.length,hit:a.filter(x=>x.s=='HIT').length/(a.length||1)*100,stop:a.filter(x=>x.s=='STOP').length/(a.length||1)*100,avg:a.reduce((s,x)=>s+x.r,0)/(a.length||1)*100});
function verdict(k){const i=N-1,I=ind(k),m=mk(k,i),on=reg(i),c=I.c[i];let v,cl,why=[];
const up=`Uptrend: price ${f(c,0)} is above its 50-day (${f(I.s50[i],0)}) and 200-day (${f(I.s200[i],0)}) averages.`;
if(m.sig&&on){v='BUY IDEA';cl='up'}else if(m.sig){v='WAIT: MARKET WEAK';cl='am'}else if(m.watch){v='WATCH: NOT YET';cl='am'}else if(m.avoid){v='WEAK: AVOID';cl='dn'}else if(m.core){v='HEALTHY, NO ENTRY NOW';cl='am'}else if(c<I.s200[i]){v='DOWNTREND: AVOID';cl='dn'}else{v='NEUTRAL: NO SETUP';cl='mut'}
if(m.core)why.push(up,`Only ${f(Math.abs(c/I.hi[i]-1)*100,1)}% below its 1-year high, up ${f(I.r60[i]*100,0)}% in 60 days.`);else why.push(`Price ${f(c,0)} vs 50-day ${f(I.s50[i],0)} and 200-day ${f(I.s200[i],0)}: it is not in a clean uptrend near its highs.`);
if(m.A)why.push('Closed above its highest price of the last 20 days.');if(m.B)why.push('Broke out right after a quiet "inside" day.');if(m.C)why.push('Broke out after its daily swings narrowed.');
if(m.watch&&!m.sig)why.push(`Becomes a candidate only if it closes above ${f(I.hh20[i],0)}.`);if(m.avoid)why.push(`Closed below its 10-day low (${f(I.ll10[i],0)}) and 50-day average: short-term trend turned down.`);
if(!on&&(m.sig||m.watch))why.push('The overall market is weak, so the system does not recommend buying now.');
const stop=c-P.stop*I.atr[i],R=c-stop;return{v,cl,why,m,on,c,buyLo:c,buyHi:c*1.03,stop,t1:c+P.t*R,trail:I.ll20[i],risk:R/c*100,chg:(c/I.c[i-1]-1)*100}}
/* ---------- price-action engine (port of pipeline/priceaction.py) ---------- */
const PN=3,PV={};
function piv(k){if(PV[k])return PV[k];const{h,l,n}=ind(k),sh=[],sl=[];for(let p=PN;p<n-PN;p++){const hw=h.slice(p-PN,p+PN+1),lw=l.slice(p-PN,p+PN+1);
if(h[p]==Math.max(...hw)&&h[p]>Math.max(...h.slice(p-PN,p)))sh.push(p);if(l[p]==Math.min(...lw)&&l[p]<Math.min(...l.slice(p-PN,p)))sl.push(p)}return PV[k]={sh,sl}}
function candle(k,i){const{o,h,l,c}=ind(k),body=Math.abs(c[i]-o[i]),rg=h[i]-l[i];if(rg<=0)return null;const lw=Math.min(o[i],c[i])-l[i],cv=(c[i]-l[i])/rg;
if(c[i]>=o[i]&&cv>=.6&&lw>=Math.max(2*body,.4*rg))return'hammer / pin bar';if(i>0&&c[i]>o[i]&&o[i-1]>c[i-1]&&c[i]>=o[i-1]&&o[i]<=c[i-1]&&cv>=.6)return'bullish engulfing';return null}
function planAt(k,i){const I=ind(k),{o,h,l,c,atr}=I,{sh,sl}=piv(k),a=sh.filter(p=>p<=i-PN),b=sl.filter(p=>p<=i-PN);
if(a.length<2||b.length<2||isNaN(atr[i])||isNaN(I.s50[i]))return null;const H1=h[a[a.length-2]],H2=h[a[a.length-1]],L1=l[b[b.length-2]],L2=l[b[b.length-1]];
if(!(H2>H1&&L2>L1&&c[i]>I.s50[i])||atr[i]/c[i]>.045)return null;const cd=candle(k,i);if(!cd)return null;let sup=L2,kind=null;
if(l[i]<=sup+atr[i]&&l[i]>=sup-.75*atr[i]&&c[i]>sup)kind='Pullback to support';
else for(const q of a.slice(-3).reverse()){const lv=h[q];if(i-q<=30&&c.slice(q+PN,i).some(x=>x>lv)&&Math.abs(l[i]-lv)<=.6*atr[i]&&c[i]>lv){kind='Breakout retest';sup=lv;break}}
if(!kind)return null;const entry=h[i]*1.002,stop=Math.min(l[i],sup)-.25*atr[i],R=entry-stop;if(R<=0||R/entry>.12||R/entry<.01)return null;
const ups=a.filter(p=>p>=i-250&&h[p]>entry*1.005).map(p=>h[p]),res=ups.length?Math.min(...ups):null;if(res&&res-entry<1.5*R)return null;
const t1=res||entry+2*R,t2=res?Math.max(t1+(t1-entry),entry+3.5*R):entry+4*R;return{kind,candle:cd,entry,stop,t1,t2,R,res,sup,i}}
function paStatus(k){const I=ind(k),i=N-1;for(let b=0;b<3;b++){const j=i-b,pl=planAt(k,j);if(!pl)continue;let hi=-1,lo=1e9;if(b){hi=Math.max(...I.h.slice(j+1,i+1));lo=Math.min(...I.l.slice(j+1,i+1))}
if(lo<pl.stop)continue;const tr=b>0&&hi>=pl.entry;if(tr&&I.c[i]>pl.entry*1.03)continue;return{...pl,age:b,date:D.dates[j],state:tr?'TRIGGERED':b==0?'NEW':'LIVE'}}return null}
function settingUp(k){const I=ind(k),i=N-1,{sh,sl}=piv(k),a=sh.filter(p=>p<=i-PN),b=sl.filter(p=>p<=i-PN),atr=I.atr[i],c=I.c[i];if(a.length<2||b.length<2||isNaN(atr))return null;
if(!(I.h[a[a.length-1]]>I.h[a[a.length-2]]&&I.l[b[b.length-1]]>I.l[b[b.length-2]]&&c>I.s50[i])||atr/c>.045)return null;const sup=I.l[b[b.length-1]];
if(!(c>sup&&I.l[i]<=sup+1.5*atr))return null;return{sup,stop:sup-.25*atr,high:I.h[a[a.length-1]],c}}
