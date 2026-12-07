#!/usr/bin/env bash
# One command to create the PRIVATE repo, push everything (never .env) and upload your secrets to GitHub Actions.
# Needs: git and the GitHub CLI (https://cli.github.com), already logged in with `gh auth login`.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="${1:-nepse_recommender}"
bash scripts/check_no_secrets.sh
[ -d .git ] || { git init -q -b main; }
git add -A
git ls-files --error-unmatch .env >/dev/null 2>&1 && { echo ".env must not be tracked"; exit 1; }
git -c user.name="${GIT_AUTHOR_NAME:-nepse-recommender}" -c user.email="${GIT_AUTHOR_EMAIL:-noreply@users.noreply.github.com}" commit -q -m "Initial commit: NEPSE recommender (backend, frontend, Supabase sync)" || true
gh repo view "$REPO" >/dev/null 2>&1 || gh repo create "$REPO" --private --source=. --remote=origin --push
git push -u origin main
if [ -f .env ]; then      # secrets go to GitHub Actions secrets (encrypted), read from your local .env; nothing is printed
  set -a; . ./.env; set +a
  [ -n "${SUPABASE_URL:-}" ] && gh secret set SUPABASE_URL --body "$SUPABASE_URL"
  if [ -n "${SUPABASE_SERVICE_ROLE_KEY:-}" ] && [ "$SUPABASE_SERVICE_ROLE_KEY" != "PASTE_YOUR_SERVICE_ROLE_KEY_HERE" ]; then gh secret set SUPABASE_SERVICE_ROLE_KEY --body "$SUPABASE_SERVICE_ROLE_KEY"; else echo "!! Put your real service-role key in .env, then run:  gh secret set SUPABASE_SERVICE_ROLE_KEY"; fi
fi
echo "Done. Next: apply supabase/migrations/0001_*.sql, then Actions -> daily-sync -> Run workflow -> backfill."
