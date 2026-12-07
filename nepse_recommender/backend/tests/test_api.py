import json, importlib
from fastapi.testclient import TestClient
def _client(monkeypatch,tmp_path,key='secret-key'):
    monkeypatch.setenv('API_KEY',key); monkeypatch.setenv('SUPABASE_URL',''); monkeypatch.setenv('SUPABASE_SERVICE_ROLE_KEY',''); monkeypatch.setenv('LOCAL_DB',str(tmp_path/'api.db'))
    from app import api; importlib.reload(api); api._repo=None; return TestClient(api.app),api
def test_health_is_public_and_api_needs_key(monkeypatch,tmp_path):
    c,_=_client(monkeypatch,tmp_path); assert c.get('/health').status_code==200
    assert c.get('/api/dashboard').status_code==401 and c.get('/api/dashboard',headers={'X-API-Key':'wrong'}).status_code==401
def test_dashboard_503_until_snapshot_then_served(monkeypatch,tmp_path):
    c,api=_client(monkeypatch,tmp_path); h={'X-API-Key':'secret-key'}; assert c.get('/api/dashboard',headers=h).status_code==503
    api.repo().upsert('nb_snapshots',[dict(kind='dashboard',snapshot_date='2026-11-30',payload=json.dumps(dict(asof='2026-11-30',spec=dict(x=1))),generated_at='2026-12-01')])
    assert c.get('/api/dashboard',headers=h).json()['asof']=='2026-11-30' and c.get('/api/spec',headers=h).json()=={'x':1}
def test_prices_endpoint_and_unknown_symbol(monkeypatch,tmp_path):
    c,api=_client(monkeypatch,tmp_path); h={'X-API-Key':'secret-key'}
    api.repo().upsert('adjusted_daily_prices',[dict(symbol='AAA',trade_date=f'2026-01-0{i}',open_price=1,high_price=2,low_price=1,close_price=2,volume=5) for i in range(1,6)])
    r=c.get('/api/stocks/aaa/prices?days=3',headers=h).json(); assert [b['trade_date'] for b in r['bars']]==['2026-01-03','2026-01-04','2026-01-05'] and c.get('/api/stocks/NOPE/prices',headers=h).status_code==404
