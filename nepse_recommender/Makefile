.PHONY: install test sync snapshot serve api
install: ; pip install -r backend/requirements-dev.txt
test: ; cd backend && python -m pytest -q
sync: ; cd backend && python -m app.jobs sync          # needs MIRROR_DIR (git clone --depth 1 https://github.com/menaceXnadin/nepse-historical-market-data-csv mirror)
snapshot: ; cd backend && python -m app.jobs snapshot --out ../frontend/data/dashboard.json
serve: ; cd frontend && python -m http.server 8080
api: ; cd backend && uvicorn app.api:app --reload --port 8000
