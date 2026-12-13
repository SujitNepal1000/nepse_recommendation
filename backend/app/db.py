"""Database access: Supabase (PostgREST over HTTPS) in production, SQLite with the same table/column names for tests."""
import json, sqlite3, requests, numpy as np, pandas as pd
from .config import settings
# conflict targets used for upserts (they match the unique indexes in Supabase)
KEYS={'stocks':['symbol'],'daily_prices':['symbol','trade_date'],'adjusted_daily_prices':['symbol','trade_date'],'nepse_index':['trade_date'],
      'nb_stock_meta':['symbol'],'nb_recommendations':['rec_date','symbol','kind'],'nb_rec_outcomes':['rec_date','symbol','kind'],
      'nb_model_params':['id'],'nb_backtest_runs':['run_date','name'],'nb_snapshots':['kind','snapshot_date']}
def clean(rows):
    out=[]
    for r in rows:
        o={}
        for k,v in r.items():
            if isinstance(v,float) and (np.isnan(v) or np.isinf(v)): v=None
            elif hasattr(v,'isoformat'): v=v.isoformat()[:10] if not hasattr(v,'hour') or (v.hour,v.minute,v.second)==(0,0,0) else v.isoformat()
            elif hasattr(v,'item'): v=v.item()
            o[k]=v
        out.append(o)
    keys=list(dict.fromkeys(k for o in out for k in o))            # PostgREST bulk insert needs identical keys in every row
    return [{k:o.get(k) for k in keys} for o in out]
class Repo:
    def __init__(self,url=None,key=None,local_db=None):
        self.url=(url if url is not None else settings.supabase_url).rstrip('/'); self.key=key if key is not None else settings.service_key
        self.local=not(self.url and self.key)
        if self.local: self.db=sqlite3.connect(local_db or settings.local_db,check_same_thread=False)
        else: self.h={'apikey':self.key,'Authorization':f'Bearer {self.key}','Content-Type':'application/json'}
    @property
    def backend(self): return 'sqlite (local test)' if self.local else 'supabase'
    # ---- writes
    def upsert(self,table,rows,batch=1000):
        rows=clean(rows)
        if not rows: return 0
        pk=KEYS[table]
        for i in range(0,len(rows),batch):
            b=rows[i:i+batch]
            if self.local:
                cols=list(b[0]); self.db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({','.join(cols)}, PRIMARY KEY({','.join(pk)}))")
                have={r[1] for r in self.db.execute(f'PRAGMA table_info({table})')}
                for c in cols:
                    if c not in have: self.db.execute(f'ALTER TABLE {table} ADD COLUMN {c}')
                sets=','.join(f'{c}=excluded.{c}' for c in cols if c not in pk) or f'{pk[0]}={pk[0]}'
                self.db.executemany(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?'*len(cols))}) ON CONFLICT({','.join(pk)}) DO UPDATE SET {sets}",
                                    [[json.dumps(r[c]) if isinstance(r[c],(list,dict)) else r[c] for c in cols] for r in b]); self.db.commit()
            else:
                r=requests.post(f"{self.url}/rest/v1/{table}?on_conflict={','.join(pk)}",headers={**self.h,'Prefer':'resolution=merge-duplicates,return=minimal'},data=json.dumps(b),timeout=120)
                if r.status_code>=300: raise RuntimeError(f'upsert into {table} failed: HTTP {r.status_code} {r.text[:300]}')
        return len(rows)
    def insert_missing(self,table,rows,batch=1000):
        """Insert new catalog rows without changing existing rows (currently used for stocks)."""
        rows=clean(rows)
        if not rows: return 0
        pk=KEYS[table]
        for i in range(0,len(rows),batch):
            b=rows[i:i+batch]
            if self.local:
                if table=='stocks':
                    self.db.execute('CREATE TABLE IF NOT EXISTS stocks (symbol TEXT PRIMARY KEY, company_name TEXT, sector TEXT, instrument_type TEXT)')
                cols=list(b[0])
                self.db.executemany(f"INSERT OR IGNORE INTO {table} ({','.join(cols)}) VALUES ({','.join('?'*len(cols))})",
                                    [[r.get(c) for c in cols] for r in b]); self.db.commit()
            else:
                url=f"{self.url}/rest/v1/{table}?on_conflict={','.join(pk)}"
                r=requests.post(url,headers={**self.h,'Prefer':'resolution=ignore-duplicates,return=minimal'},data=json.dumps(b),timeout=120)
                if r.status_code>=300: raise RuntimeError(f'insert into {table} failed: HTTP {r.status_code} {r.text[:300]}')
        return len(rows)
    def update_in(self,table,column,values,patch):
        """UPDATE table SET patch WHERE column IN values (used to fill stocks.instrument_type)."""
        values=list(values)
        for i in range(0,len(values),100):
            chunk=values[i:i+100]
            if self.local:
                self.db.execute(f"UPDATE {table} SET {','.join(k+'=?' for k in patch)} WHERE {column} IN ({','.join('?'*len(chunk))})",[*patch.values(),*chunk]); self.db.commit()
            else:
                inlist=','.join('"%s"'%v.replace('"','') for v in chunk)
                r=requests.patch(f"{self.url}/rest/v1/{table}?{column}=in.({inlist})",headers={**self.h,'Prefer':'return=minimal'},data=json.dumps(patch),timeout=60)
                if r.status_code>=300: raise RuntimeError(f'update {table} failed: HTTP {r.status_code} {r.text[:300]}')
    # ---- reads
    def read(self,table,columns='*',gte=None,eq=None,order=None,limit=None):
        gte,eq=gte or {},eq or {}
        if self.local:
            try:
                w=' AND '.join([f'{k}>=?' for k in gte]+[f'{k}=?' for k in eq]) or '1=1'
                q=f"SELECT {columns} FROM {table} WHERE {w}"+(f" ORDER BY {order.replace('.desc',' DESC').replace('.asc',' ASC')}" if order else '')+(f" LIMIT {limit}" if limit else '')
                return pd.read_sql_query(q,self.db,params=[*gte.values(),*eq.values()])
            except Exception: return pd.DataFrame()
        out=[];n=0;page=1000
        while True:
            p={'select':columns,**{k:f'gte.{v}' for k,v in gte.items()},**{k:f'eq.{v}' for k,v in eq.items()}}
            if order: p['order']=order
            want=page if limit is None else min(page,limit-n)
            r=requests.get(f'{self.url}/rest/v1/{table}',headers={**self.h,'Range-Unit':'items','Range':f'{n}-{n+want-1}'},params=p,timeout=120)
            if r.status_code>=300: raise RuntimeError(f'read {table} failed: HTTP {r.status_code} {r.text[:300]}')
            b=r.json(); out+=b; n+=want
            if len(b)<want or (limit is not None and n>=limit): break
        return pd.DataFrame(out)
    def latest(self,table,column):
        d=self.read(table,columns=column,order=f'{column}.desc',limit=1)
        return None if d.empty else str(d.iloc[0,0])[:10]

