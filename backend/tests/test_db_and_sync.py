import json, pandas as pd, numpy as np
from app.db import Repo, clean
from app import sync
def test_clean_makes_rows_uniform_and_nan_null():
    rows=clean([dict(a=1,b=float('nan')),dict(a=2,c='x')]); assert all(set(r)=={'a','b','c'} for r in rows) and rows[0]['b'] is None and rows[1]['b'] is None
def test_upsert_is_idempotent_and_updates(tmp_path):
    r=Repo(url='',key='',local_db=str(tmp_path/'t.db')); r.upsert('nepse_index',[dict(trade_date='2026-01-01',index_value=1.0)]); r.upsert('nepse_index',[dict(trade_date='2026-01-01',index_value=2.0),dict(trade_date='2026-01-02',index_value=3.0)])
    d=r.read('nepse_index',order='trade_date'); assert list(d.index_value)==[2.0,3.0] and r.latest('nepse_index','trade_date')=='2026-01-02'
def _mirror(tmp,days=40):
    (tmp/'data/stock/adjusted').mkdir(parents=True); (tmp/'data/stock/unadjusted').mkdir(parents=True); (tmp/'data/index/adjusted').mkdir(parents=True)
    json.dump([dict(name='Banking',stocks=[dict(id=1,symbol='AAA')]),dict(name='Debenture',stocks=[dict(id=2,symbol='ZZD83')])],open(tmp/'data/sector.json','w'))
    t=pd.date_range('2026-01-01',periods=days); c=np.linspace(100,120,days)
    df=lambda m:pd.DataFrame(dict(time=t,open=c*m,high=c*m*1.02,low=c*m*.98,close=c*m,volume=1000))
    df(1).to_csv(tmp/'data/stock/unadjusted/AAA_unadjusted.csv',index=False); df(.8).to_csv(tmp/'data/stock/adjusted/AAA_adjusted.csv',index=False)     # 20% bonus adjustment
    pd.DataFrame(dict(time=t,open=c,high=c,low=c,close=c*10,volume=1)).to_csv(tmp/'data/index/adjusted/NEPSE_adjusted.csv',index=False)
def test_sync_maps_adjusted_raw_index_and_instrument_types(tmp_path):
    _mirror(tmp_path); r=Repo(url='',key='',local_db=str(tmp_path/'t.db')); n,latest,_=sync.run(r,str(tmp_path),'2026-01-01')
    assert n['adjusted_daily_prices']==40 and n['daily_prices']==40 and n['nepse_index']==40 and latest=='2026-02-09'
    a=r.read('adjusted_daily_prices',order='trade_date'); assert abs(a.adjustment_factor.iloc[-1]-0.8)<1e-6 and a.source_name.iloc[0].startswith('menaceXnadin')
    assert n['stocks_added']==1 and r.read('stocks').iloc[0].company_name=='AAA'
    m=r.read('nb_stock_meta').set_index('symbol'); assert m.loc['AAA','instrument_type']=='ordinary_equity' and m.loc['ZZD83','instrument_type']=='debenture'
    assert 'ZZD83' not in set(a.symbol)                               # debentures never enter the price tables
    sync.run(r,str(tmp_path),'2026-01-01'); assert len(r.read('adjusted_daily_prices'))==40      # re-run is idempotent
def test_daily_tail_only_writes_recent_days(tmp_path):
    _mirror(tmp_path); r=Repo(url='',key='',local_db=str(tmp_path/'t.db')); n,_,_=sync.run(r,str(tmp_path),'2026-01-01',tail_days=5); assert n['adjusted_daily_prices']<=6
def test_fix_instrument_types_updates_existing_stocks_rows(tmp_path):
    _mirror(tmp_path); r=Repo(url='',key='',local_db=str(tmp_path/'t.db')); r.db.execute('create table stocks(symbol primary key, company_name, sector, instrument_type)'); r.db.executemany('insert into stocks values(?,?,?,?)',[('AAA','A','UNKNOWN',None),('ZZD83','Z','UNKNOWN',None)]); r.db.commit()
    sync.run(r,str(tmp_path),'2026-01-01',fix_instrument_types=True); got=dict(r.db.execute('select symbol,instrument_type from stocks').fetchall()); assert got=={'AAA':'ordinary_equity','ZZD83':'debenture'}
    assert r.db.execute("select company_name from stocks where symbol='AAA'").fetchone()[0]=='A'  # existing catalog metadata is not overwritten

def test_sync_rejects_missing_index_before_writing(tmp_path):
    _mirror(tmp_path)
    (tmp_path/'data/index/adjusted/NEPSE_adjusted.csv').unlink()
    r=Repo(url='',key='',local_db=str(tmp_path/'t.db'))
    try:
        sync.run(r,str(tmp_path),'2026-01-01')
        assert False, 'sync should reject a missing index file'
    except RuntimeError as e:
        assert 'no adjusted NEPSE index prices' in str(e)
    assert r.read('adjusted_daily_prices').empty

def test_read_mirror_maps_slash_symbol_to_underscore_filename(tmp_path):
    (tmp_path/'data/stock/adjusted').mkdir(parents=True)
    (tmp_path/'data/index/adjusted').mkdir(parents=True)
    (tmp_path/'data/stock/unadjusted').mkdir(parents=True)
    json.dump([dict(name='Banking',stocks=[dict(id=1,symbol='AAA/1')])],open(tmp_path/'data/sector.json','w'))
    t=pd.date_range('2026-01-01',periods=3)
    bars=pd.DataFrame(dict(time=t,open=[10]*3,high=[11]*3,low=[9]*3,close=[10]*3,volume=[100]*3))
    bars.to_csv(tmp_path/'data/stock/adjusted/AAA_1_adjusted.csv',index=False)
    bars.to_csv(tmp_path/'data/stock/unadjusted/AAA_1_unadjusted.csv',index=False)
    bars.assign(close=100).to_csv(tmp_path/'data/index/adjusted/NEPSE_adjusted.csv',index=False)
    meta,adj,raw,ix=sync.read_mirror(str(tmp_path),'2026-01-01')
    assert list(meta.symbol)==['AAA/1'] and set(adj.symbol)=={'AAA/1'} and len(raw)==3 and len(ix)==3

