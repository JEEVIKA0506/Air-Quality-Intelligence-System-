from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.api.dependencies import runtime
from app.database.connection import get_db
from app.database.models import (
    AlertRecord,
    AnomalyRecord,
    Observation,
    SimulationState,
    Station,
    SyntheticEventLabel,
)
from app.services.aqi_engine import calculate_cpcb_aqi_from_window, calculate_future_cpcb_aqi
from app.simulation.data_provider import SyntheticDataProvider
from app.simulation.station_catalog import CITY_PROFILES, STATION_MAP

router = APIRouter(prefix="/api", tags=["Core Monitoring & AQI"])


def _get_station_history_df(db: Session, station_id: str, limit: int = 48) -> pd.DataFrame:
    provider = SyntheticDataProvider(db)
    return provider.get_historical_observations(station_id=station_id, limit=limit)


@router.get("/locations")
def get_locations(
    city: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    provider = SyntheticDataProvider(db)
    locs = provider.get_locations()
    if city:
        locs = [l for l in locs if l["city"].lower() == city.lower()]
    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "cities": sorted(CITY_PROFILES.keys()),
        "locations": locs,
    }


@router.get("/monitoring/current")
def get_current_monitoring(
    city: Optional[str] = Query(default=None),
    station_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    provider = SyntheticDataProvider(db)
    current = provider.get_current_observations(city=city, station_id=station_id)
    if not current:
        raise HTTPException(status_code=404, detail="No observations found for requested filter.")

    # Attach short-term prediction status for map & live monitoring
    enriched = []
    for item in current:
        st_id = item["station_id"]
        hist_df = _get_station_history_df(db, st_id, limit=36)
        pred_aqi_6h = None
        pred_cat_6h = "Unavailable"
        if runtime.forecast_engine is not None and not hist_df.empty:
            fc = runtime.forecast_engine.predict_station(hist_df, model_name="xgboost", horizons=[1, 6])
            res_6h = calculate_future_cpcb_aqi(hist_df, fc["flat_for_aqi"], 6)
            pred_aqi_6h = res_6h.aqi_value
            pred_cat_6h = res_6h.aqi_category

        enriched.append(
            {
                **item,
                "timestamp": item["timestamp"].isoformat() if isinstance(item["timestamp"], datetime) else str(item["timestamp"]),
                "predicted_aqi_6h": pred_aqi_6h,
                "predicted_aqi_6h_category": pred_cat_6h,
            }
        )

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "count": len(enriched),
        "observations": enriched,
    }


@router.get("/monitoring/history")
def get_monitoring_history(
    station_id: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    hours: int = Query(default=72, ge=6, le=2160),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    target_station = station_id
    if not target_station and not city:
        target_station = "DEL-01"

    provider = SyntheticDataProvider(db)
    if target_station:
        df = provider.get_historical_observations(station_id=target_station, limit=hours)
    else:
        # City-level average across stations
        df = provider.get_historical_observations(city=city, limit=hours * 3)
        if not df.empty:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            df = (
                df.groupby("timestamp", as_index=False)
                .agg(
                    {
                        "pm25": "mean",
                        "pm10": "mean",
                        "no2": "mean",
                        "so2": "mean",
                        "co": "mean",
                        "o3": "mean",
                        "temperature": "mean",
                        "humidity": "mean",
                        "pressure": "mean",
                        "wind_speed": "mean",
                        "rainfall": "mean",
                        "aqi_value": "mean",
                    }
                )
                .tail(hours)
            )
            df["station_id"] = f"{city}-AVG"
            df["city"] = city
            df["data_quality_flag"] = "VALID"
            df["aqi_category"] = df["aqi_value"].apply(
                lambda v: "Good" if pd.notna(v) and v <= 50 else ("Satisfactory" if pd.notna(v) and v <= 100 else ("Moderate" if pd.notna(v) and v <= 200 else ("Poor" if pd.notna(v) and v <= 300 else ("Very Poor" if pd.notna(v) and v <= 400 else ("Severe" if pd.notna(v) else "Insufficient Data")))))
            )
            df["aqi_valid"] = df["aqi_value"].notna()

    if df.empty:
        return {
            "simulation_mode": True,
            "data_source": "SYNTHETIC",
            "station_id": target_station,
            "city": city,
            "records": [],
        }

    records = []
    for _, r in df.iterrows():
        records.append(
            {
                "station_id": r["station_id"],
                "city": r["city"],
                "timestamp": pd.Timestamp(r["timestamp"]).isoformat(),
                "pm25": None if pd.isna(r["pm25"]) else round(float(r["pm25"]), 2),
                "pm10": None if pd.isna(r["pm10"]) else round(float(r["pm10"]), 2),
                "no2": None if pd.isna(r["no2"]) else round(float(r["no2"]), 2),
                "so2": None if pd.isna(r["so2"]) else round(float(r["so2"]), 2),
                "co": None if pd.isna(r["co"]) else round(float(r["co"]), 3),
                "o3": None if pd.isna(r["o3"]) else round(float(r["o3"]), 2),
                "temperature": None if pd.isna(r["temperature"]) else round(float(r["temperature"]), 2),
                "humidity": None if pd.isna(r["humidity"]) else round(float(r["humidity"]), 1),
                "pressure": None if pd.isna(r["pressure"]) else round(float(r["pressure"]), 1),
                "wind_speed": None if pd.isna(r["wind_speed"]) else round(float(r["wind_speed"]), 2),
                "wind_direction": None if "wind_direction" not in r or pd.isna(r["wind_direction"]) else round(float(r["wind_direction"]), 1),
                "rainfall": None if pd.isna(r["rainfall"]) else round(float(r["rainfall"]), 2),
                "data_quality_flag": r.get("data_quality_flag", "VALID"),
                "aqi_value": None if pd.isna(r.get("aqi_value")) else round(float(r["aqi_value"]), 1),
                "aqi_category": r.get("aqi_category", "Insufficient Data"),
                "aqi_valid": bool(r.get("aqi_valid", False)),
            }
        )

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "station_id": target_station,
        "city": city,
        "count": len(records),
        "records": records,
    }


@router.get("/aqi")
def get_aqi_breakdown(
    station_id: str = Query(default="DEL-01"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if station_id not in STATION_MAP:
        raise HTTPException(status_code=404, detail=f"Unknown station_id '{station_id}'")

    hist_df = _get_station_history_df(db, station_id, limit=48)
    if hist_df.empty:
        raise HTTPException(status_code=404, detail="No observations available for station.")

    current_res = calculate_cpcb_aqi_from_window(hist_df.tail(24), exclude_faulty=True)

    future_aqi = {}
    if runtime.forecast_engine is not None:
        fc = runtime.forecast_engine.predict_station(hist_df, model_name="xgboost")
        for h in [1, 6, 12, 24]:
            f_res = calculate_future_cpcb_aqi(hist_df, fc["flat_for_aqi"], h)
            future_aqi[f"{h}h"] = {
                "horizon_hours": h,
                "aqi_value": f_res.aqi_value,
                "aqi_category": f_res.aqi_category,
                "is_valid": f_res.is_valid,
                "prominent_pollutant": f_res.prominent_pollutant,
                "sub_indices": f_res.sub_indices,
                "sufficiency_reason": f_res.sufficiency_reason,
                "methodology": f_res.methodology,
            }

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "station_id": station_id,
        "station_name": STATION_MAP[station_id].station_name,
        "city": STATION_MAP[station_id].city,
        "timestamp": pd.Timestamp(hist_df["timestamp"].iloc[-1]).isoformat(),
        "current_aqi": {
            "aqi_value": current_res.aqi_value,
            "aqi_category": current_res.aqi_category,
            "is_valid": current_res.is_valid,
            "prominent_pollutant": current_res.prominent_pollutant,
            "sub_indices": current_res.sub_indices,
            "rolling_concentrations": current_res.rolling_concentrations,
            "valid_hour_counts": current_res.valid_hour_counts,
            "sufficiency_reason": current_res.sufficiency_reason,
            "methodology": current_res.methodology,
        },
        "predicted_aqi": future_aqi,
        "disclaimer": "Simulated CPCB AQI calculated independently from rolling synthetic observations and forecasted windows, distinct from official CPCB station measurements.",
    }


@router.get("/overview")
def get_overview(
    city: Optional[str] = Query(default=None),
    station_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    sim_state = db.query(SimulationState).filter(SimulationState.id == 1).first()
    target_station = station_id or (sim_state.selected_station if sim_state else "DEL-01") or "DEL-01"
    if city and not station_id:
        matches = [s for s in STATION_MAP.values() if s.city.lower() == city.lower()]
        if matches:
            target_station = matches[0].station_id

    if target_station not in STATION_MAP:
        target_station = "DEL-01"

    provider = SyntheticDataProvider(db)
    all_current = provider.get_current_observations()
    target_current = next((c for c in all_current if c["station_id"] == target_station), all_current[0] if all_current else None)

    hist_df = _get_station_history_df(db, target_station, limit=72)
    predicted_aqi_6h = None
    predicted_aqi_24h = None
    forecast_series = []
    if runtime.forecast_engine is not None and not hist_df.empty:
        fc = runtime.forecast_engine.predict_station(hist_df, model_name="xgboost")
        base_ts = fc["base_timestamp"]
        for h in [1, 6, 12, 24]:
            f_res = calculate_future_cpcb_aqi(hist_df, fc["flat_for_aqi"], h)
            if h == 6:
                predicted_aqi_6h = f_res.aqi_value
            if h == 24:
                predicted_aqi_24h = f_res.aqi_value
            forecast_series.append(
                {
                    "horizon": f"+{h}h",
                    "horizon_hours": h,
                    "timestamp": (base_ts + timedelta(hours=h)).isoformat(),
                    "predicted_aqi": f_res.aqi_value,
                    "aqi_category": f_res.aqi_category,
                    "is_valid": f_res.is_valid,
                    "pm25": fc["horizons"][h]["pm25"]["predicted"],
                    "pm10": fc["horizons"][h]["pm10"]["predicted"],
                    "no2": fc["horizons"][h]["no2"]["predicted"],
                }
            )

    # Historical AQI chart (last 48h for target station)
    hist_chart = []
    if not hist_df.empty:
        for _, r in hist_df.tail(48).iterrows():
            hist_chart.append(
                {
                    "timestamp": pd.Timestamp(r["timestamp"]).isoformat(),
                    "aqi": None if pd.isna(r.get("aqi_value")) else round(float(r["aqi_value"]), 1),
                    "pm25": None if pd.isna(r.get("pm25")) else round(float(r["pm25"]), 2),
                    "pm10": None if pd.isna(r.get("pm10")) else round(float(r["pm10"]), 2),
                }
            )

    # City comparison (mean current AQI, PM2.5, PM10 per city across its stations)
    city_map: Dict[str, List[Dict[str, Any]]] = {}
    for row in all_current:
        city_map.setdefault(row["city"], []).append(row)

    city_comparison = []
    for c_name in sorted(city_map.keys()):
        rows = city_map[c_name]
        aqis = [r["aqi_value"] for r in rows if r["aqi_value"] is not None]
        pm25s = [r["pm25"] for r in rows if r["pm25"] is not None and r["pm25"] >= 0]
        pm10s = [r["pm10"] for r in rows if r["pm10"] is not None and r["pm10"] >= 0]
        no2s = [r["no2"] for r in rows if r["no2"] is not None and r["no2"] >= 0]
        avg_aqi = round(sum(aqis) / len(aqis), 1) if aqis else None
        city_comparison.append(
            {
                "city": c_name,
                "avg_aqi": avg_aqi,
                "avg_pm25": round(sum(pm25s) / len(pm25s), 1) if pm25s else None,
                "avg_pm10": round(sum(pm10s) / len(pm10s), 1) if pm10s else None,
                "avg_no2": round(sum(no2s) / len(no2s), 1) if no2s else None,
                "station_count": len(rows),
            }
        )

    # Active anomalies (latest 72h simulated window) & active alerts
    latest_ts = sim_state.current_sim_time if sim_state else datetime(2026, 12, 10, 8, 0, 0)
    anom_cutoff = latest_ts - timedelta(hours=72)
    active_anomalies_count = (
        db.query(func.count(AnomalyRecord.id))
        .filter(AnomalyRecord.timestamp >= anom_cutoff)
        .scalar()
        or 0
    )
    active_alerts_count = (
        db.query(func.count(AlertRecord.id))
        .filter(AlertRecord.status == "active")
        .scalar()
        or 0
    )

    latest_events_rows = (
        db.query(AnomalyRecord)
        .order_by(desc(AnomalyRecord.timestamp))
        .limit(8)
        .all()
    )
    latest_events = [
        {
            "id": a.id,
            "station_id": a.station_id,
            "city": a.city,
            "timestamp": a.timestamp.isoformat(),
            "category": a.anomaly_category,
            "pollutant": a.pollutant_involved,
            "severity": a.severity,
            "score": a.anomaly_score,
            "is_sensor_fault": a.is_sensor_fault,
            "explanation": a.explanation,
        }
        for a in latest_events_rows
    ]

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "selected_station": target_station,
        "selected_city": STATION_MAP[target_station].city,
        "station_name": STATION_MAP[target_station].station_name,
        "current_sim_time": latest_ts.isoformat(),
        "kpis": {
            "current_aqi": target_current["aqi_value"] if target_current else None,
            "current_aqi_category": target_current["aqi_category"] if target_current else "Insufficient Data",
            "aqi_valid": target_current["aqi_valid"] if target_current else False,
            "predicted_aqi_6h": predicted_aqi_6h,
            "predicted_aqi_24h": predicted_aqi_24h,
            "pm25": target_current["pm25"] if target_current else None,
            "pm10": target_current["pm10"] if target_current else None,
            "temperature": target_current["temperature"] if target_current else None,
            "humidity": target_current["humidity"] if target_current else None,
            "active_anomalies": int(active_anomalies_count),
            "active_alerts": int(active_alerts_count),
            "data_quality_flag": target_current["data_quality_flag"] if target_current else "UNKNOWN",
        },
        "historical_aqi": hist_chart,
        "forecast_chart": forecast_series,
        "city_comparison": city_comparison,
        "latest_events": latest_events,
        "system_status": {
            "api_status": "healthy",
            "models_loaded": runtime.forecast_engine is not None,
            "anomaly_detector_loaded": runtime.anomaly_engine is not None,
            "shap_explainer_ready": runtime.shap_service is not None,
            "total_stations": len(all_current),
            "simulation_running": sim_state.is_running if sim_state else True,
            "simulation_paused": sim_state.is_paused if sim_state else False,
        },
    }
