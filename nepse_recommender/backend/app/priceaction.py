"""Price-action recommender (long only). Reads market structure, not indicators:
swing highs/lows -> trend structure (HH+HL), support/resistance, candle patterns -> a plan with ENTRY, STOP-LOSS, T1, T2, TRAIL.
Pivots use 3 bars each side and only count once confirmed (no look-ahead)."""
import numpy as np, pandas as pd
from .engine import FEE,SLIP
PN=3
def pivots(h,l):
    n=len(h); sh=[];sl=[]
    for p in range(PN,n-PN):
        if h[p]==max(h[p-PN:p+PN+1]) and h[p]>max(h[p-PN:p]): sh.append(p)
        if l[p]==min(l[p-PN:p+PN+1]) and l[p]<min(l[p-PN:p]): sl.append(p)
    return np.array(sh),np.array(sl)
def candle(o,h,l,c,i):
    body=abs(c[i]-o[i]); rng=h[i]-l[i]
    if rng<=0: return None
    lw=min(o[i],c[i])-l[i]; clv=(c[i]-l[i])/rng
    if c[i]>=o[i] and clv>=.6 and lw>=max(2*body,.4*rng): return 'hammer / pin bar'
    if i>0 and c[i]>o[i] and o[i-1]>c[i-1] and c[i]>=o[i-1] and o[i]<=c[i-1] and clv>=.6: return 'bullish engulfing'
    return None
def plan_at(I,sh,sl,i,atr_cap=.045,min_rr=1.5,max_risk=.12):
    """Return a trade plan dict if bar i is a valid price-action setup, else None."""
    o,h,l,c,atr=I['o'],I['h'],I['l'],I['c'],I['atr']
    a=sh[sh<=i-PN]; b=sl[sl<=i-PN]
    if len(a)<2 or len(b)<2 or np.isnan(atr[i]) or np.isnan(I['sma50'][i]): return None
    H1,H2,L1,L2=h[a[-2]],h[a[-1]],l[b[-2]],l[b[-1]]
    if not(H2>H1 and L2>L1 and c[i]>I['sma50'][i]) or atr[i]/c[i]>atr_cap: return None   # need HH + HL structure and price over 50-day
    cd=candle(o,h,l,c,i)
    if not cd: return None
    sup=L2; kind=None
    if l[i]<=sup+1.0*atr[i] and l[i]>=sup-.75*atr[i] and c[i]>sup: kind='Pullback to support'
    else:
        for k in a[::-1][:3]:                                     # breakout-retest of a recent swing high
            lvl=h[k]
            if i-k<=30 and (c[k+PN:i]>lvl).any() and abs(l[i]-lvl)<=.6*atr[i] and c[i]>lvl: kind='Breakout retest'; sup=lvl; break
    if not kind: return None
    entry=h[i]*1.002; stop=min(l[i],sup)-.25*atr[i]; R=entry-stop
    if R<=0 or R/entry>max_risk or R/entry<.01: return None
    ar=a[a>=i-250]; up=h[ar][h[ar]>entry*1.005]; res=float(up.min()) if len(up) else None   # resistance = nearest swing high above (last 250 bars)
    t1=res if (res and res-entry>=min_rr*R) else entry+2*R
    if res and res-entry<min_rr*R: return None                     # resistance too close: no room to run
    t2=max(t1+(t1-entry),entry+3.5*R) if res else entry+4*R
    return dict(kind=kind,candle=cd,entry=entry,stop=stop,t1=t1,t2=t2,R=R,res=res,sup=sup,H=(H1,H2),L=(L1,L2))
def trade(I,sh,sl,i,pl,p_hold=60):
    """Execute a plan like a trader: buy-stop valid 3 bars, sell half at T1 (stop to breakeven), rest at T2 or trailing under higher lows."""
    o,h,l,c=I['o'],I['h'],I['l'],I['c']; n=len(c); e=None
    for j in range(i+1,min(n,i+4)):
        if h[j]>=pl['entry']: e=j; break
        if l[j]<pl['stop']: return None                         # idea invalidated before entry
    if e is None: return None
    ep=max(o[e],pl['entry'])
    if ep>pl['entry']*1.03: return None
    stop=pl['stop']; half=False; g1=0.0; j=e; ex=None
    net=lambda x:(x*(1-SLIP-FEE))/(ep*(1+SLIP+FEE))-1
    while j<n:
        if l[j]<=stop and not(j==e and False):
            x=min(o[j],stop) if j>e else stop; r=net(x)
            return (e,j,ep,net(x) if not half else .5*g1+.5*r,half)
        if not half and h[j]>=pl['t1']: half=True; g1=net(pl['t1']); stop=max(stop,ep)
        if half and h[j]>=pl['t2']: return (e,j,ep,.5*g1+.5*net(pl['t2']),True)
        if half:                                                  # trail rest under newest confirmed higher low
            b=sl[sl<=j-PN]; 
            if len(b): stop=max(stop,l[b[-1]]-.1*I['atr'][j]) if l[b[-1]]>ep*.98 else stop
        if j-e>=p_hold: x=c[j]; r=net(x); return (e,j,ep,(.5*g1+.5*r) if half else r,half)
        j+=1
    x=c[n-1]; r=net(x); return (e,n-1,ep,(.5*g1+.5*r) if half else r,half)
def backtest_pa(U,p,start='2019-01-01',use_regime=True,min_rr=1.5,max_risk=.12):
    rows=[]
    for sym in U.f:
        I=U.ind(sym); sh,sl=pivots(I['h'],I['l']); liq=(I['trank']<=p.top_liq)&(I['turn']>=p.min_turn); last_exit=-1
        for i in range(210,len(I['c'])-1):
            if i<=last_exit or I['idx'][i]<pd.Timestamp(start) or not liq[i]: continue
            if use_regime and not I['reg'][i]: continue
            pl=plan_at(I,sh,sl,i,min_rr=min_rr,max_risk=max_risk)
            if not pl: continue
            t=trade(I,sh,sl,i,pl)
            if t: e,j,ep,ret,half=t; last_exit=j; rows.append(dict(sym=sym,sig=I['idx'][i],entry=I['idx'][e],exit=I['idx'][j],ep=ep,net=ret,rf=pl['R']/pl['entry'],kind=pl['kind'],half=half,hold=j-e,ret60=I['ret60'][i],xp=ep*(1+ret)))
    return pd.DataFrame(rows)

def setting_up(I,sh,sl,i):
    """Uptrend structure (HH+HL) and price pulled back into the support zone, but no reversal candle yet -> alert levels."""
    a=sh[sh<=i-PN]; b=sl[sl<=i-PN]; atr=I['atr'][i]; c=I['c'][i]
    if len(a)<2 or len(b)<2 or np.isnan(atr) or np.isnan(I['sma50'][i]): return None
    if not(I['h'][a[-1]]>I['h'][a[-2]] and I['l'][b[-1]]>I['l'][b[-2]] and c>I['sma50'][i]) or atr/c>.045: return None
    sup=I['l'][b[-1]]
    if not(c>sup and I['l'][i]<=sup+1.5*atr): return None
    return dict(support=float(sup),stop=float(sup-.25*atr),last_high=float(I['h'][a[-1]]),close=float(c))
def status_today(I,sh,sl,i,min_rr=1.5,max_risk=.12):
    """Look back 3 sessions: is there a still-valid plan (not yet triggered / just triggered)?"""
    for back in (0,1,2):
        j=i-back; pl=plan_at(I,sh,sl,j,min_rr=min_rr,max_risk=max_risk)
        if not pl: continue
        hi=I['h'][j+1:i+1].max() if back else -1; lo=I['l'][j+1:i+1].min() if back else 1e9
        if lo<pl['stop']: continue                       # idea invalidated
        trig=back>0 and hi>=pl['entry']
        if trig and I['c'][i]>pl['entry']*1.03: continue # already ran away: don't chase
        return dict(pl,age=back,state='TRIGGERED: manage the trade' if trig else ('NEW: buy-stop order for tomorrow' if back==0 else 'LIVE: buy-stop still waiting'),date=str(I['idx'][j].date()))
    return None
