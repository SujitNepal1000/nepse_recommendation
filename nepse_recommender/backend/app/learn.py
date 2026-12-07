"""Self-checking + self-improving loop. (1) grade yesterday's recommendations against what NEPSE actually did,
(2) re-calibrate confidence from real outcomes, (3) weekly re-tune with a promotion rule so the model only changes when it is clearly better."""
import json, itertools, numpy as np, pandas as pd
from .engine import *
def load_params(store):
    df=store.read('nb_model_params')
    if len(df) and (df.id=='active').any():
        v=df[df.id=='active'].iloc[0].params; v=json.loads(v) if isinstance(v,str) else v
        return Params(**{k:v[k] for k in v if k in Params.__dataclass_fields__})
    return Params()
def grade(store,U,p,today):
    """Compare every stored recommendation with the real prices that followed. Writes rec_outcomes."""
    recs=store.read('nb_recommendations')
    if recs.empty: return 0
    out=[]; ic=U.ic
    for _,r in recs[recs.kind.isin(['BUY','AVOID','LONGTERM','PA'])].iterrows():
        if r.symbol not in U.f: continue
        I=U.ind(r.symbol); pos=np.where(I['idx']==pd.Timestamp(r.rec_date))[0]
        if not len(pos): continue
        i=pos[0]; row=dict(rec_date=r.rec_date,symbol=r.symbol,kind=r.kind,checked_on=today)
        if r.kind=='PA':
            from .priceaction import pivots,plan_at,trade
            sh,sl=pivots(I['h'],I['l']); pl=plan_at(I,sh,sl,i); tt=trade(I,sh,sl,i,pl) if pl else None
            row.update(status=('NOT_TRIGGERED' if tt is None else 'WIN' if tt[3]>0 else 'LOSS'),ret=None if tt is None else tt[3],days=None if tt is None else tt[1]-tt[0])
        elif r.kind=='BUY':
            t=track(I,i,p); row.update(status=t['status'],ret=t.get('ret'),days=t.get('days'))
        else:
            k=10 if r.kind=='AVOID' else 60; j=min(i+k,len(I['c'])-1)
            sr=I['c'][j]/I['c'][i]-1; d0,d1=I['idx'][i],I['idx'][j]; ir=ic.asof(d1)/ic.asof(d0)-1
            done=(j-i)>=k; row.update(ret=sr,vs_index=sr-ir,days=j-i,status=('RIGHT' if sr<ir else 'WRONG') if (done and r.kind=='AVOID') else ('BEAT_INDEX' if sr>=ir else 'LAGGED') if done else 'OPEN')
        out.append(row)
    return store.upsert('nb_rec_outcomes',out)
def live_record(store):
    o=store.read('nb_rec_outcomes')
    if o.empty: return dict(pa=dict(n=0),buy=dict(n=0),avoid=dict(n=0),longterm=dict(n=0))
    b=o[(o.kind=='BUY')&o.status.isin(['HIT_T1','STOPPED','EXPIRED'])]; a=o[(o.kind=='AVOID')&o.status.isin(['RIGHT','WRONG'])]; l=o[(o.kind=='LONGTERM')&o.status.isin(['BEAT_INDEX','LAGGED'])]
    pa=o[(o.kind=='PA')&o.status.isin(['WIN','LOSS'])]
    return dict(pa=dict(n=len(pa),win=round((pa.status=='WIN').mean()*100,1) if len(pa) else None),buy=summarize(b),avoid=dict(n=len(a),right=round((a.status=='RIGHT').mean()*100,1) if len(a) else None),
                longterm=dict(n=len(l),beat=round((l.status=='BEAT_INDEX').mean()*100,1) if len(l) else None))
def pf(t): 
    w=t.net[t.net>0].sum(); l=abs(t.net[t.net<=0].sum()); return w/l if l>0 else np.inf
def retune(store,U,today):
    """Try a small grid on the full history. Promote only if clearly better recently AND not worse long-run (guards against over-fitting)."""
    inc=load_params(store); cut=pd.Timestamp(today)-pd.Timedelta(days=3*365); res=[]
    for sa,bd in itertools.product((3.0,3.5,4.0),(0.05,0.08)):
        q=Params(**{**inc.d(),'stop_atr':sa,'band':bd}); t=backtest_trades(U,q); rec=t[t.entry>=cut]
        res.append(dict(stop_atr=sa,band=bd,n=len(t),n_recent=len(rec),pf_all=pf(t) if len(t) else 0,pf_recent=pf(rec) if len(rec) else 0))
    R=pd.DataFrame(res); cur=R[(R.stop_atr==inc.stop_atr)&(R.band==inc.band)]
    cur=cur.iloc[0] if len(cur) else R.iloc[0]
    ok=R[(R.n_recent>=20)&(R.pf_recent>=cur.pf_recent*1.15)&(R.pf_all>=cur.pf_all*0.9)].sort_values('pf_recent',ascending=False)
    new=inc; why='kept current settings: no candidate was clearly better on both recent and long-run results'
    if len(ok):
        b=ok.iloc[0]; new=Params(**{**inc.d(),'stop_atr':float(b.stop_atr),'band':float(b.band)}); why=f"promoted stop={b.stop_atr} ATR, band={b.band}: recent PF {b.pf_recent:.2f} vs {cur.pf_recent:.2f}"
    store.upsert('nb_model_params',[dict(id='active',params=json.dumps(new.d()),updated=today,note=why)])
    store.upsert('nb_backtest_runs',[dict(run_date=today,name='retune_grid',metrics=json.dumps(R.round(3).to_dict('records')))])
    return new,why
def full_backtest(store,U,p,today):
    o=signal_outcomes(U,p); tr=backtest_trades(U,p); eq=portfolio(tr,U,p); ix=U.ic[U.ic.index>=eq.index[0]]
    yr=eq.resample('YE').last().pct_change().dropna(); iy=ix.resample('YE').last().pct_change().dropna()
    from .priceaction import backtest_pa
    pq=Params(**{**p.d(),'top_liq':p.pa_liq}); Up=Universe(pd.concat([pd.DataFrame({'symbol':k,'date':d.index.strftime('%Y-%m-%d'),'open':d.open.values,'high':d.high.values,'low':d.low.values,'close':d.close.values,'volume':d.volume.values,'close_raw':d.close_raw.values}) for k,d in U.f.items()]),pd.DataFrame({'date':U.ic.index.strftime('%Y-%m-%d'),'close':U.ic.values}),pq)
    pt=backtest_pa(Up,pq); pa=summarize_pa(pt)
    on=o[o.regime_on]; by={str(y):summarize(g) for y,g in on.groupby(on.date.dt.year)}
    m=dict(pa=pa,by_year=by,period=f"{eq.index[0].date()} to {eq.index[-1].date()}",signals_regime_on=summarize(o[o.regime_on]),signals_regime_off=summarize(o[~o.regime_on]),
      trades=dict(n=len(tr),win=round((tr.net>0).mean()*100,1),avg=round(tr.net.mean()*100,2),pf=round(pf(tr),2),hold=round(tr.hold.mean(),0)),
      portfolio=perf(eq),index=perf(ix),yearly={str(k.year):round(v*100,1) for k,v in yr.items()},index_yearly={str(k.year):round(v*100,1) for k,v in iy.items()})
    store.upsert('nb_backtest_runs',[dict(run_date=today,name='full_backtest',metrics=json.dumps(m,default=float))]); return m
def cached(store,name):
    b=store.read('nb_backtest_runs')
    if b.empty or not (b.name==name).any(): return None
    v=b[b.name==name].sort_values('run_date').iloc[-1].metrics; return json.loads(v) if isinstance(v,str) else v
def cached_backtest(store):
    b=store.read('nb_backtest_runs')
    if b.empty or not (b.name=='full_backtest').any(): return None
    v=b[b.name=='full_backtest'].sort_values('run_date').iloc[-1].metrics; return json.loads(v) if isinstance(v,str) else v

def summarize_pa(t):
    if t is None or len(t)==0: return dict(n=0)
    def st(g):
        if len(g)==0: return dict(n=0)
        w=g.net[g.net>0]; lo=g.net[g.net<=0]; return dict(n=int(len(g)),win=round((g.net>0).mean()*100,1),avg=round(g.net.mean()*100,2),pf=round(w.sum()/abs(lo.sum()),2) if len(lo) else 99.0,t1=round(g.half.mean()*100,1))
    return dict(all=st(t),early=st(t[t.entry<'2023-01-01']),recent=st(t[t.entry>='2023-01-01']),by_kind={k:st(g) for k,g in t.groupby('kind')},by_year={str(y):st(g) for y,g in t.groupby(t.entry.dt.year)})
