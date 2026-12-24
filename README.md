# Predictive BI — AI-Powered Business Intelligence & Sales Forecasting

A full-stack BCA portfolio project featuring a React + TypeScript dashboard, FastAPI REST API,
PostgreSQL-ready data layer (SQLite works out of the box), CSV/XLSX ingestion, data-quality
checks, KPI analytics, anomaly detection, forecasting, and downloadable reports.

## Architecture
- `frontend/`: React, TypeScript, Vite, Recharts
- `backend/`: FastAPI, SQLAlchemy, Pandas, NumPy, scikit-learn
- Default database: SQLite (`backend/predictive_bi.db`); set `DATABASE_URL` for PostgreSQL.
- Forecasting: compares a linear-trend model and a moving-average baseline, then selects the
  lower-MAPE model when enough historical data exists. This is a practical baseline, not a
  guarantee of future business performance.
- Anomaly detection: Isolation Forest over daily sales/revenue features when sufficient rows exist.

## Run locally

### 1. Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
API docs: http://127.0.0.1:8000/docs

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```
Open the Vite URL shown in the terminal (normally http://localhost:5173).

### Demo login
Register a new account from the UI. The API stores a salted PBKDF2 password hash and returns
a JWT. Change `SECRET_KEY` in production.

## Sample dataset
Upload `sample_data/sales_sample.csv` from the dashboard. Required columns:
- `date` (date-like)
- `sales` (numeric)
Optional columns: `orders`, `product`, `region`, `cost`.

## Main API routes
- `POST /api/auth/register`, `POST /api/auth/login`
- `POST /api/datasets/upload`
- `GET /api/datasets`
- `GET /api/analytics/overview`
- `GET /api/analytics/forecast?horizon=30`
- `GET /api/analytics/anomalies`
- `GET /api/analytics/quality`
- `GET /api/reports/summary.csv`

## Render deployment environment variables

For the backend service, set `FRONTEND_ORIGINS` to your frontend origin (for example `https://your-frontend.onrender.com`; do not add a trailing slash). Also set a long random `SECRET_KEY` and a persistent `DATABASE_URL` if you need data to survive redeploys.

For the frontend static site, set `VITE_API_URL` to the backend URL ending in `/api` (for example `https://your-backend.onrender.com/api`), then trigger a new build. The CSV export now uses the signed-in API client so the authorization header is included.

## Important production notes
This is a portfolio-ready educational application. Before public deployment, add HTTPS,
rate limiting, refresh-token rotation, email verification, stronger secrets management,
background jobs for large files, audit logging, malware scanning, and stricter upload quotas.
