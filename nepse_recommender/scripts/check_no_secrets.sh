#!/usr/bin/env bash
# Fails if a tracked file looks like it contains a real key, or if .env is tracked.
set -u
cd "$(git rev-parse --show-toplevel 2>/dev/null || dirname "$0"/..)"
bad=0
if git ls-files --error-unmatch .env >/dev/null 2>&1; then echo "ERROR: .env is tracked by git"; bad=1; fi
files=$(git ls-files 2>/dev/null || find . -type f -not -path './.git/*' -not -path '*/node_modules/*')
if echo "$files" | grep -v -e '^scripts/check_no_secrets.sh$' | xargs grep -nE 'eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.|sb_secret_[A-Za-z0-9_-]{10,}|sb_publishable_[A-Za-z0-9_-]{10,}|service_role.{0,20}[:=] *[A-Za-z0-9._-]{30,}' 2>/dev/null; then echo "ERROR: possible secret found above"; bad=1; fi
[ $bad -eq 0 ] && echo "secret check passed"; exit $bad
