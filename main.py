import io, json, os
from datetime import datetime
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
import pandas as pd
from .database import Base, engine, get_db
from .models import User, Dataset, SalesRecord
from .security import hash_password, verify_password, create_access_token
from .deps import current_user
from .analytics import records_frame, quality_report, forecast_series, detect_anomalies

Base.metadata.create_all(bind=engine)
app = FastAPI(title="Predictive BI API", version="1.0.0",
              description="Business intelligence, data quality and forecasting API")
# Set FRONTEND_ORIGINS to comma-separated deployed frontend origins on the host.
# Local Vite origin remains enabled for development.
frontend_origins = [origin.strip().rstrip('/') for origin in
                    os.getenv('FRONTEND_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173').split(',')
                    if origin.strip()]
app.add_middleware(CORSMiddleware, allow_origins=frontend_origins,
                   allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

@app.get("/")
def root():
    return {"name": "Predictive BI API", "docs": "/docs", "status": "running"}

@app.post("/api/auth/register")
def register(payload: dict, db: Session = Depends(get_db)):
    email, password = payload.get("email", "").strip().lower(), payload.get("password", "")
    if "@" not in email or len(password) < 8:
        raise HTTPException(400, "Enter a valid email and password with at least 8 characters")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(password))
    db.add(user); db.commit(); db.refresh(user)
    return {"access_token": create_access_token(str(user.id)), "token_type": "bearer",
            "user": {"id": user.id, "email": user.email}}

@app.post("/api/auth/login")
def login(payload: dict, db: Session = Depends(get_db)):
    email = str(payload.get('email', '')).strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.get("password", ""), user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return {"access_token": create_access_token(str(user.id)), "token_type": "bearer",
            "user": {"id": user.id, "email": user.email}}

@app.get("/api/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email}

@app.post("/api/datasets/upload")
async def upload_dataset(file: UploadFile = File(...), db: Session = Depends(get_db),
                         user: User = Depends(current_user)):
    name = file.filename.lower()
    if not (name.endswith(".csv") or name.endswith(".xlsx")):
        raise HTTPException(400, "Only CSV and XLSX files are supported")
    raw = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(raw)) if name.endswith(".csv") else pd.read_excel(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(400, f"Could not parse file: {exc}")
    df.columns = [str(c).strip().lower() for c in df.columns]
    if not {"date", "sales"}.issubset(df.columns):
        raise HTTPException(400, "Dataset must contain 'date' and 'sales' columns")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["sales"] = pd.to_numeric(df["sales"], errors="coerce")
    df = df.dropna(subset=["date", "sales"]).copy()
    if df.empty:
        raise HTTPException(400, "No valid rows found after date/sales validation")
    for col, default in [("orders", 0), ("cost", 0), ("product", "Unspecified"), ("region", "Unspecified")]:
        if col not in df: df[col] = default
    df["orders"] = pd.to_numeric(df["orders"], errors="coerce").fillna(0).astype(int)
    df["cost"] = pd.to_numeric(df["cost"], errors="coerce").fillna(0)
    dataset = Dataset(filename=file.filename, row_count=len(df), column_names=json.dumps(list(df.columns)), owner_id=user.id)
    db.add(dataset); db.flush()
    records = [SalesRecord(dataset_id=dataset.id, date=row.date.to_pydatetime(),
                           sales=float(row.sales), orders=int(row.orders), cost=float(row.cost),
                           product=str(row.product), region=str(row.region))
               for row in df.itertuples(index=False)]
    db.bulk_save_objects(records); db.commit(); db.refresh(dataset)
    return {"id": dataset.id, "filename": dataset.filename, "rows_imported": dataset.row_count,
            "columns": list(df.columns)}

def user_records(db, user):
    return db.query(SalesRecord).join(Dataset).filter(Dataset.owner_id == user.id).all()

@app.get("/api/datasets")
def datasets(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [{"id": d.id, "filename": d.filename, "row_count": d.row_count,
             "uploaded_at": d.uploaded_at.isoformat()} for d in
            db.query(Dataset).filter(Dataset.owner_id == user.id).order_by(Dataset.uploaded_at.desc()).all()]

@app.get("/api/analytics/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(current_user)):
    records = user_records(db, user)
    if not records:
        return {"revenue": 0, "orders": 0, "profit": 0, "avg_order_value": 0,
                "daily": [], "top_products": [], "regions": [], "record_count": 0}
    df = records_frame(records)
    daily = df.groupby(pd.to_datetime(df.date).dt.strftime("%Y-%m-%d")).agg(
        revenue=("sales", "sum"), orders=("orders", "sum")).reset_index()
    top = df.groupby("product").sales.sum().sort_values(ascending=False).head(5)
    regions = df.groupby("region").sales.sum().sort_values(ascending=False)
    revenue, orders, cost = float(df.sales.sum()), int(df.orders.sum()), float(df.cost.sum())
    return {"revenue": round(revenue, 2), "orders": orders, "profit": round(revenue-cost, 2),
            "avg_order_value": round(revenue/orders, 2) if orders else 0,
            "daily": [{"date": r.date, "revenue": round(r.revenue, 2), "orders": int(r.orders)} for r in daily.itertuples()],
            "top_products": [{"name": k, "revenue": round(float(v), 2)} for k,v in top.items()],
            "regions": [{"name": k, "revenue": round(float(v), 2)} for k,v in regions.items()],
            "record_count": len(records)}

@app.get("/api/analytics/quality")
def quality(db: Session = Depends(get_db), user: User = Depends(current_user)):
    records = user_records(db, user)
    df = records_frame(records)
    return quality_report(df)

@app.get("/api/analytics/forecast")
def forecast(horizon: int = Query(30, ge=7, le=90), db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    return forecast_series(records_frame(user_records(db, user)), horizon)

@app.get("/api/analytics/anomalies")
def anomalies(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return detect_anomalies(records_frame(user_records(db, user)))

@app.get("/api/reports/summary.csv")
def report(db: Session = Depends(get_db), user: User = Depends(current_user)):
    df = records_frame(user_records(db, user))
    if df.empty: df = pd.DataFrame(columns=["date","sales","orders","cost","product","region"])
    stream = io.StringIO()
    df.to_csv(stream, index=False)
    stream.seek(0)
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="predictive_bi_report.csv"'})
