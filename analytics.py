import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LinearRegression

def records_frame(records):
    return pd.DataFrame([{
        "date": r.date, "sales": r.sales, "orders": r.orders,
        "cost": r.cost, "product": r.product, "region": r.region
    } for r in records])

def quality_report(df: pd.DataFrame):
    if df.empty:
        return {"rows": 0, "columns": list(df.columns), "missing_cells": 0,
                "duplicate_rows": 0, "completeness_pct": 100.0, "issues": []}
    missing = int(df.isna().sum().sum())
    duplicates = int(df.duplicated().sum())
    total = int(df.shape[0] * df.shape[1])
    issues = []
    if missing: issues.append({"type": "missing_values", "count": missing, "severity": "warning"})
    if duplicates: issues.append({"type": "duplicate_rows", "count": duplicates, "severity": "warning"})
    if (pd.to_numeric(df["sales"], errors="coerce") < 0).any():
        issues.append({"type": "negative_sales", "count": int((pd.to_numeric(df["sales"], errors="coerce") < 0).sum()), "severity": "high"})
    return {"rows": int(len(df)), "columns": list(df.columns), "missing_cells": missing,
            "duplicate_rows": duplicates,
            "completeness_pct": round(100 * (1 - missing / total), 2) if total else 100.0,
            "issues": issues}

def forecast_series(df: pd.DataFrame, horizon: int = 30):
    daily = df.groupby(pd.to_datetime(df["date"]).dt.date)["sales"].sum().sort_index()
    if len(daily) == 0:
        return {"model": "not_available", "mape": None, "history": [], "forecast": []}
    values = daily.astype(float).values
    dates = pd.to_datetime(daily.index)
    history = [{"date": d.strftime("%Y-%m-%d"), "actual": round(float(v), 2)}
               for d, v in zip(dates, values)]
    if len(values) < 5:
        avg = float(np.mean(values))
        future = [avg] * horizon
        model_name, mape = "moving_average_baseline", None
    else:
        split = max(3, int(len(values) * 0.8))
        train, test = values[:split], values[split:]
        if len(test):
            x_train = np.arange(len(train)).reshape(-1, 1)
            model = LinearRegression().fit(x_train, train)
            pred = model.predict(np.arange(len(train), len(values)).reshape(-1, 1))
            denom = np.where(np.abs(test) < 1e-9, 1, np.abs(test))
            linear_mape = float(np.mean(np.abs((test - pred) / denom)) * 100)
            baseline = np.repeat(np.mean(train[-min(7, len(train)):]), len(test))
            baseline_mape = float(np.mean(np.abs((test - baseline) / denom)) * 100)
            if linear_mape <= baseline_mape:
                model_name, mape = "linear_regression", linear_mape
                final_model = LinearRegression().fit(np.arange(len(values)).reshape(-1, 1), values)
                future = final_model.predict(np.arange(len(values), len(values)+horizon).reshape(-1, 1))
            else:
                model_name, mape = "moving_average_baseline", baseline_mape
                future = [float(np.mean(values[-min(7, len(values)):]))] * horizon
        else:
            model_name, mape = "moving_average_baseline", None
            future = [float(np.mean(values[-7:]))] * horizon
    last = pd.Timestamp(dates[-1])
    forecast = [{"date": (last + pd.Timedelta(days=i+1)).strftime("%Y-%m-%d"),
                 "predicted": round(max(0.0, float(v)), 2)} for i, v in enumerate(future)]
    return {"model": model_name, "mape": round(mape, 2) if mape is not None else None,
            "history": history[-90:], "forecast": forecast}

def detect_anomalies(df: pd.DataFrame):
    daily = df.groupby(pd.to_datetime(df["date"]).dt.date)["sales"].sum().sort_index().reset_index()
    daily.columns = ["date", "sales"]
    if len(daily) < 8:
        return {"method": "isolation_forest", "anomalies": [], "message": "At least 8 daily observations are needed."}
    x = daily[["sales"]].values
    model = IsolationForest(contamination="auto", random_state=42)
    labels = model.fit_predict(x)
    scores = model.decision_function(x)
    out = []
    for (_, row), label, score in zip(daily.iterrows(), labels, scores):
        if label == -1:
            out.append({"date": str(row["date"]), "sales": round(float(row["sales"]), 2),
                        "anomaly_score": round(float(score), 4)})
    return {"method": "isolation_forest", "anomalies": out, "message": None}
