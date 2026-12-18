import csv
import io
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.api.dependencies import runtime
from app.database.connection import get_db
from app.database.models import (
    AlertRecord,
    AnomalyRecord,
    Observation,
    SimulationState,
    SyntheticEventLabel,
)
from app.schemas.api_schemas import SimulationConfigRequest, SimulationScenarioRequest
from app.services.bootstrap import seed_database_from_synthetic_files

router = APIRouter(prefix="/api", tags=["Anomalies, Alerts, Analytics & Simulation"])


@router.get("/anomalies")
def get_anomalies(
    city: Optional[str] = Query(default=None),
    station_id: Optional[str] = Query(default=None),
    pollutant: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    only_faults: Optional[bool] = Query(default=None),
    limit: int = Query(default=150, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    q = db.query(AnomalyRecord)
    if city:
        q = q.filter(AnomalyRecord.city == city)
    if station_id:
        q = q.filter(AnomalyRecord.station_id == station_id)
    if pollutant:
        q = q.filter(AnomalyRecord.pollutant_involved.ilike(f"%{pollutant}%"))
    if event_type:
        q = q.filter(AnomalyRecord.anomaly_category == event_type)
    if only_faults is not None:
        q = q.filter(AnomalyRecord.is_sensor_fault == only_faults)

    rows = q.order_by(desc(AnomalyRecord.timestamp)).limit(limit).all()

    total_obs_recent = db.query(func.count(Observation.id)).scalar() or 0
    total_anomalies = db.query(func.count(AnomalyRecord.id)).scalar() or 0
    sensor_faults_count = (
        db.query(func.count(AnomalyRecord.id))
        .filter(AnomalyRecord.is_sensor_fault == True)  # noqa: E712
        .scalar()
        or 0
    )
    env_spikes_count = total_anomalies - sensor_faults_count

    items = [
        {
            "id": r.id,
            "station_id": r.station_id,
            "city": r.city,
            "timestamp": r.timestamp.isoformat(),
            "anomaly_score": r.anomaly_score,
            "pollutant_involved": r.pollutant_involved,
            "anomaly_category": r.anomaly_category,
            "severity": r.severity,
            "detection_method": r.detection_method,
            "explanation": r.explanation,
            "is_sensor_fault": r.is_sensor_fault,
            "ground_truth_label": r.ground_truth_label,
        }
        for r in rows
    ]

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "summary": {
            "total_observations_stored": int(total_obs_recent),
            "total_detected_anomalies": int(total_anomalies),
            "normal_observations": int(max(0, total_obs_recent - total_anomalies)),
            "potential_sensor_faults": int(sensor_faults_count),
            "environmental_pollution_events": int(env_spikes_count),
            "ground_truth_evaluation": runtime.anomaly_eval,
        },
        "anomalies": items,
    }


@router.get("/alerts")
def get_alerts(
    status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    q = db.query(AlertRecord)
    if status:
        q = q.filter(AlertRecord.status == status)
    if severity:
        q = q.filter(AlertRecord.severity == severity)
    if city:
        q = q.filter(AlertRecord.city == city)

    rows = q.order_by(desc(AlertRecord.timestamp), desc(AlertRecord.id)).limit(limit).all()

    counts = {
        "active": db.query(func.count(AlertRecord.id)).filter(AlertRecord.status == "active").scalar() or 0,
        "acknowledged": db.query(func.count(AlertRecord.id)).filter(AlertRecord.status == "acknowledged").scalar() or 0,
        "resolved": db.query(func.count(AlertRecord.id)).filter(AlertRecord.status == "resolved").scalar() or 0,
    }

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "counts": counts,
        "alerts": [
            {
                "id": a.id,
                "station_id": a.station_id,
                "city": a.city,
                "timestamp": a.timestamp.isoformat(),
                "alert_type": a.alert_type,
                "severity": a.severity,
                "title": a.title,
                "message": a.message,
                "pollutant": a.pollutant,
                "metric_value": a.metric_value,
                "status": a.status,
                "acknowledged_at": a.acknowledged_at.isoformat() if a.acknowledged_at else None,
                "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            }
            for a in rows
        ],
    }


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.status = "acknowledged"
    alert.acknowledged_at = datetime.utcnow()
    db.commit()
    return {"id": alert.id, "status": alert.status, "acknowledged_at": alert.acknowledged_at.isoformat()}


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.status = "resolved"
    alert.resolved_at = datetime.utcnow()
    if not alert.acknowledged_at:
        alert.acknowledged_at = alert.resolved_at
    db.commit()
    return {"id": alert.id, "status": alert.status, "resolved_at": alert.resolved_at.isoformat()}


@router.get("/analytics/trends")
def get_analytics_trends(
    city: Optional[str] = Query(default=None),
    days: int = Query(default=30, ge=7, le=375),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    sim_state = db.query(SimulationState).filter(SimulationState.id == 1).first()
    end_ts = sim_state.current_sim_time if sim_state else datetime(2026, 12, 10, 8, 0, 0)
    start_ts = end_ts - timedelta(days=days)

    q = db.query(Observation).filter(Observation.timestamp >= start_ts, Observation.timestamp <= end_ts)
    if city:
        q = q.filter(Observation.city == city)

    rows = q.all()
    if not rows:
        return {"simulation_mode": True, "data_source": "SYNTHETIC", "daily_trends": [], "weekly_trends": [], "city_comparisons": [], "correlations": [], "hourly_heatmap": [], "anomaly_history": []}

    df = pd.DataFrame(
        [
            {
                "city": r.city,
                "station_id": r.station_id,
                "timestamp": r.timestamp,
                "pm25": r.pm25,
                "pm10": r.pm10,
                "no2": r.no2,
                "so2": r.so2,
                "co": r.co,
                "o3": r.o3,
                "temperature": r.temperature,
                "humidity": r.humidity,
                "wind_speed": r.wind_speed,
                "aqi_value": r.aqi_value,
            }
            for r in rows
        ]
    )
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["date"] = df["timestamp"].dt.strftime("%Y-%m-%d")
    df["week"] = df["timestamp"].dt.strftime("%Y-W%W")
    df["hour"] = df["timestamp"].dt.hour
    df["dow"] = df["timestamp"].dt.day_name().str[:3]

    # Daily trends
    daily = (
        df.groupby("date", as_index=False)[["pm25", "pm10", "no2", "aqi_value"]]
        .mean()
        .sort_values("date")
    )
    daily_trends = [
        {
            "date": r["date"],
            "pm25": None if pd.isna(r["pm25"]) else round(float(r["pm25"]), 2),
            "pm10": None if pd.isna(r["pm10"]) else round(float(r["pm10"]), 2),
            "no2": None if pd.isna(r["no2"]) else round(float(r["no2"]), 2),
            "aqi": None if pd.isna(r["aqi_value"]) else round(float(r["aqi_value"]), 1),
        }
        for _, r in daily.iterrows()
    ]

    # Weekly trends
    weekly = (
        df.groupby("week", as_index=False)[["pm25", "pm10", "no2", "aqi_value"]]
        .mean()
        .sort_values("week")
    )
    weekly_trends = [
        {
            "week": r["week"],
            "pm25": None if pd.isna(r["pm25"]) else round(float(r["pm25"]), 2),
            "pm10": None if pd.isna(r["pm10"]) else round(float(r["pm10"]), 2),
            "no2": None if pd.isna(r["no2"]) else round(float(r["no2"]), 2),
            "aqi": None if pd.isna(r["aqi_value"]) else round(float(r["aqi_value"]), 1),
        }
        for _, r in weekly.iterrows()
    ]

    # City comparisons across all cities over requested window
    all_city_q = db.query(Observation).filter(Observation.timestamp >= start_ts, Observation.timestamp <= end_ts).all()
    all_df = pd.DataFrame(
        [
            {"city": r.city, "pm25": r.pm25, "pm10": r.pm10, "no2": r.no2, "so2": r.so2, "aqi_value": r.aqi_value}
            for r in all_city_q
        ]
    )
    city_comp = (
        all_df.groupby("city", as_index=False)[["pm25", "pm10", "no2", "so2", "aqi_value"]].mean().sort_values("aqi_value", ascending=False)
    )
    city_comparisons = [
        {
            "city": r["city"],
            "pm25": round(float(r["pm25"]), 2),
            "pm10": round(float(r["pm10"]), 2),
            "no2": round(float(r["no2"]), 2),
            "so2": round(float(r["so2"]), 2),
            "aqi": round(float(r["aqi_value"]), 1),
        }
        for _, r in city_comp.iterrows()
    ]

    # Pollutant & weather correlation matrix
    corr_cols = ["pm25", "pm10", "no2", "so2", "co", "o3", "wind_speed", "humidity", "temperature"]
    corr_mat = df[corr_cols].corr().round(3)
    correlations = []
    for c1 in corr_cols:
        correlations.append(
            {
                "variable": c1.upper(),
                "values": {c2.upper(): (0.0 if pd.isna(corr_mat.loc[c1, c2]) else float(corr_mat.loc[c1, c2])) for c2 in corr_cols},
            }
        )

    # Pollution heatmap: day-of-week x hour-of-day mean PM2.5
    dow_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    hm = df.groupby(["dow", "hour"], as_index=False)["pm25"].mean()
    hourly_heatmap = [
        {"dow": r["dow"], "hour": int(r["hour"]), "pm25": round(float(r["pm25"]), 1)}
        for _, r in hm.iterrows()
        if r["dow"] in dow_order and pd.notna(r["pm25"])
    ]

    # Anomaly history (ground-truth + detected counts by day)
    anom_q = db.query(AnomalyRecord).filter(AnomalyRecord.timestamp >= start_ts)
    if city:
        anom_q = anom_q.filter(AnomalyRecord.city == city)
    anom_rows = anom_q.all()
    anom_by_day: Dict[str, Dict[str, int]] = {}
    for a in anom_rows:
        d = a.timestamp.strftime("%Y-%m-%d")
        bucket = anom_by_day.setdefault(d, {"date": d, "environmental": 0, "sensor_fault": 0})
        if a.is_sensor_fault:
            bucket["sensor_fault"] += 1
        else:
            bucket["environmental"] += 1
    anomaly_history = sorted(anom_by_day.values(), key=lambda x: x["date"])

    # Ground-truth events summary
    gt_q = db.query(SyntheticEventLabel).filter(SyntheticEventLabel.start_timestamp >= start_ts)
    if city:
        gt_q = gt_q.filter(SyntheticEventLabel.city == city)
    gt_events = [
        {
            "event_id": e.event_id,
            "station_id": e.station_id,
            "city": e.city,
            "event_type": e.event_type,
            "event_group": e.event_group,
            "start_timestamp": e.start_timestamp.isoformat(),
            "severity": e.severity,
            "description": e.description,
        }
        for e in gt_q.order_by(desc(SyntheticEventLabel.start_timestamp)).limit(40).all()
    ]

    return {
        "simulation_mode": True,
        "data_source": "SYNTHETIC",
        "city_filter": city or "ALL",
        "days": days,
        "daily_trends": daily_trends,
        "weekly_trends": weekly_trends,
        "city_comparisons": city_comparisons,
        "correlations": correlations,
        "hourly_heatmap": hourly_heatmap,
        "anomaly_history": anomaly_history,
        "ground_truth_events": gt_events,
    }


@router.get("/analytics/export")
def export_synthetic_csv(
    city: Optional[str] = Query(default=None),
    station_id: Optional[str] = Query(default=None),
    days: int = Query(default=30, ge=1, le=375),
    db: Session = Depends(get_db),
):
    sim_state = db.query(SimulationState).filter(SimulationState.id == 1).first()
    end_ts = sim_state.current_sim_time if sim_state else datetime(2026, 12, 10, 8, 0, 0)
    start_ts = end_ts - timedelta(days=days)

    q = db.query(Observation).filter(Observation.timestamp >= start_ts, Observation.timestamp <= end_ts)
    if city:
        q = q.filter(Observation.city == city)
    if station_id:
        q = q.filter(Observation.station_id == station_id)

    rows = q.order_by(Observation.station_id, Observation.timestamp).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "station_id", "city", "latitude", "longitude", "timestamp",
            "pm25_ug_m3", "pm10_ug_m3", "no2_ug_m3", "so2_ug_m3", "co_mg_m3", "o3_ug_m3",
            "temperature_c", "humidity_pct", "pressure_hpa", "wind_speed_kmh", "wind_direction_deg", "rainfall_mm",
            "aqi_value", "aqi_category", "aqi_valid", "data_source", "data_quality_flag",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.station_id, r.city, r.latitude, r.longitude, r.timestamp.isoformat(),
                r.pm25, r.pm10, r.no2, r.so2, r.co, r.o3,
                r.temperature, r.humidity, r.pressure, r.wind_speed, r.wind_direction, r.rainfall,
                r.aqi_value, r.aqi_category, r.aqi_valid, r.data_source, r.data_quality_flag,
            ]
        )

    output.seek(0)
    filename = f"airsense_synthetic_{city or 'all'}_{days}d.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/simulation/status")
def get_simulation_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    if runtime.sim_controller is None:
        raise HTTPException(status_code=503, detail="Simulation controller not initialized.")
    return runtime.sim_controller.status_dict(db)


@router.post("/simulation/scenario")
def trigger_simulation_scenario(
    payload: SimulationScenarioRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if runtime.sim_controller is None:
        raise HTTPException(status_code=503, detail="Simulation controller not initialized.")
    try:
        return runtime.sim_controller.trigger_scenario_or_step(
            db=db,
            scenario=payload.scenario,
            station_id=payload.station_id,
            city=payload.city,
            advance_hours=payload.advance_hours,
            intensity=payload.intensity,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/simulation/config")
def update_simulation_config(
    payload: SimulationConfigRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if runtime.sim_controller is None:
        raise HTTPException(status_code=503, detail="Simulation controller not initialized.")
    return runtime.sim_controller.update_config(
        db=db,
        city=payload.city,
        station_id=payload.station_id,
        speed_seconds=payload.speed_seconds,
    )


@router.post("/simulation/pause")
def pause_simulation(db: Session = Depends(get_db)) -> Dict[str, Any]:
    if runtime.sim_controller is None:
        raise HTTPException(status_code=503, detail="Simulation controller not initialized.")
    return runtime.sim_controller.pause(db)


@router.post("/simulation/resume")
def resume_simulation(db: Session = Depends(get_db)) -> Dict[str, Any]:
    if runtime.sim_controller is None:
        raise HTTPException(status_code=503, detail="Simulation controller not initialized.")
    return runtime.sim_controller.resume(db)


@router.post("/simulation/reset")
def reset_simulation(db: Session = Depends(get_db)) -> Dict[str, Any]:
    if runtime.sim_controller is None:
        raise HTTPException(status_code=503, detail="Simulation controller not initialized.")
    seed_database_from_synthetic_files(db, anomaly_engine=runtime.anomaly_engine, force_reset=True)
    return {
        "reset": True,
        "status": runtime.sim_controller.status_dict(db),
    }
