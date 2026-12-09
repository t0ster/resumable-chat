#!/usr/bin/env bash
# Backend for local e2e runs (started by Playwright's webServer): reset the
# e2e database, create tables, then serve. Expects POSTGRES_DB (must
# end in _e2e), REDIS_URL and PORT from the caller.
set -e

python app/e2e_reset.py
bash scripts/prestart.sh
exec fastapi run app/main.py --port "${PORT:-8003}"
