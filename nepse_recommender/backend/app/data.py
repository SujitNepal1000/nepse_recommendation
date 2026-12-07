"""Loads analysis-ready frames from the repo (adjusted prices are the analytics source of truth)."""
import pandas as pd
def load_prices(repo,since):
    a=repo.read('adjusted_daily_prices',columns='symbol,trade_date,open_price,high_price,low_price,close_price,volume,adjustment_factor',gte={'trade_date':since},order='symbol,trade_date')
    if a.empty: raise RuntimeError('adjusted_daily_prices is empty: run `python -m app.jobs backfill` first (analytics need bonus/right-adjusted prices).')
    f=pd.to_numeric(a.adjustment_factor,errors='coerce'); c=a.close_price.astype(float)
    return pd.DataFrame(dict(symbol=a.symbol,date=a.trade_date.astype(str).str[:10],open=a.open_price.astype(float),high=a.high_price.astype(float),low=a.low_price.astype(float),
        close=c,volume=a.volume.astype(float),close_raw=(c/f).where(f>0,c)))
def load_index(repo,since):
    i=repo.read('nepse_index',columns='trade_date,index_value',gte={'trade_date':since},order='trade_date')
    return pd.DataFrame(dict(date=i.trade_date.astype(str).str[:10],close=i.index_value.astype(float)))
def load_meta(repo):
    """Sector/instrument type from our nb_stock_meta (the mirror's classification); company names from your own `stocks` table when available."""
    m=repo.read('nb_stock_meta')
    if m.empty: return pd.DataFrame(columns=['symbol','name','sector','instrument_type'])
    s=repo.read('stocks',columns='symbol,company_name')
    if not s.empty: m=m.drop(columns=['name']).merge(s.rename(columns={'company_name':'name'}),on='symbol',how='left').assign(name=lambda x:x.name.fillna(x.symbol))
    return m
def load_fundamentals(repo):
    q=repo.read('quarterly_reports',columns='symbol,fiscal_year,quarter,eps,dps,net_worth,roe,roa,pe_ratio,net_profit,imported_at')
    if q.empty: return q
    return q.sort_values('imported_at').drop_duplicates(['symbol','fiscal_year','quarter'],keep='last')
