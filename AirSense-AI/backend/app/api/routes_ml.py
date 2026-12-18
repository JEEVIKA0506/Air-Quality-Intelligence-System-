from datetime import timedelta
from typing import Any, Dict, Optional
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import runtime
from app.database.connection import get_db
from app.ml.forecaster import HORIZONS
from app.preprocessing.pipeline import POLLUTANTS
from app.services.aqi_engine import calculate_future_cpcb_aqi
from app.simulation.data_provider import SyntheticDataProvider
from app.simulation.station_catalog import STATION_MAP

router = APIRouter(prefix="/api", tags=["ML Forecasting, Performance & Explainability"])


@router.get("/forecast")
def get_aqi_forecast(
    station_id: str = Query(default="DEL-01"),
    model: str = Query(default="xgboost"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if station_id not in STATION_MAP:
        raise HTTPException(status_code=404, detail=f"Unknown station_id '{station_id}'")
    if runtime.forecast_engine is None:
        raise HTTPException(status_code=503, detail="Forecast engine not initialized.")
    if model not in ("xgboost", "lightgbm"):
        raise HTTPException(status_code=400, detail="model must be 'xgboost' or 'lightgbm'")

    provider = SyntheticDataProvider(db)
    hist_df = provider.get_historical_observations(station_id=station_id, limit=48)
    if hist_df.empty:
        raise HTTPException(status_code=404, detail="No station history found.")

    fc_selected = runtime.forecast_engine.predict_station(hist_df, model_name=model)
    other_model = "lightgbm" if model == "xgboost" else "xgboost"
    fc_compare = runtime.forecast_engine.predict_station(hist_df, model_name=other_model)

    base_ts = fc_selected["base_timestamp"]
    horizon_cards = []
    for h in HORIZONS:
        aqi_sel = calculate_future_cpcb_aqi(hist_df, fc_selected["flat_for_aqi"], h)
        aqi_cmp = calculate_future_cpcb_aqi(hist_df, fc_compare["flat_for_aqi"], h)
        horizon_cards.append(
            {
                "horizon_hours": h,
                "target_timestamp": (base_ts + timedelta(hours=h)).isoformat(),
                "aqi_value": aqi_sel.aqi_value,
                "aqi_category": aqi_sel.aqi_category,
                "is_valid": aqi_sel.is_valid,
                "prominent_pollutant": aqi_sel.prominent_pollutant,
                "sufficiency_reason": aqi_sel.sufficiency_reason,
                "comparison_model": other_model,
                "comparison_aqi": aqi_cmp.aqi_value,
                "pollutants": fc_selected["horizons"][h],
            }
        )

    observed_tail = [
        {
            "timestamp": pd.Timestamp(r["timestamp"]).isoformat(),
            "pm25": None if pd.isna(r["pm25"]) else round(float(r["pm25"]), 2),
            "pm10": None if pd.isna(r["pm10"]) else round(float(r["pm10"]), 2),
            "no2": None if pd.isna(r["no2"]) else round(float(r["no2"]), 2),
            "aqi": None if pd.isna(r.get("aqi_value")) else round(float(r["aqi_value"]), 1),
        }
        for _, r in hist_df.tail(24).iterrows()
    ]

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "station_id": station_id,
        "station_name": STATION_MAP[station_id].station_name,
        "city": STATION_MAP[station_id].city,
        "model": model,
        "base_timestamp": base_ts.isoformat(),
        "horizons": horizon_cards,
        "observed_recent": observed_tail,
    }


@router.get("/forecast/pollutants")
def get_pollutant_forecasts(
    station_id: str = Query(default="DEL-01"),
    pollutant: str = Query(default="pm25"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if station_id not in STATION_MAP:
        raise HTTPException(status_code=404, detail=f"Unknown station_id '{station_id}'")
    p = pollutant.lower()
    if p not in POLLUTANTS:
        raise HTTPException(status_code=400, detail=f"Unsupported pollutant '{pollutant}'. Valid: {POLLUTANTS}")
    if runtime.forecast_engine is None:
        raise HTTPException(status_code=503, detail="Forecast engine not initialized.")

    provider = SyntheticDataProvider(db)
    hist_df = provider.get_historical_observations(station_id=station_id, limit=48)
    fc_xgb = runtime.forecast_engine.predict_station(hist_df, model_name="xgboost")
    fc_lgb = runtime.forecast_engine.predict_station(hist_df, model_name="lightgbm")
    base_ts = fc_xgb["base_timestamp"]

    current_val = float(hist_df[p].dropna().iloc[-1]) if hist_df[p].dropna().any() else 0.0

    comparison_series = []
    for h in HORIZONS:
        xgb_h = fc_xgb["horizons"][h][p]
        lgb_h = fc_lgb["horizons"][h][p]
        comparison_series.append(
            {
                "horizon": f"+{h}h",
                "horizon_hours": h,
                "target_timestamp": (base_ts + timedelta(hours=h)).isoformat(),
                "xgboost": xgb_h["predicted"],
                "xgboost_lower_90": xgb_h["lower_90"],
                "xgboost_upper_90": xgb_h["upper_90"],
                "lightgbm": lgb_h["predicted"],
                "lightgbm_lower_90": lgb_h["lower_90"],
                "lightgbm_upper_90": lgb_h["upper_90"],
                "persistence": round(current_val, 3 if p == "co" else 2),
            }
        )

    observed_series = [
        {
            "timestamp": pd.Timestamp(r["timestamp"]).isoformat(),
            "observed": None if pd.isna(r[p]) else round(float(r[p]), 3 if p == "co" else 2),
        }
        for _, r in hist_df.tail(24).iterrows()
    ]

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "station_id": station_id,
        "pollutant": p,
        "unit": "mg/m³" if p == "co" else "µg/m³",
        "observed_series": observed_series,
        "forecast_comparison": comparison_series,
    }


@router.get("/model/performance")
def get_model_performance(
    pollutant: Optional[str] = Query(default=None),
    horizon: Optional[int] = Query(default=None),
) -> Dict[str, Any]:
    eval_data = runtime.eval_metrics
    if not eval_data:
        raise HTTPException(status_code=503, detail="Evaluation metrics not loaded.")

    metrics = eval_data.get("metrics", [])
    if pollutant:
        metrics = [m for m in metrics if m["pollutant"] == pollutant.lower()]
    if horizon:
        metrics = [m for m in metrics if m["horizon"] == horizon]

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "split_protocol": "Chronological (70% train / 15% validation / 15% held-out test)",
        "train_cutoff": eval_data.get("train_cutoff"),
        "val_cutoff": eval_data.get("val_cutoff"),
        "feature_count": eval_data.get("feature_count"),
        "preprocessing_stats": eval_data.get("preprocessing_stats"),
        "metrics": metrics,
        "sample_test_series": eval_data.get("sample_test_series", {}),
        "anomaly_evaluation": runtime.anomaly_eval,
        "disclaimer": eval_data.get("disclaimer"),
    }


@router.get("/model/explainability")
def get_model_explainability(
    station_id: str = Query(default="DEL-01"),
    pollutant: str = Query(default="pm25"),
    horizon: int = Query(default=6),
    model: str = Query(default="xgboost"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if station_id not in STATION_MAP:
        raise HTTPException(status_code=404, detail=f"Unknown station_id '{station_id}'")
    p = pollutant.lower()
    if p not in POLLUTANTS:
        raise HTTPException(status_code=400, detail=f"Unsupported pollutant '{pollutant}'")
    if horizon not in HORIZONS:
        raise HTTPException(status_code=400, detail=f"Horizon must be one of {HORIZONS}")
    if model not in ("xgboost", "lightgbm"):
        model = "xgboost"
    if runtime.forecast_engine is None or runtime.shap_service is None:
        raise HTTPException(status_code=503, detail="SHAP service not initialized.")

    provider = SyntheticDataProvider(db)
    hist_df = provider.get_historical_observations(station_id=station_id, limit=48)
    if hist_df.empty:
        raise HTTPException(status_code=404, detail="No observations available.")

    latest_row, feature_df = runtime.forecast_engine.build_latest_feature_row(hist_df)
    target_model = runtime.forecast_engine.models.get((model, p, horizon))
    if target_model is None:
        raise HTTPException(status_code=404, detail="Requested model artifact not found.")

    local_exp = runtime.shap_service.explain_instance(
        model=target_model,
        model_key=f"{model}_{p}_{horizon}h",
        feature_df=feature_df,
        top_k=12,
    )
    global_imp = runtime.shap_service.get_global_importance(model_name=model, pollutant=p, horizon=horizon)

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "station_id": station_id,
        "station_name": STATION_MAP[station_id].station_name,
        "city": STATION_MAP[station_id].city,
        "pollutant": p,
        "horizon_hours": horizon,
        "model": model,
        "timestamp": pd.Timestamp(latest_row["timestamp"].iloc[0]).isoformat(),
        "global_importance": global_imp,
        "local_explanation": local_exp,
    }
