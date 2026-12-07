"""Command line jobs:  python -m app.jobs {sync|backfill|daily|snapshot|retune|health}  [--mirror DIR] [--out FILE]"""
import argparse, json, sys, warnings; warnings.filterwarnings('ignore')
from .config import settings
from .db import Repo
from . import sync, snapshot
def main(argv=None):
    a=argparse.ArgumentParser(); a.add_argument('cmd',choices=['sync','backfill','daily','snapshot','retune','health']); a.add_argument('--mirror',default=settings.mirror_dir); a.add_argument('--out',default=None); a=a.parse_args(argv)
    repo=Repo(); print('database:',repo.backend)
    if a.cmd=='health':
        print('latest adjusted price date:',repo.latest('adjusted_daily_prices','trade_date')); print('latest raw price date     :',repo.latest('daily_prices','trade_date')); print('latest index date         :',repo.latest('nepse_index','trade_date')); return 0
    if a.cmd in ('sync','backfill','daily'):
        tail=14 if a.cmd=='daily' else None
        n,latest,rev=sync.run(repo,a.mirror,settings.history_start,tail_days=tail,fix_instrument_types=settings.fix_instrument_types and a.cmd=='backfill'); print('synced',n,'| local fundamentals seeded:',sync.seed_local_fundamentals(repo,a.mirror),'| newest bar',latest,'| source revision',rev[:10])
    if a.cmd in ('backfill','daily','snapshot','retune'):
        s=snapshot.build(repo,settings.history_start,force_heavy=a.cmd in ('backfill','retune'))
        if a.out: 
            import os; os.makedirs(os.path.dirname(a.out) or '.',exist_ok=True); open(a.out,'w').write(json.dumps(s,default=float,separators=(',',':')))
        print('snapshot',s['asof'],'| buys',len([1 for x in s['spec']['today']['C']]),'spec-C |',len(s['pa']['active']),'price-action setups |',len(s['longterm']),'long-term picks'); 
    return 0
if __name__=='__main__': sys.exit(main())
