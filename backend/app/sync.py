"""Daily sync: open NEPSE data repo (ShareHub Nepal candles, CSV) -> Supabase.
Writes: daily_prices (raw/unadjusted), adjusted_daily_prices (bonus/right adjusted), nepse_index, nb_stock_meta (and optionally stocks.instrument_type)."""
import json, os, subprocess, datetime as dt, pandas as pd
from .db import Repo
SOURCE='menaceXnadin/nepse-historical-market-data-csv'; NON_EQUITY={'Promoter':'promoter_share','Debenture':'debenture','Mutual Fund':'mutual_fund'}
def _csv(path,since):
    if not os.path.exists(path): return None
    d=pd.read_csv(path)
    if 'time' not in d: raise RuntimeError(f"market data file has no 'time' column: {path}")
    d['time']=pd.to_datetime(d.time,errors='coerce')
    d=d.dropna(subset=['time']).drop_duplicates('time').sort_values('time')
    return d[d.time>=pd.Timestamp(since)].set_index('time')
def revision(root):
    try: return subprocess.run(['git','-C',root,'rev-parse','HEAD'],capture_output=True,text=True,timeout=10).stdout.strip() or 'unknown'
    except Exception: return 'unknown'
def read_mirror(root,since='2019-01-01'):
    sector_file=f'{root}/data/sector.json'
    if not os.path.isfile(sector_file): raise RuntimeError(f'market data mirror is missing {sector_file}')
    with open(sector_file,encoding='utf-8') as f: sec=json.load(f)
    meta=[];adj=[];raw=[]
    for s in sec:
        eq=s['name'] not in NON_EQUITY
        for st in s['stocks']:
            sym=st['symbol']; meta.append(dict(symbol=sym,name=st.get('name',sym),sector=s['name'],instrument_type='ordinary_equity' if eq else NON_EQUITY[s['name']]))
            if not eq: continue                                  # price history is only synced for ordinary equities
            file_sym=sym.replace('/','_')
            a=_csv(f'{root}/data/stock/adjusted/{file_sym}_adjusted.csv',since)
            if a is None or a.empty: continue
            a=a[(a.high>=a[['open','close']].max(axis=1))&(a.low<=a[['open','close']].min(axis=1))&(a.high>=a.low)&(a.close>0)&(a.open>0)&(a.volume>0)].copy()
            u=_csv(f'{root}/data/stock/unadjusted/{file_sym}_unadjusted.csv',since)
            if a.empty: continue
            a['symbol']=sym; a['raw_close']=u.close.reindex(a.index) if u is not None else float('nan'); adj.append(a.reset_index())
            if u is not None and not u.empty:
                u=u[(u.high>=u.low)&(u.close>0)&(u.open>0)].copy(); u['symbol']=sym; u['prev_close']=u.close.shift(1); raw.append(u.reset_index())
    ix=_csv(f'{root}/data/index/adjusted/NEPSE_adjusted.csv',since)
    if ix is None: ix=pd.DataFrame(index=pd.DatetimeIndex([],name='time'))
    adj_df=pd.concat(adj,ignore_index=True) if adj else pd.DataFrame(columns=['time','open','high','low','close','volume','symbol','raw_close'])
    return pd.DataFrame(meta),adj_df,(pd.concat(raw,ignore_index=True) if raw else pd.DataFrame()),ix

def _validate_input(meta,adj,ix):
    """Reject incomplete source checkouts before any rows are written to the database."""
    if meta.empty: raise RuntimeError('market data mirror contains no stock metadata')
    if adj.empty: raise RuntimeError('market data mirror contains no adjusted stock prices')
    if ix.empty or 'close' not in ix: raise RuntimeError('market data mirror contains no adjusted NEPSE index prices')
    required={'symbol','time','open','high','low','close','volume'}
    missing=required-set(adj.columns)
    if missing: raise RuntimeError(f'adjusted price data is missing columns: {", ".join(sorted(missing))}')
    if adj.time.isna().any() or not adj.close.gt(0).all() or not ix.close.gt(0).all():
        raise RuntimeError('market data mirror contains invalid dates or non-positive close prices')
    if not (adj.high.ge(adj[['open','close']].max(axis=1)) & adj.low.le(adj[['open','close']].min(axis=1)) & adj.high.ge(adj.low) & adj.volume.gt(0)).all():
        raise RuntimeError('adjusted price data contains invalid OHLCV bars')
def run(repo:Repo,root,since='2019-01-01',tail_days=None,fix_instrument_types=False,write_raw=True):
    meta,adj,raw,ix=read_mirror(root,since)
    _validate_input(meta,adj,ix)
    if tail_days:
        cut=pd.Timestamp(adj.time.max())-pd.Timedelta(days=tail_days)
        adj=adj[adj.time>=cut]; raw=raw[raw.time>=cut] if len(raw) else raw; ix=ix[ix.index>=cut]
        if adj.empty or ix.empty: raise RuntimeError('market data mirror has no prices inside the requested sync window')
    rev=revision(root); now=dt.datetime.now(dt.timezone.utc).isoformat()
    A=pd.DataFrame(dict(symbol=adj.symbol.values,trade_date=adj.time.dt.strftime('%Y-%m-%d').values,open_price=adj.open.values,high_price=adj.high.values,low_price=adj.low.values,close_price=adj.close.values,
        volume=adj.volume.astype('int64').values,adjustment_factor=(adj.close/adj.raw_close).where(adj.raw_close>0).round(8).values,source_name=SOURCE,source_revision=rev,source_url=f'https://github.com/{SOURCE}',imported_at=now))
    equities=meta[meta.instrument_type=='ordinary_equity']
    existing=repo.read('stocks',columns='symbol')
    have=set(existing.symbol.astype(str)) if not existing.empty and 'symbol' in existing else set()
    new=equities[~equities.symbol.isin(have)]
    stock_rows=[dict(symbol=r.symbol,company_name=r.get('name') or r.symbol,sector=r.get('sector') or 'UNKNOWN',instrument_type=r.instrument_type) for _,r in new.iterrows()]
    n={'stocks_added':repo.insert_missing('stocks',stock_rows),
       'adjusted_daily_prices':repo.upsert('adjusted_daily_prices',A.to_dict('records'))}
    if write_raw and len(raw):
        R=pd.DataFrame(dict(symbol=raw.symbol.values,trade_date=raw.time.dt.strftime('%Y-%m-%d').values,open_price=raw.open.values,high_price=raw.high.values,low_price=raw.low.values,close_price=raw.close.values,
            prev_close=raw.prev_close.values,volume=raw.volume.astype('int64').values)); R['change_amount']=R.close_price-R.prev_close; R['change_pct']=(R.change_amount/R.prev_close*100).round(4)
        n['daily_prices']=repo.upsert('daily_prices',R.to_dict('records'))
    I=pd.DataFrame(dict(trade_date=ix.index.strftime('%Y-%m-%d'),index_value=ix.close.values)); I['change_points']=I.index_value.diff(); I['change_pct']=(I.index_value.pct_change()*100).round(4); I['is_trading_day']=True
    n['nepse_index']=repo.upsert('nepse_index',I.to_dict('records')); n['nb_stock_meta']=repo.upsert('nb_stock_meta',meta.to_dict('records'))
    if fix_instrument_types:                                     # fills the empty stocks.instrument_type column in your existing table
        for t,g in meta.groupby('instrument_type'): repo.update_in('stocks','symbol',g.symbol,{'instrument_type':t})
        n['stocks.instrument_type']=len(meta)
    return n,str(adj.time.max().date()),rev

def seed_local_fundamentals(repo,root):
    """TEST ONLY (SQLite): copy the mirror's quarterly reports into a local quarterly_reports table. In Supabase that table is yours and is never written by this project."""
    if not repo.local: return 0
    q=pd.read_csv(f'{root}/data/quarterly_reports.csv'); q['symbol']=q.symbol.str.strip(); q['imported_at']='2026-01-01'
    q=q[['symbol','fiscal_year','quarter','eps','dps','net_worth','roe','roa','pe_ratio','net_profit','imported_at']].drop_duplicates(['symbol','fiscal_year','quarter'],keep='last')
    q.to_sql('quarterly_reports',repo.db,if_exists='replace',index=False); return len(q)

