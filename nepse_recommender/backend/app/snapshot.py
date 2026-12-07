"""Builds the dashboard snapshot (one JSON document) from the database and stores it in nb_snapshots."""
import json, datetime as dt, numpy as np, pandas as pd
from . import data, learn, report, spec_report
from .engine import Universe
def npt_today(): return (dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=5,minutes=45)).date().isoformat()     # Nepal time = UTC+5:45
def npt_weekday(): return (dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=5,minutes=45)).weekday()
def heavy_due(repo,force=False):
    """The slow parts (weekly re-tune, full backtests) run on Fridays, on demand, or when nothing is cached yet."""
    return force or npt_weekday()==4 or learn.cached_backtest(repo) is None or not learn.cached(repo,'spec_heavy') or not learn.cached(repo,'longterm_list')
def build(repo,since='2019-01-01',force_heavy=False,top_n=130,window=432):
    today=npt_today(); p=learn.load_params(repo); pr=data.load_prices(repo,since); ix=data.load_index(repo,since); meta=data.load_meta(repo); fund=data.load_fundamentals(repo)
    sect=dict(zip(meta.symbol,meta.sector)); names=dict(zip(meta.symbol,meta.name)); U=Universe(pr,ix,p); asof=str(U.last.date()); prev=str(U.ic.index[-2].date())
    note_heavy=None
    if heavy_due(repo,force_heavy):                                              # ---- slow, weekly
        new,note_heavy=learn.retune(repo,U,today)
        if new!=p: p=new; U=Universe(pr,ix,p)
        repo.upsert('nb_backtest_runs',[dict(run_date=today,name='longterm_list',metrics=json.dumps(report.long_term(U,fund,sect),default=float))])
        learn.full_backtest(repo,U,p,today)
        sp,h=spec_report.build(pr,meta); repo.upsert('nb_backtest_runs',[dict(run_date=today,name='spec_heavy',metrics=json.dumps(h,default=float))])
    else: sp,_=spec_report.build(pr,meta,cached_heavy=learn.cached(repo,'spec_heavy'))
    cal=learn.cached_backtest(repo); lt=learn.cached(repo,'longterm_list') or []
    for x in lt:                                                                   # refresh list prices from today's data
        if x['symbol'] in U.f: x['price']=round(float(U.f[x['symbol']].close_raw.iloc[-1]),1)
    learn.grade(repo,U,p,today)                                                    # grade yesterday's advice against what NEPSE really did
    buys,watch,avoid=report.scan(U,p,cal); pa_act,pa_wait=report.pa_scan(U,p)
    recs=[dict(rec_date=asof,symbol=b['symbol'],kind='BUY',score=b['hit_rate'],price=b['price'],stop=b['stop'],t1=b['t1'],confidence=b['confidence'],note=' | '.join(b['why'])) for b in buys]
    recs+=[dict(rec_date=asof,symbol=a['symbol'],kind='AVOID',score=a['sev'],price=a['price'],note=a['why'][0]) for a in avoid]
    recs+=[dict(rec_date=asof,symbol=l['symbol'],kind='LONGTERM',score=l['score'],price=l['price'],note=l['why'][0]) for l in lt]
    recs+=[dict(rec_date=asof,symbol=x['symbol'],kind='PA',score=x['rr'],price=x['entry'],stop=x['stop'],t1=x['t1'],confidence='experimental',note=x['kind']) for x in pa_act]
    recs+=[dict(rec_date=asof,symbol=x['symbol'],kind='SPEC_'+v,score=x['traded'],price=x['close'],stop=x['stop'],t1=x['target'],confidence='research',note='spec variant '+v) for v in 'ABC' for x in sp['today'][v]]
    repo.upsert('nb_recommendations',recs)
    # ---- dashboard payload (same shape the frontend expects)
    dates=list(ix.date.iloc[-window:]); ic=U.ic.iloc[-window:]; liq=U.turn.iloc[-1].dropna().sort_values(ascending=False); keep=[s for s in liq.index if s in U.f and U.f[s].index[-1]==U.last][:top_n]
    stocks={}
    for s in keep:
        g=U.f[s].reindex(pd.to_datetime(dates)); c=g.close.ffill().bfill(); r=lambda col:[round(float(x),1) for x in g[col].fillna(c).ffill().bfill()]
        stocks[s]=dict(n=names.get(s,s),s=sect.get(s,''),o=r('open'),h=r('high'),l=r('low'),c=[round(float(x),1) for x in c],v=[int(x) for x in g.volume.fillna(0)])
    mv=report.movers(pr,asof,prev,sect)
    for k in ('gainers','losers','top_volume','top_turnover'):
        for x in mv[k]: x['name']=names.get(x['symbol'],x['symbol'])
    for L in (lt,): 
        for x in L: x['name']=names.get(x['symbol'],x['symbol'])
    snap=dict(asof=asof,prev=prev,generated=today,dates=dates,idx=[round(float(x),2) for x in ic.values],breadth=[round(float(x),3) if x==x else None for x in U.breadth.reindex(ic.index)],
        stocks=stocks,longterm=lt,movers=mv,backtest=cal,model_note=note_heavy or (repo.read('nb_model_params').iloc[-1].note if len(repo.read('nb_model_params')) else 'default settings'),
        names={k:v['n'] for k,v in stocks.items()},spec=sp,pa=dict(active=pa_act,waiting=pa_wait),live=learn.live_record(repo),params=p.d())
    repo.upsert('nb_snapshots',[dict(kind='dashboard',snapshot_date=asof,payload=json.dumps(snap,default=float,separators=(',',':')),generated_at=dt.datetime.now(dt.timezone.utc).isoformat())])
    return snap
