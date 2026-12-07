"""Trend-Leader Compression Breakout engine (long-only: NEPSE has no short selling). Daily bars, adjusted prices."""
import numpy as np, pandas as pd
from dataclasses import dataclass, asdict
FEE,SLIP,CGT=0.00415,0.003,0.075     # brokerage+SEBON, slippage per side, short-term capital gains tax
@dataclass
class Params:
    stop_atr:float=3.5; band:float=0.05; ret_cap:float=0.30; atrp_cap:float=0.034
    exit_ll:int=20; ratchet_gain:float=0.20; ratchet_ll:int=10; t_mult:float=1.0
    breadth_on:float=0.5; kill:float=0.35; top_liq:int=60; pa_liq:int=110; min_turn:float=1e6
    def d(s): return asdict(s)
class Universe:
    def __init__(s,prices,index,p):
        s.p=p; s.f={}
        for sym,g in prices.groupby('symbol'):
            g=g.sort_values('date'); g.index=pd.to_datetime(g.date)
            if len(g)>=60: s.f[sym]=g[['open','high','low','close','volume','close_raw']].astype(float)
        ix=index.copy(); ix.index=pd.to_datetime(ix.date); s.ic=ix.close.astype(float).sort_index()
        s.turn=pd.DataFrame({k:(d.close*d.volume).rolling(20).median() for k,d in s.f.items()})
        s.trank=s.turn.rank(axis=1,ascending=False)
        s.breadth=pd.DataFrame({k:(d.close>d.close.rolling(50).mean()).astype(float).where(d.close.rolling(50).mean().notna()) for k,d in s.f.items()}).mean(axis=1)
        s.entry_ok=((s.ic>s.ic.rolling(100).mean())&(s.breadth.reindex(s.ic.index)>p.breadth_on))
        s.kill=(s.breadth<p.kill)
        s.last=s.ic.index[-1]
    def ind(s,sym):
        d=s.f[sym]; o,h,l,c,v=[d[k].values for k in ('open','high','low','close','volume')]; S=pd.Series(c,index=d.index)
        pc=np.r_[np.nan,c[:-1]]; tr=np.maximum(h-l,np.maximum(abs(h-pc),abs(l-pc)))
        I=dict(o=o,h=h,l=l,c=c,v=v,pc=pc,idx=d.index,atr=pd.Series(tr).rolling(14).mean().values,
          sma50=S.rolling(50).mean().values,sma200=S.rolling(200).mean().values,ema20=S.ewm(span=20,adjust=False).mean().values,
          vavg=pd.Series(v).rolling(20).mean().shift(1).values,turn=s.turn[sym].reindex(d.index).values,trank=s.trank[sym].reindex(d.index).values,
          ret60=(S/S.shift(60)-1).values,off_high=c/S.rolling(250,min_periods=120).max().values-1,clv=np.where(h>l,(c-l)/(h-l),.5),
          hprev=np.r_[np.nan,h[:-1]],reg=s.entry_ok.reindex(d.index,method='ffill').fillna(False).values)
        I['atrp']=I['atr']/c; I['atr_ratio']=I['atr']/pd.Series(I['atr']).rolling(60).mean().values
        for n in (10,20): I[f'hh{n}']=pd.Series(h).rolling(n).max().shift(1).values; I[f'll{n}']=pd.Series(l).rolling(n).min().shift(1).values
        ins=np.r_[False,(h[1:]<h[:-1])&(l[1:]>l[:-1])]; I['inside_y']=np.r_[False,ins[:-1]]
        return I
def masks(I,p):
    c=I['c']; core=(c>I['sma50'])&(I['sma50']>I['sma200'])&(I['off_high']>-p.band)
    A=(c>I['hh20'])&(I['clv']>=.6); B=I['inside_y']&(c>I['hprev'])&(I['clv']>=.6); C=(I['atr_ratio']<.85)&(c>I['hh10'])&(I['clv']>=.6)
    ok=(I['ret60']<=p.ret_cap)&(I['atrp']<=p.atrp_cap)
    liq=(I['trank']<=p.top_liq)&(I['turn']>=p.min_turn)
    return dict(core=core,A=A,B=B,C=C,signal=core&(A|B|C)&ok&liq,
                watch=core&ok&liq&(c<=I['hh20'])&(c>=I['hh20']*.97),
                avoid=liq&(c<I['ll10'])&(c<I['sma50']))
def track(I,i,p,horizon=40):
    """Outcome of a signal on bar i, entering next open. Same rules for backtest and live checking. Stop wins ties."""
    o,h,l,c=I['o'],I['h'],I['l'],I['c']; n=len(c); e=i+1
    if e>=n: return dict(status='PENDING')
    if o[e]>=c[i]*1.06: return dict(status='NOT_TAKEN')
    ep=o[e]; stop=ep-p.stop_atr*I['atr'][i]; R=ep-stop; t1=ep+p.t_mult*R; end=min(n-1,e+horizon)
    net=lambda x:(x*(1-SLIP-FEE))/(ep*(1+SLIP+FEE))-1
    for j in range(e,end+1):
        if l[j]<=stop: return dict(status='STOPPED',ret=net(min(o[j],stop) if j>e else stop),days=j-e,entry=ep,stop=stop,t1=t1)
        if h[j]>=t1: return dict(status='HIT_T1',ret=net(t1),days=j-e,entry=ep,stop=stop,t1=t1)
    return dict(status='EXPIRED' if end-e>=horizon else 'OPEN',ret=net(c[end]),days=end-e,entry=ep,stop=stop,t1=t1)
def signal_outcomes(U,p,start='2019-01-01',horizon=40):
    rows=[]
    for sym in U.f:
        I=U.ind(sym); m=masks(I,p)['signal']
        for i in np.where(m&(I['idx']>=pd.Timestamp(start)))[0]:
            r=track(I,i,p,horizon)
            if r['status'] in('PENDING','NOT_TAKEN'): continue
            rows.append(dict(symbol=sym,date=I['idx'][i],regime_on=bool(I['reg'][i]),**r))
    return pd.DataFrame(rows)
def simulate(I,sig,p):
    """Trend-following trade: 3.5-ATR stop, exit on close below 20-day low (10-day after +20%)."""
    o,h,l,c,pc=I['o'],I['h'],I['l'],I['c'],I['pc']; n=len(c); out=[]; i=0
    while i<n-2:
        if not sig[i]: i+=1; continue
        e=i+1
        if o[e]>=c[i]*1.06: i+=1; continue
        ep=o[e]; stop=ep-p.stop_atr*I['atr'][i]
        if np.isnan(stop) or stop>=ep: i+=1; continue
        hh=ep; j=e; x=None
        while j<n:
            if l[j]<=stop:
                if j>e and l[j]<=pc[j]*.905 and j+1<n: x,xj=o[j+1],j+1      # locked lower circuit: cannot sell at stop
                else: x,xj=min(o[j],stop),j
                break
            hh=max(hh,h[j]); ll=p.ratchet_ll if hh/ep-1>=p.ratchet_gain else p.exit_ll
            if j+1<n and c[j]<I[f'll{ll}'][j]: x,xj=o[j+1],j+1; break
            if j-e>=150 and j+1<n: x,xj=o[j+1],j+1; break
            j+=1
        if x is None: x,xj=c[n-1],n-1
        out.append(dict(entry=I['idx'][e],exit=I['idx'][xj],ep=ep,xp=x,net=(x*(1-SLIP-FEE))/(ep*(1+SLIP+FEE))-1,rf=(ep-stop)/ep,ret60=I['ret60'][i],hold=xj-e)); i=xj
    return out
def backtest_trades(U,p,start='2019-01-01'):
    rows=[]
    for sym in U.f:
        I=U.ind(sym); sig=masks(I,p)['signal']&I['reg']&(I['idx']>=pd.Timestamp(start))
        rows+=[dict(sym=sym,**t) for t in simulate(I,sig,p)]
    return pd.DataFrame(rows)
def portfolio(tr,U,p,start='2019-01-01',cap0=1e6,maxpos=10,risk=.015,maxw=.20):
    cl=pd.DataFrame({k:d.close for k,d in U.f.items()}).sort_index().ffill(); op=pd.DataFrame({k:d.open for k,d in U.f.items()}).reindex(cl.index)
    tr=tr.sort_values(['entry','ret60'],ascending=[True,False]).reset_index(drop=True); ent=tr.groupby('entry').indices
    kill=U.kill.reindex(cl.index).fillna(False).shift(1).fillna(False)
    cash=cap0; pos={}; eq=[]; last=cap0
    for d in cl.index[cl.index>=pd.Timestamp(start)]:
        for k in ent.get(d,[]):
            r=tr.iloc[k]
            if len(pos)>=maxpos or any(q['sym']==r.sym for q in pos.values()): continue
            a=min(last*risk/max(r.rf,1e-4),last*maxw,cash)
            if a<last*.02: continue
            sh=a/(r.ep*(1+SLIP+FEE)); cash-=a; pos[k]=dict(sym=r.sym,sh=sh,cost=a,exit=r.exit,xp=r.xp)
        for k,q in list(pos.items()):
            if kill[d] and q['exit']>d: q['exit']=d; q['xp']=op.at[d,q['sym']] if not np.isnan(op.at[d,q['sym']]) else cl.at[d,q['sym']]
            if q['exit']<=d:
                pr=q['sh']*q['xp']*(1-SLIP-FEE); g=pr-q['cost']; cash+=pr-(g*CGT if g>0 else 0); del pos[k]
        last=cash+sum(q['sh']*cl.at[d,q['sym']] for q in pos.values()); eq.append(last)
    return pd.Series(eq,index=cl.index[cl.index>=pd.Timestamp(start)])
def perf(eq):
    r=eq.pct_change().dropna(); y=(eq.index[-1]-eq.index[0]).days/365.25; dd=(eq/eq.cummax()-1).min()
    return dict(cagr=round(((eq.iloc[-1]/eq.iloc[0])**(1/y)-1)*100,1),max_dd=round(dd*100,1),sharpe=round(r.mean()/r.std()*245**.5,2),total=round(eq.iloc[-1]/eq.iloc[0],2))
def summarize(o):
    if o is None or len(o)==0: return dict(n=0)
    return dict(n=int(len(o)),hit=round((o.status=='HIT_T1').mean()*100,1),stopped=round((o.status=='STOPPED').mean()*100,1),
                avg_ret=round(o.ret.mean()*100,2),median_ret=round(o.ret.median()*100,2),pos=round((o.ret>0).mean()*100,1))
