"""NEPSE_TREND_FIB_VOL_BREADTH_V1 (spec dated 6 Dec 2026): variants A/B/C, next-open entry, stop = low - 0.5 ATR, 3R target, 20-session time exit, stop-first rule, spec sizing and fees."""
import numpy as np, pandas as pd, math, sys, warnings; warnings.filterwarnings('ignore')
CFG=dict(sma_f=50,sma_s=200,atr=14,vavg=20,vmult=1.20,look=60,rexp=.08,f1=.382,f2=.618,bmin=.50,atr_buf=.5,rr=3.0,hold=20,cap0=1_000_000,risk=5000,maxpos_val=150_000,maxpos=5)
def fees(v,sell):
    r=.0036 if v<=50_000 else .0033 if v<=500_000 else .0031 if v<=2_000_000 else .0027 if v<=10_000_000 else .0024
    return max(10,r*v)+.00015*v+(25 if sell else 0)            # brokerage slab (min Rs10) + SEBON 0.015% + DP Rs25 on sale
def clean_bars(p):
    """p: DataFrame(symbol,date,open,high,low,close,volume) -> (valid bars, number of invalid bars excluded). Raw rows are never modified."""
    p=p.copy(); p['date']=pd.to_datetime(p['date'])
    ok=(p.high>=p[['open','close']].max(axis=1))&(p.low<=p[['open','close']].min(axis=1))&(p.high>=p.low)&(p[['open','high','low','close']]>0).all(axis=1)&(p.volume>0)
    return p[ok].sort_values(['symbol','date']).reset_index(drop=True), int((~ok).sum())
def features(p):
    S={}
    for sym,g in p.groupby('symbol'):
        g=g.reset_index(drop=True); n=len(g); o,h,l,c,v=[g[k].values.astype(float) for k in ('open','high','low','close','volume')]
        if n<CFG['sma_s']+5: continue
        s=pd.Series
        pc=np.r_[np.nan,c[:-1]]; tr=np.maximum(h-l,np.maximum(abs(h-pc),abs(l-pc)))
        d=dict(date=g.date.values,o=o,h=h,l=l,c=c,v=v,sma50=s(c).rolling(50).mean().values,sma200=s(c).rolling(200).mean().values,atr=s(tr).rolling(14).mean().values,
               avgv=s(v).rolling(20).mean().shift(1).values,ph=np.r_[np.nan,h[:-1]],rl=s(l).rolling(60).min().shift(1).values,rh=s(h).rolling(60).max().shift(1).values)
        d['up_leg']=np.array([ (np.argmax(h[i-60:i])>np.argmin(l[i-60:i])) if i>=60 else False for i in range(n)])
        S[sym]=d
    return S
def breadth(S):
    ser={}
    for sym,d in S.items():
        ok=~np.isnan(d['sma200']); b=(d['c']>d['sma50'])&(d['sma50']>d['sma200'])
        ser[sym]=pd.DataFrame({'el':ok.astype(int),'bu':(ok&b).astype(int)},index=d['date'])
    el=sum(x.el.reindex(sorted({t for y in ser.values() for t in y.index}),fill_value=0) for x in ser.values()) if False else None
    A=pd.concat({k:v for k,v in ser.items()},axis=1)
    elg=A.xs('el',axis=1,level=1).sum(axis=1); bul=A.xs('bu',axis=1,level=1).sum(axis=1); return (bul/elg).where(elg>0),bul,elg
def signals(S,br,variant):
    out=[]
    for sym,d in S.items():
        o,h,l,c,v=d['o'],d['h'],d['l'],d['c'],d['v']; R=d['rh']-d['rl']; f382=d['rh']-.382*R; f618=d['rh']-.618*R
        with np.errstate(invalid='ignore'):
            A=(c>d['sma50'])&(d['sma50']>d['sma200'])&(c>o)&(c>d['ph'])&(d['rh']>=d['rl']*1.08)&(l>=f618)&(l<=f382)&(c>f382)
            B=A&(v>=1.20*d['avgv']); 
        m=A if variant=='A' else B
        if variant=='C': m=B&(br.reindex(d['date']).values>=.50)
        for i in np.where(m&~np.isnan(d['atr'])&~np.isnan(d['avgv']))[0]:
            if i+1<len(c): out.append((sym,i,d['date'][i],c[i]*v[i],bool(d['up_leg'][i])))
    return out
def run(S,sigs,realistic=False,start=None,end=None):
    CG,SL=(.075,.003) if realistic else (0,0)
    by={};[by.setdefault(S[s]['date'][i+1],[]).append((s,i,rk,ul)) for s,i,_,rk,ul in sigs]
    idx={s:{t:k for k,t in enumerate(d['date'])} for s,d in S.items()}
    dates=sorted({t for d in S.values() for t in d['date']}); cash=CFG['cap0']; pos={}; trades=[]; eq=[]; rej={'gap_stop':0,'cash_slots':0,'lock':0}
    for t in dates:
        if t in by:
            for s,i,rk,ul in sorted(by[t],key=lambda x:(-x[2],x[0])):
                d=S[s]; j=idx[s][t]
                if s in pos: continue
                if len(pos)>=CFG['maxpos']: rej['cash_slots']+=1; continue
                ep=d['o'][j]; stop=d['l'][i]-.5*d['atr'][i]
                if ep<=stop or stop<=0: rej['gap_stop']+=1; continue
                if realistic and ep>=d['c'][i]*1.095: rej['lock']+=1; continue
                R=ep-stop; q=int(min(math.floor(CFG['risk']/R),math.floor(CFG['maxpos_val']/ep)))
                fp=ep*(1+SL)
                while q>0 and q*fp+fees(q*fp,False)>cash: q-=1
                if q<=0: rej['cash_slots']+=1; continue
                cash-=q*fp+fees(q*fp,False); pos[s]=dict(q=q,ep=ep,fp=fp,stop=stop,tgt=ep+3*R,n=0,sig=d['date'][i],ent=t,up=ul,risk=q*R,last=ep,buy_fee=fees(q*fp,False))
        for s in list(pos):
            d=S[s]; j=idx[s].get(t)
            if j is None: continue
            P=pos[s]; P['n']+=1; o,h,l,c=d['o'][j],d['h'][j],d['l'][j],d['c'][j]; x=None;why=None
            if o<=P['stop']: x,why=o,'gap_stop'
            elif o>=P['tgt']: x,why=o,'gap_target'
            elif l<=P['stop'] and h>=P['tgt']: x,why=P['stop'],'stop(both)'
            elif l<=P['stop']: x,why=P['stop'],'stop'
            elif h>=P['tgt']: x,why=P['tgt'],'target'
            elif P['n']>=CFG['hold']: x,why=c,'time'
            P['last']=c
            if x is not None:
                xp=x*(1-SL); proc=P['q']*xp-fees(P['q']*xp,True); cash+=proc; cost=P['q']*P['fp']+P['buy_fee']; net=proc-cost
                if net>0: cash-=net*CG; net*=(1-CG)
                trades.append(dict(sym=s,signal=P['sig'],entry=P['ent'],exit=t,ep=P['ep'],xp=x,q=P['q'],why=why,net=net,R=net/P['risk'] if P['risk'] else np.nan,hold=P['n'],up=P['up'])); del pos[s]
        eq.append((t,cash+sum(P['q']*P['last'] for P in pos.values())))
    for s,P in pos.items(): trades.append(dict(sym=s,signal=P['sig'],entry=P['ent'],exit=pd.NaT,ep=P['ep'],xp=P['last'],q=P['q'],why='OPEN',net=P['q']*P['last']-P['q']*P['fp'],R=np.nan,hold=P['n'],up=P['up']))
    return pd.DataFrame(trades),pd.Series(dict(eq)),rej
def stats(t,eq=None):
    t=t[t.why!='OPEN']
    if len(t)==0: return dict(trades=0)
    w=t.net[t.net>0].sum(); l=abs(t.net[t.net<=0].sum()); r=t.R.dropna()
    out=dict(trades=len(t),win=round((t.net>0).mean()*100,1),net=round(t.net.sum()),PF=round(w/l,2) if l else 99,avgR=round(r.mean(),2),tgt=round(t.why.isin(['target','gap_target']).mean()*100,1),stop=round(t.why.isin(['stop','gap_stop','stop(both)']).mean()*100,1),time=round((t.why=='time').mean()*100,1),hold=round(t.hold.mean(),1))
    if len(r)>2: out['t_stat']=round(r.mean()/(r.std()/math.sqrt(len(r))),2)
    if eq is not None and len(eq): out['maxDD%']=round(((eq/eq.cummax())-1).min()*100,1)
    return out
