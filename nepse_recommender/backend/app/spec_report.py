"""Spec strategy (NEPSE_TREND_FIB_VOL_BREADTH_V1) report: backtest (heavy, cached weekly), today's signals and the forward buy watchlist (light, daily)."""
import math, numpy as np, pandas as pd
from . import spec_strategy as sb
def _cl(d): return {k:(None if (isinstance(v,float) and v!=v) else float(v) if isinstance(v,(np.floating,float)) else int(v) if isinstance(v,np.integer) else v) for k,v in d.items()}
def _free(S,sg,real=False):
    old=(sb.CFG['maxpos'],sb.CFG['cap0']); sb.CFG['maxpos']=999; sb.CFG['cap0']=10**10      # every signal taken: removes the 5-slot selection effect
    try: t,_,_=sb.run(S,sg,realistic=real)
    finally: sb.CFG['maxpos'],sb.CFG['cap0']=old
    return t[t.why!='OPEN']
def prepare(prices):
    p,bad=sb.clean_bars(prices[['symbol','date','open','high','low','close','volume']]); S=sb.features(p); br,bul,elg=sb.breadth(S); return S,br,bul,elg,bad
def _legs(S,br,extra):
    out=[]
    for sym,d in S.items():
        R=d['rh']-d['rl']; f382=d['rh']-.382*R; f618=d['rh']-.618*R; b=br.reindex(d['date']).values
        with np.errstate(invalid='ignore'):
            m=(d['c']>d['sma50'])&(d['sma50']>d['sma200'])&(d['c']>d['o'])&(d['c']>d['ph'])&~np.isnan(d['atr']); fib=(d['rh']>=d['rl']*1.08)&(d['l']>=f618)&(d['l']<=f382)&(d['c']>f382)
            if extra=='base': m&=(b>=.5)
            elif extra=='fib_b': m&=fib&(b>=.5)
            elif extra=='B_lowb': m&=fib&(d['v']>=1.2*d['avgv'])&~(b>=.5)
        for i in np.where(m)[0]:
            if i+1<len(d['c']): out.append((sym,i,d['date'][i],d['c'][i]*d['v'][i],bool(d['up_leg'][i])))
    return out
def _tomorrow(d):
    s=pd.Series; rh=s(d['h']).rolling(60).max().values; rl=s(d['l']).rolling(60).min().values; R=rh-rl
    return dict(rh=rh,rl=rl,f382=rh-.382*R,f618=rh-.618*R,av=s(d['v']).rolling(20).mean().values,liq=s(d['c']*d['v']).rolling(20).median().values)
def _tiers(d,T):
    c,atr=d['c'],d['atr']; trend=(c>d['sma50'])&(d['sma50']>d['sma200']); rng=T['rh']>=1.08*T['rl']; liq=T['liq']>=1e6
    with np.errstate(invalid='ignore'):
        return trend,rng,trend&rng&liq&(c>=T['f618'])&(c<=T['f382']+.5*atr),trend&rng&liq&(c>T['f382']+.5*atr)&(c<=T['f382']+2*atr)
def heavy(S,br,bul,elg,bad):
    """Backtest tables, equity curves, ledger, edge decomposition and the ranking evidence. Slow (minutes): cache it."""
    out=dict(cfg=sb.CFG,invalid_bars=bad,eligible=len(S),variants={},ledger=[],equity={},decomp={},by_year={})
    for v in 'ABC':
        sg=sb.signals(S,br,v); t,eq,rej=sb.run(S,sg); tr,eqr,_=sb.run(S,sg,realistic=True); tt=t[t.why!='OPEN']
        out['variants'][v]=dict(signals=len(sg),rejected=rej,spec=_cl(sb.stats(t,eq)),real=_cl(sb.stats(tr,eqr)),free_spec=_cl(sb.stats(_free(S,sg))),free_real=_cl(sb.stats(_free(S,sg,True))),
            early=_cl(sb.stats(tt[tt.exit<'2023-01-01'])),recent=_cl(sb.stats(tt[tt.exit>='2023-01-01'])),oos_real=_cl(sb.stats(tr[(tr.why!='OPEN')&(tr.exit>='2023-01-01')])))
        out['by_year'][v]={str(y):dict(n=len(g),net=round(float(g.net.sum())),win=round(float((g.net>0).mean()*100)),pf=round(float(g.net[g.net>0].sum()/abs(g.net[g.net<=0].sum())),2) if (g.net<=0).any() else 99) for y,g in tt.groupby(tt.exit.dt.year)}
        out['equity'][v]=[[str(i.date()),round(float(x))] for i,x in eq.resample('W').last().dropna().items()]
        if v=='C':
            for r in t.itertuples(): out['ledger'].append(dict(sym=r.sym,signal=str(pd.Timestamp(r.signal).date()),entry=str(pd.Timestamp(r.entry).date()),exit=None if pd.isna(r.exit) else str(pd.Timestamp(r.exit).date()),ep=round(float(r.ep),1),xp=round(float(r.xp),1),q=int(r.q),why=r.why,net=round(float(r.net)),R=None if r.R!=r.R else round(float(r.R),2),hold=int(r.hold)))
    for k,l in (('base','Trend + candle + prior-high break + breadth (no Fib/volume)'),('fib_b','A + breadth (Fib, no volume)'),('B_lowb','Variant B signals when breadth < 50%')): out['decomp'][k]=dict(label=l,**_cl(sb.stats(_free(S,_legs(S,br,k)))))
    out['decomp']['C']=dict(label='Variant C (Fib + volume + breadth)',**out['variants']['C']['free_spec'])
    H=10; ev={k:[0,0] for k in ('ready','build','trend_rng','all')}
    for sym,d in S.items():                                   # does the READY ranking predict a valid signal within 10 sessions? (gate-open days only)
        T=_tomorrow(d); trend,rng,ready,build=_tiers(d,T); n=len(d['c']); o,h,l,c,v=d['o'],d['h'],d['l'],d['c'],d['v']; R=d['rh']-d['rl']; f382=d['rh']-.382*R; f618=d['rh']-.618*R
        with np.errstate(invalid='ignore'): A=(c>d['sma50'])&(d['sma50']>d['sma200'])&(c>o)&(c>d['ph'])&(d['rh']>=d['rl']*1.08)&(l>=f618)&(l<=f382)&(c>f382)&~np.isnan(d['atr'])
        gate=br.reindex(d['date']).values>=.5; C=A&(v>=1.2*d['avgv'])&gate; fC=np.array([C[i+1:i+1+H].any() if i+1<n else False for i in range(n)]); valid=np.arange(n)>=260; valid[-H:]=False
        for k,m in (('ready',ready),('build',build),('trend_rng',trend&rng),('all',np.ones(n,bool))):
            sel=m&valid&gate; ev[k][0]+=int(sel.sum()); ev[k][1]+=int((sel&fC).sum())
    out['evidence']=dict(horizon=H,C={k:dict(n=v[0],hit=round(v[1]/v[0]*100,1) if v[0] else None) for k,v in ev.items()})
    return out
def light(S,br,bul,elg,meta):
    """Today's signals, rule-by-rule near misses and the forward watchlist. Fast."""
    nm=dict(zip(meta.symbol,meta.name)); sc=dict(zip(meta.symbol,meta.sector)); asof=max(d['date'][-1] for d in S.values()); b_now=float(br.dropna().iloc[-1])
    out=dict(asof=str(pd.Timestamp(asof).date()),spec='NEPSE_TREND_FIB_VOL_BREADTH_V1')
    out['breadth']=dict(ratio=b_now,bullish=int(bul.dropna().iloc[-1]),eligible=int(elg.dropna().iloc[-1]),pct_days_ok={str(y):round(float((g>=.5).mean()*100)) for y,g in br.dropna().groupby(br.dropna().index.year)},
        last_ok=str(br[br>=.5].index.max().date()) if (br>=.5).any() else None,series=[[str(i.date()),round(float(v),3)] for i,v in br.dropna().iloc[-250:].items()][::2])
    rows=[];ready=[];build=[];joiners=[];nel=bu=0
    for sym,d in S.items():
        if d['date'][-1]!=asof or np.isnan(d['atr'][-1]): continue
        i=len(d['c'])-1; c,o,h,l,v=d['c'][i],d['o'][i],d['h'][i],d['l'][i],d['v'][i]; T=_tomorrow(d); trend,rng,rd,bd=_tiers(d,T); atr=d['atr'][i]
        R=d['rh'][i]-d['rl'][i]; f382=d['rh'][i]-.382*R; f618=d['rh'][i]-.618*R
        if not np.isnan(R) and not np.isnan(d['avgv'][i]):
            rules=dict(trend=bool(c>d['sma50'][i]>d['sma200'][i]),candle=bool(c>o),brk=bool(c>d['ph'][i]),rng=bool(d['rh'][i]>=d['rl'][i]*1.08),fib=bool(f618<=l<=f382),reclaim=bool(c>f382),vol=bool(v>=1.2*d['avgv'][i]))
            A=all(rules[k] for k in ('trend','candle','brk','rng','fib','reclaim')); Bv=A and rules['vol']; fails=[k for k in rules if not rules[k]]
            entry=float(c); stop=float(l-.5*atr); Rr=entry-stop; q=int(min(math.floor(5000/Rr),math.floor(150000/entry))) if Rr>0 else 0
            rows.append(dict(symbol=sym,name=nm.get(sym,sym),sector=sc.get(sym,''),close=round(float(c),1),chg=round(float((c/d['c'][i-1]-1)*100),2),traded=float(c*v),rules=rules,A=bool(A),B=bool(Bv),C=bool(Bv and b_now>=.5),
                fails=fails,nfail=len(fails),stop=round(stop,1),target=round(entry+3*Rr,1),risk_pct=round(Rr/entry*100,1),qty=q))
        if np.isnan(T['f382'][i]): continue
        nel+=1; bu+=int(trend[i]); base=dict(symbol=sym,name=nm.get(sym,sym),sector=sc.get(sym,''),close=round(float(c),1),chg=round(float((c/d['c'][i-1]-1)*100),2),traded=float(T['liq'][i]),atr_pct=round(float(atr/c*100),1))
        if rd[i] or bd[i]:
            lo=min(max(l,T['f618'][i]),T['f382'][i]); stop=lo-.5*atr; ent=max(c,T['f382'][i]); Rr=ent-stop; q=int(min(math.floor(5000/Rr),math.floor(150000/ent))) if Rr>0 else 0
            pos='inside the zone' if c<=T['f382'][i] else f"{(c-T['f382'][i])/atr:.1f} ATR above the zone"
            (ready if rd[i] else build).append(dict(**base,tier='READY' if rd[i] else 'BUILDING',zone=[round(float(T['f618'][i]),1),round(float(T['f382'][i]),1)],pos=pos,
                trig=dict(low_between=[round(float(T['f618'][i]),1),round(float(T['f382'][i]),1)],close_above=round(float(max(T['f382'][i],h)),1),green=True,volume_min=int(1.2*T['av'][i])),
                plan=dict(entry=round(float(ent),1),stop=round(float(stop),1),target=round(float(ent+3*Rr),1),qty=q,risk_pct=round(float(Rr/ent*100),1)),
                why=[f"Uptrend: close {c:.0f} is above its 50-day ({d['sma50'][i]:.0f}) and 200-day ({d['sma200'][i]:.0f}) averages.",f"Last 60 days ranged {T['rl'][i]:.0f} to {T['rh'][i]:.0f}; the 38.2%-61.8% pullback zone is {T['f618'][i]:.0f}-{T['f382'][i]:.0f}.",f"Price is {pos}, so a reversal bar there is {'plausible soon' if rd[i] else 'possible after a dip'}."]))
        elif not trend[i]:
            s50,s200=d['sma50'][i],d['sma200'][i]
            if s50>s200 and c<s50 and (s50/c-1)<=.03: joiners.append(dict(**base,need=f"+{(s50/c-1)*100:.1f}% to close back above its 50-day ({s50:.0f})"))
            elif c>s50 and c>s200 and s50<=s200 and (s200/s50-1)<=.03: joiners.append(dict(**base,need=f"50-day average ({s50:.0f}) is {(s200/s50-1)*100:.1f}% below the 200-day ({s200:.0f}); needs time or a push higher"))
    out['today']=dict(A=[r for r in rows if r['A']],B=[r for r in rows if r['B']],C=[r for r in rows if r['C']],near=sorted([r for r in rows if 1<=r['nfail']<=2 and r['rules']['trend'] and not r['A']],key=lambda r:(r['nfail'],-r['traded']))[:14],counts=dict(trend=sum(r['rules']['trend'] for r in rows),n=len(rows)))
    out['recent_signals']={v:[dict(date=str(pd.Timestamp(x[2]).date()),symbol=x[0]) for x in sorted(sb.signals(S,br,v),key=lambda x:(x[2],x[0]))[-12:]] for v in 'ABC'}
    for L in (ready,build,joiners): L.sort(key=lambda r:-r['traded'])
    out['pipeline']=dict(asof=out['asof'],eligible=nel,bullish=bu,need_more=math.ceil(.5*nel)-bu,joiners_total=len(joiners),path_pct=round((bu+len(joiners))/nel*100,1) if nel else 0,ready=ready,building=build[:12],joiners=joiners[:12])
    return out
def build(prices,meta,cached_heavy=None):
    S,br,bul,elg,bad=prepare(prices); h=cached_heavy or heavy(S,br,bul,elg,bad); o=light(S,br,bul,elg,meta); o.update({k:h[k] for k in ('cfg','invalid_bars','eligible','variants','ledger','equity','decomp','by_year')}); o['pipeline']['evidence']=h['evidence']; return o,h
