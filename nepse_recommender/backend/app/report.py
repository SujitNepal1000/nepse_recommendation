"""Turn the latest data into plain-English recommendations + dashboard data."""
import json, numpy as np, pandas as pd
from .engine import *
SEV={'Banking':'Commercial Banks','Dev Banks':'Development Banks'}
def regime_text(U):
    ic=U.ic; ok=bool(U.entry_ok.iloc[-1]); b=float(U.breadth.iloc[-1])
    return dict(on=ok,index=float(ic.iloc[-1]),prev=float(ic.iloc[-2]),sma100=float(ic.rolling(100).mean().iloc[-1]),sma200=float(ic.rolling(200).mean().iloc[-1]),breadth=b,
      breadth_prev=float(U.breadth.iloc[-2]),kill=bool(b<U.p.kill),
      headline='Market is in an uptrend: buying ideas are allowed' if ok else 'Market is weak: the system is NOT recommending new purchases right now',
      detail=('The NEPSE index is above its 100-day average and most stocks are trending up.' if ok else
              f"The NEPSE index ({ic.iloc[-1]:,.0f}) is below its 100-day average ({ic.rolling(100).mean().iloc[-1]:,.0f}) and only {b*100:.0f}% of stocks are above their 50-day average (needs more than 50%). Historically, buying in this condition has lost money more often, so waiting is the safer plan."))
def confidence(cal,on):
    s=(cal or {}).get('signals_regime_on' if on else 'signals_regime_off',{}); h=s.get('hit',0); n=s.get('n',0)
    lvl='High' if (h>=60 and n>=100) else 'Medium' if (h>=50 and n>=60) else 'Low'
    return lvl,h,n
def why_buy(I,i,sym):
    c=I['c'][i]; m=masks(I,Params()); t=[]
    if m['A'][i]: t.append('closed above its highest price of the last 20 days')
    if m['B'][i]: t.append('broke out the day after a quiet "inside" day')
    if m['C'][i]: t.append('broke out after its daily price swings narrowed')
    return [f"Uptrend: price {I['c'][i]:.0f} is above its 50-day ({I['sma50'][i]:.0f}) and 200-day ({I['sma200'][i]:.0f}) averages.",
            f"Strong stock: only {abs(I['off_high'][i])*100:.1f}% below its 1-year high, up {I['ret60'][i]*100:.0f}% in 60 days (not overheated).",
            "Trigger today: "+' and '.join(t)+".",f"Moderate risk: typical daily move is {I['atrp'][i]*100:.1f}%."]
def scan(U,p,cal):
    last=U.last; buys=[];watch=[];avoid=[]; reg=bool(U.entry_ok.iloc[-1]); lvl,h,n=confidence(cal,reg)
    for sym in U.f:
        if U.f[sym].index[-1]!=last: continue
        I=U.ind(sym); i=len(I['c'])-1; m=masks(I,p); c=I['c'][i]; raw=float(U.f[sym].close_raw.iloc[-1]); k=raw/c
        base=dict(symbol=sym,price=round(raw,1),change=round((c/I['c'][i-1]-1)*100,2),volume=int(I['v'][i]),atr=float(I['atr'][i]),hist=[round(float(x)*k,1) for x in I['c'][-60:]])
        if m['signal'][i] or m['watch'][i]:
            stop=c-p.stop_atr*I['atr'][i]; R=c-stop; row=dict(**base,buy_low=round(raw,1),buy_high=round(raw*1.03,1),stop=round(stop*k,1),t1=round((c+p.t_mult*R)*k,1),
                 risk_pct=round(R/c*100,1),trail=round(float(I['ll20'][i])*k,1),confidence=lvl,hit_rate=h)
            if m['signal'][i]:
                if reg: buys.append({**row,'why':why_buy(I,i,sym)})
                else: watch.append({**row,'why':['Signal fired, but the overall market is weak, so the system holds back. It becomes a real idea only if the market turns up.']+why_buy(I,i,sym)[:2],'trigger':round(raw,1)})
            else:
                trig=float(I['hh20'][i])*k
                watch.append({**row,'buy_low':round(trig*1.003,1),'buy_high':round(trig*1.03,1),'trigger':round(trig,1),
                  'why':[f"Healthy uptrend and only {(I['hh20'][i]/c-1)*100:.1f}% below its 20-day high.",f"Becomes a candidate only if it closes above {trig:.0f}"+(" AND the market turns up." if not reg else "."),"No close above that level = no trade."]})
        if m['avoid'][i]:
            below200=c<I['sma200'][i]
            avoid.append(dict(**base,sev=float((I['ll10'][i]-c)/I['atr'][i]+(1 if below200 else 0)),exit_below=round(float(I['ll10'][i])*k,1),reclaim=round(float(I['sma50'][i])*k,1),
               why=[f"Fell below its 10-day low ({I['ll10'][i]*k:.0f}) and its 50-day average ({I['sma50'][i]*k:.0f}): the short-term trend has turned down."+(" Also under its 200-day average." if below200 else '')]))
    buys.sort(key=lambda x:-x['hit_rate']); watch.sort(key=lambda x:abs(x['price']-x['trigger'])/x['price']); avoid.sort(key=lambda x:-x['sev'])
    return buys,watch[:12],avoid[:12]
def long_term(U,fund,sect):
    if fund is None or len(fund)==0 or 'fiscal_year' not in fund.columns: return []
    q=fund.copy(); q['fy']=q.fiscal_year.str.split('/').str[0].astype(int); q4=q[q.quarter=='q4']; rows=[]
    for sym,g in q4.groupby('symbol'):
        if sym not in U.f: continue
        d=U.f[sym]; c=d.close
        if c.index[0]>pd.Timestamp('2019-06-30') or c.index[-1]!=U.last: continue
        g=g.sort_values('fy'); e=g.eps.dropna().tail(4)
        if len(e)<3 or (e<=0).any(): continue
        r=c.pct_change().dropna(); yrs=(c.index[-1]-c.index[0]).days/365.25; roll=(c/c.shift(750)-1).dropna()
        c5=c[c.index>=c.index[-1]-pd.Timedelta(days=1826)]
        raw=float(d.close_raw.iloc[-1]); roe=g.roe.dropna().tail(3).mean(); nw=g.net_worth.dropna(); dps=g.dps.dropna()
        rows.append(dict(symbol=sym,sector=sect.get(sym,''),price=raw,pe=raw/e.iloc[-1],pb=raw/nw.iloc[-1] if len(nw) and nw.iloc[-1]>0 else np.nan,roe=roe,
          dy=(dps.iloc[-1]/raw) if len(dps) else 0,eps_min=e.min(),eps_g=((e.iloc[-1]/e.iloc[0])**(1/(len(e)-1))-1) if e.iloc[0]>0 else np.nan,
          cagr=(c.iloc[-1]/c.iloc[0])**(1/yrs)-1,cagr5=(c5.iloc[-1]/c5.iloc[0])**(1/((c5.index[-1]-c5.index[0]).days/365.25))-1,mdd=(c/c.cummax()-1).min(),
          roll3=(roll>0).mean() if len(roll) else np.nan,turn=(d.close*d.volume).tail(250).median(),bad=int((r.abs()>.115).sum()),off_high=c.iloc[-1]/c.tail(250).max()-1,above200=bool(c.iloc[-1]>c.tail(200).mean())))
    D=pd.DataFrame(rows)
    if D.empty: return []
    D=D[(D.bad<=2)&(D.roe>=8)&(D.turn>=3e6)&(D.pe>0)&(D.pe<=35)].copy()
    rk=lambda s,a=True:s.rank(pct=True,ascending=a)
    D['score']=100*(.35*(.3*rk(D.cagr)+.2*rk(D.cagr5)+.25*rk(D.mdd)+.25*rk(D.roll3.fillna(0)))+.35*(.4*rk(D.roe)+.3*rk(D.eps_g.fillna(-1))+.3*rk(D.eps_min))+.2*(.5*rk(D.pe,False)+.3*rk(D.pb.fillna(9),False)+.2*rk(D.dy))+.1*rk(D.turn))
    out=[];cnt={}
    for _,r in D.sort_values('score',ascending=False).iterrows():
        if cnt.get(r.sector,0)>=(7 if r.sector=='Banking' else 6 if r.sector=='Dev Banks' else 4): continue
        cnt[r.sector]=cnt.get(r.sector,0)+1
        out.append(dict(symbol=r.symbol,sector=SEV.get(r.sector,r.sector.title()),price=round(r.price,1),score=round(r.score),pe=round(r.pe,1),pb=round(r.pb,1) if r.pb==r.pb else None,roe=round(r.roe,1),
          dy=round(r.dy*100,1),cagr=round(r.cagr*100),cagr5=round(r.cagr5*100),mdd=round(r.mdd*100),below_trend=not r.above200,
          why=[f"Profitable every year (return on equity {r.roe:.0f}%); valuation P/E {r.pe:.0f}, dividend about {r.dy*100:.1f}% of price.",
               f"Fell at most {abs(r.mdd)*100:.0f}% from a peak since 2019; up in {r.roll3*100:.0f}% of all 3-year periods."+(" Currently below its 200-day trend: buy slowly." if not r.above200 else '')]))
        if len(out)==20: break
    return out
def movers(prices,last,prev,sect):
    a=prices[prices.date==last].set_index('symbol'); b=prices[prices.date==prev].set_index('symbol')
    j=a.join(b[['close']],rsuffix='_p',how='inner'); j['chg']=(j.close/j.close_p-1)*100
    j['sector']=[sect.get(s,'') for s in j.index]; j['turnover']=j.close_raw*j.volume
    f=lambda d:[dict(symbol=s,price=round(r.close_raw,1),change=round(r.chg,2),volume=int(r.volume),turnover=round(r.turnover),sector=r.sector,circuit=bool(abs(r.chg)>=9.5)) for s,r in d.iterrows()]
    return dict(gainers=f(j[j.chg>0].sort_values('chg',ascending=False).head(20)),losers=f(j[j.chg<0].sort_values('chg').head(20)),
        top_volume=f(j.sort_values('volume',ascending=False).head(20)),top_turnover=f(j.sort_values('turnover',ascending=False).head(20)),
        adv=int((j.chg>0).sum()),dec=int((j.chg<0).sum()),flat=int((j.chg==0).sum()))

def pa_scan(U,p):
    """Price-action plans for today: active setups (entry/stop/T1/T2) and stocks 'setting up'."""
    from .priceaction import pivots,status_today,setting_up
    act=[];wait=[];on=bool(U.entry_ok.iloc[-1])
    for sym in U.f:
        if U.f[sym].index[-1]!=U.last: continue
        I=U.ind(sym); i=len(I['c'])-1
        if not(I['trank'][i]<=p.pa_liq and I['turn'][i]>=p.min_turn): continue
        sh,sl=pivots(I['h'],I['l']); k=float(U.f[sym].close_raw.iloc[-1])/I['c'][i]; base=dict(symbol=sym,price=round(float(U.f[sym].close_raw.iloc[-1]),1),change=round((I['c'][i]/I['c'][i-1]-1)*100,2),hist=[round(float(x)*k,1) for x in I['c'][-60:]])
        st=status_today(I,sh,sl,i)
        if st:
            rs=st['entry']-st['stop']; act.append(dict(**base,kind=st['kind'],candle=st['candle'],state=st['state'],signal_date=st['date'],market_on=on,entry=round(st['entry']*k,1),stop=round(st['stop']*k,1),
              t1=round(st['t1']*k,1),t2=round(st['t2']*k,1),risk_pct=round(rs/st['entry']*100,1),rr=round((st['t1']-st['entry'])/rs,1),
              why=[f"Uptrend structure (higher highs and higher lows) with a {st['candle']} at "+('support' if st['kind'].startswith('Pull') else 'a retested breakout level')+'.',
                   f"Buy-stop at {st['entry']*k:.1f}; if hit, stop-loss {st['stop']*k:.1f}; sell half at {st['t1']*k:.1f}, rest at {st['t2']*k:.1f} or when price closes below its latest higher low."]))
        else:
            su=setting_up(I,sh,sl,i)
            if su: wait.append(dict(**base,support=round(su['support']*k,1),stop=round(su['stop']*k,1),why=[f"Pulling back toward support {su['support']*k:.0f} in an uptrend. Wait for a hammer or engulfing candle there; buy above its high with the stop under {su['stop']*k:.0f}."]))
    return act,wait[:12]
