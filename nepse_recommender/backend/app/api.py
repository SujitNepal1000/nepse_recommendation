"""Backend REST API (FastAPI). Read-only; every /api route needs the X-API-Key header when API_KEY is configured."""
import json, hmac
from fastapi import FastAPI, Depends, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .db import Repo
app=FastAPI(title='NEPSE Recommender API',version='1.0.0')
app.add_middleware(CORSMiddleware,allow_origins=[settings.frontend_origin],allow_methods=['GET'],allow_headers=['X-API-Key'])
_repo=None
def repo():
    global _repo
    if _repo is None: _repo=Repo()
    return _repo
def auth(x_api_key:str=Header(default='')):
    if settings.api_key and not hmac.compare_digest(x_api_key,settings.api_key): raise HTTPException(401,'invalid or missing X-API-Key')
def _snapshot(r:Repo):
    d=r.read('nb_snapshots',eq={'kind':'dashboard'},order='snapshot_date.desc',limit=1)
    if d.empty: raise HTTPException(503,'no snapshot yet: run the daily job')
    p=d.iloc[0].payload; return json.loads(p) if isinstance(p,str) else p
@app.get('/health')
def health(r:Repo=Depends(repo)):
    return dict(status='ok',database=r.backend,latest_price_date=r.latest('adjusted_daily_prices','trade_date'),latest_snapshot=r.latest('nb_snapshots','snapshot_date'))
@app.get('/api/dashboard',dependencies=[Depends(auth)])
def dashboard(r:Repo=Depends(repo)): return _snapshot(r)
@app.get('/api/recommendations',dependencies=[Depends(auth)])
def recommendations(kind:str|None=Query(None,description='BUY, AVOID, LONGTERM, PA, SPEC_A/B/C'),r:Repo=Depends(repo)):
    last=r.latest('nb_recommendations','rec_date'); d=r.read('nb_recommendations',eq={'rec_date':last} if last else None) if last else None
    if d is None or d.empty: return dict(rec_date=last,items=[])
    if kind: d=d[d.kind==kind.upper()]
    return dict(rec_date=last,items=json.loads(d.to_json(orient='records')))
@app.get('/api/spec',dependencies=[Depends(auth)])
def spec(r:Repo=Depends(repo)): return _snapshot(r)['spec']
@app.get('/api/stocks/{symbol}/prices',dependencies=[Depends(auth)])
def prices(symbol:str,days:int=Query(250,ge=1,le=1500),r:Repo=Depends(repo)):
    d=r.read('adjusted_daily_prices',columns='trade_date,open_price,high_price,low_price,close_price,volume',eq={'symbol':symbol.upper()},order='trade_date.desc',limit=days)
    if d.empty: raise HTTPException(404,'unknown symbol')
    return dict(symbol=symbol.upper(),adjusted=True,bars=json.loads(d.iloc[::-1].to_json(orient='records')))
