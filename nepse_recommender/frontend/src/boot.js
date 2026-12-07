/* Boot: load the snapshot (static JSON written by the daily job, or the backend API), then start the UI. */
function computeRows(){
  ROWS=SY.map(k=>{const I=ind(k),c=I.c[N-1],v=verdict(k),p=paStatus(k),su=p?null:settingUp(k);return{k,n:ST[k].n,sec:ST[k].s,c,chg:(c/I.c[N-2]-1)*100,r20:(c/I.c[N-21]-1)*100,r60:(c/I.c[N-61]-1)*100,off:(c/I.hi[N-1]-1)*100,vol:I.v[N-1],turn:c*I.v[N-1],ver:v.v,vc:v.cl,pa:p?p.state:su?'SETUP':'',up:c>I.s50[N-1]&&I.s50[N-1]>I.s200[N-1]}});
RB=Object.fromEntries(ROWS.map(r=>[r.k,r]));
SECS=[...new Set(ROWS.map(r=>r.sec))].sort(),VERS=[...new Set(ROWS.map(r=>r.ver))].sort();
}
async function boot(){
  const cfg=window.NEPSE_CONFIG||{dataUrl:'data/dashboard.json'};
  try{
    const res=await fetch(cfg.dataUrl,{headers:cfg.apiKey?{'X-API-Key':cfg.apiKey}:{}});
    if(!res.ok)throw new Error('HTTP '+res.status);
    D=await res.json();
  }catch(e){$('#v').innerHTML=`<div class="card ban"><b>Could not load data.</b><div class="sm mut">${String(e.message||e)} · expected at <code>${cfg.dataUrl}</code>. Run the daily job (or <code>python -m app.jobs snapshot --out frontend/data/dashboard.json</code>) first.</div></div>`;return}
  ST=D.stocks;SY=Object.keys(ST).sort();N=D.dates.length;SP=D.spec;six=sma(D.idx,100);
  sel=ST.NABIL?'NABIL':SY[0];cmp=['NABIL','SBL','NICA'].filter(k=>ST[k]).slice(0,3);
  computeRows();
  $('#sub').textContent=`Latest trading day ${D.asof} (vs ${D.prev}) · ${SY.length} most-traded stocks analysed live in your browser`;
  render();
}
document.addEventListener('DOMContentLoaded',boot);
