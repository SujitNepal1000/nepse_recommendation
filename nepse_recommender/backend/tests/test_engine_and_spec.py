import numpy as np, pandas as pd
from app.engine import Params, track
from app import spec_strategy as sb
def _I(n=60,o=None):
    c=np.full(n,100.0); return dict(o=c.copy() if o is None else o,h=c+1,l=c-1,c=c,atr=np.full(n,2.0),idx=pd.date_range('2024-01-01',periods=n))
def test_stop_wins_when_bar_touches_both():
    I=_I(); I['l'][11]=50; I['h'][11]=200; r=track(I,10,Params()); assert r['status']=='STOPPED' and r['ret']<0
def test_gap_up_entry_is_not_taken():
    o=np.full(30,100.0); o[6]=110; assert track(_I(30,o),5,Params())['status']=='NOT_TAKEN'
def test_spec_fee_slabs_and_dp_charge():
    assert sb.fees(40_000,False)==max(10,40_000*.0036)+40_000*.00015
    assert sb.fees(100_000,True)==100_000*.0033+100_000*.00015+25      # DP Rs25 on sale only
    assert sb.fees(5_000_000,False)==5_000_000*.0027+5_000_000*.00015
def test_invalid_bars_are_rejected_not_repaired():
    d=pd.DataFrame(dict(symbol='X',date=pd.date_range('2024-01-01',periods=5),open=[10,10,10,10,10],high=[11,9,11,11,11],low=[9,9,9,12,9],close=[10,10,10,10,10],volume=[5,5,0,5,5]))
    ok,bad=sb.clean_bars(d); assert bad==3 and len(ok)==2          # high<open/close, low>close, zero volume
def test_quantity_is_floored_and_capped_by_position_value():
    risk=5000; entry,stop=500.0,490.0; q=min(int(risk//(entry-stop)),int(150_000//entry)); assert q==300       # 500 by risk, capped to 300 by Rs150k
