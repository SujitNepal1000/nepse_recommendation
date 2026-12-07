"""Central configuration. Secrets come ONLY from environment variables (or a local, git-ignored .env file)."""
import os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]            # backend/
def load_dotenv(path=None):
    """Tiny .env reader (no dependency). Real environment variables always win."""
    for p in ([Path(path)] if path else [ROOT.parent/'.env',ROOT/'.env']):
        if p.is_file():
            for line in p.read_text().splitlines():
                line=line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k,v=line.split('=',1); os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))
load_dotenv()
class Settings:
    supabase_url=property(lambda s:os.getenv('SUPABASE_URL','').rstrip('/'))
    service_key=property(lambda s:os.getenv('SUPABASE_SERVICE_ROLE_KEY',''))     # server-side only, never ship to a browser
    api_key=property(lambda s:os.getenv('API_KEY',''))                          # protects the backend API (client -> backend)
    frontend_origin=property(lambda s:os.getenv('FRONTEND_ORIGIN','http://localhost:8080'))
    mirror_dir=property(lambda s:os.getenv('MIRROR_DIR','mirror'))
    local_db=property(lambda s:os.getenv('LOCAL_DB','nepse_local.db'))           # SQLite fallback for tests / offline work
    history_start=property(lambda s:os.getenv('HISTORY_START','2019-01-01'))
    fix_instrument_types=property(lambda s:os.getenv('SYNC_FIX_INSTRUMENT_TYPES','false').lower()=='true')
settings=Settings()
