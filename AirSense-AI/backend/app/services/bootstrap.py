import logging
from datetime import datetime, timedelta
from typing import Optional
import pandas as pd
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import (
    AlertRecord,
    AnomalyRecord,
    Observation,
    SimulationState,
    Station,
    SyntheticEventLabel,
)
from app.ml.anomaly_detector import AnomalyDetectorEngine
from app.services.aqi_engine import compute_rolling_cpcb_aqi_series
from app.simulation.station_catalog import STATIONS

logger = logging.getLogger(__name__)


def seed_database_from_synthetic_files(
    db: Session,
    anomaly_engine: Optional[AnomalyDetectorEngine] = None,
    force_reset: bool = False,
) -> None:
    """
    Populates SQLite / PostgreSQL with stations, synthetic historical observations
    (with precomputed CPCB AQI), synthetic ground-truth event labels, recent anomalies,
    and initial alerts.
    """
    existing_obs_count = db.query(Observation).count()
    if existing_obs_count > 0 and not force_reset:
        return

    obs_path = settings.datasets_synthetic_dir / "synthetic_observations.parquet"
    events_path = settings.datasets_synthetic_dir / "synthetic_events.parquet"
    baseline_end_ts = datetime(2026, 12, 10, 8, 0, 0)

    if force_reset:
        # Fast reset if baseline 12-month dataset is already present in DB
        baseline_count = (
            db.query(Observation)
            .filter(Observation.timestamp <= baseline_end_ts)
            .count()
        )
        if baseline_count >= 130000:
            db.query(Observation).filter(Observation.timestamp > baseline_end_ts).delete()
            db.query(SyntheticEventLabel).filter(SyntheticEventLabel.is_runtime_triggered == True).delete()  # noqa: E712
            db.query(AlertRecord).delete()
            db.query(AnomalyRecord).delete()
            db.query(SimulationState).delete()
            db.commit()

            obs_df = pd.read_parquet(obs_path)
            obs_df["timestamp"] = pd.to_datetime(obs_df["timestamp"])
            events_df = pd.read_parquet(events_path)
            max_ts = obs_df["timestamp"].max()
            _seed_recent_anomalies_and_alerts(db, obs_df, events_df, max_ts, anomaly_engine)
            db.add(
                SimulationState(
                    id=1,
                    is_running=True,
                    is_paused=False,
                    current_sim_time=max_ts.to_pydatetime(),
                    speed_seconds=settings.simulation_speed_seconds,
                    selected_city="Delhi",
                    selected_station="DEL-01",
                    last_scenario=None,
                    total_steps=0,
                    updated_at=datetime.utcnow(),
                )
            )
            db.commit()
            logger.info("Fast simulation reset completed.")
            return

        db.query(AlertRecord).delete()
        db.query(AnomalyRecord).delete()
        db.query(SyntheticEventLabel).delete()
        db.query(Observation).delete()
        db.query(SimulationState).delete()
        db.query(Station).delete()
        db.commit()

    # 1. Stations
    for st in STATIONS:
        db.add(
            Station(
                station_id=st.station_id,
                station_name=st.station_name,
                city=st.city,
                latitude=st.latitude,
                longitude=st.longitude,
                zone_type=st.zone_type,
                data_source="SYNTHETIC",
            )
        )
    db.commit()

    # 2. Load generated observations & compute CPCB AQI
    obs_path = settings.datasets_synthetic_dir / "synthetic_observations.parquet"
    events_path = settings.datasets_synthetic_dir / "synthetic_events.parquet"

    obs_df = pd.read_parquet(obs_path)
    obs_df["timestamp"] = pd.to_datetime(obs_df["timestamp"])

    logger.info("Computing CPCB rolling AQI for %d synthetic observations...", len(obs_df))
    obs_with_aqi = compute_rolling_cpcb_aqi_series(obs_df)

    # Insert rapidly via SQLAlchemy Core bulk insert
    obs_with_aqi["timestamp"] = obs_with_aqi["timestamp"].dt.to_pydatetime()
    obs_cols = [
        "station_id", "city", "latitude", "longitude", "timestamp",
        "pm25", "pm10", "no2", "so2", "co", "o3",
        "temperature", "humidity", "pressure", "wind_speed", "wind_direction", "rainfall",
        "data_source", "data_quality_flag", "aqi_value", "aqi_category", "aqi_valid",
    ]
    insert_df = obs_with_aqi[obs_cols].copy()
    records = insert_df.where(pd.notnull(insert_df), None).to_dict(orient="records")

    chunk_size = 20000
    for start in range(0, len(records), chunk_size):
        db.execute(Observation.__table__.insert(), records[start : start + chunk_size])
    db.commit()

    # 3. Ground truth event labels
    events_df = pd.read_parquet(events_path)
    ev_records = []
    for row in events_df.itertuples(index=False):
        ev_records.append(
            {
                "event_id": row.event_id,
                "station_id": row.station_id,
                "city": row.city,
                "event_type": row.event_type,
                "event_group": row.event_group,
                "pollutant_involved": row.pollutant_involved,
                "start_timestamp": pd.Timestamp(row.start_timestamp).to_pydatetime(),
                "end_timestamp": pd.Timestamp(row.end_timestamp).to_pydatetime(),
                "severity": row.severity,
                "description": row.description,
                "is_runtime_triggered": bool(row.is_runtime_triggered),
            }
        )
    db.bulk_insert_mappings(SyntheticEventLabel, ev_records)
    db.commit()

    # 4. Run anomaly detection on recent 30 days to populate anomaly history table
    max_ts = obs_df["timestamp"].max()
    _seed_recent_anomalies_and_alerts(db, obs_df, events_df, max_ts, anomaly_engine)

    # 5. Simulation state
    db.add(
        SimulationState(
            id=1,
            is_running=True,
            is_paused=False,
            current_sim_time=max_ts.to_pydatetime(),
            speed_seconds=settings.simulation_speed_seconds,
            selected_city="Delhi",
            selected_station="DEL-01",
            last_scenario=None,
            total_steps=0,
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()
    logger.info("Database seeded with %d observations and %d ground-truth events.", len(records), len(ev_records))


def _seed_recent_anomalies_and_alerts(
    db: Session,
    obs_df: pd.DataFrame,
    events_df: pd.DataFrame,
    max_ts: pd.Timestamp,
    anomaly_engine: Optional[AnomalyDetectorEngine],
) -> None:
    recent_cutoff = max_ts - timedelta(days=30)
    recent_obs = obs_df[obs_df["timestamp"] >= recent_cutoff].copy()
    if anomaly_engine is not None and not recent_obs.empty:
        dets = anomaly_engine.detect(recent_obs)
        events_df["start_timestamp"] = pd.to_datetime(events_df["start_timestamp"])
        events_df["end_timestamp"] = pd.to_datetime(events_df["end_timestamp"])
        anom_rows = []
        alert_rows = []
        for d in dets:
            ts = pd.Timestamp(d["timestamp"])
            match = events_df[
                (events_df["station_id"] == d["station_id"])
                & (events_df["start_timestamp"] <= ts)
                & (events_df["end_timestamp"] >= ts)
            ]
            gt_label = str(match.iloc[0]["event_type"]) if not match.empty else None
            anom_rows.append(
                {
                    "station_id": d["station_id"],
                    "city": d["city"],
                    "timestamp": ts.to_pydatetime(),
                    "anomaly_score": d["anomaly_score"],
                    "pollutant_involved": d["pollutant_involved"],
                    "anomaly_category": d["anomaly_category"],
                    "severity": d["severity"],
                    "detection_method": d["detection_method"],
                    "explanation": d["explanation"],
                    "is_sensor_fault": d["is_sensor_fault"],
                    "ground_truth_label": gt_label,
                }
            )
            if ts >= max_ts - timedelta(hours=72) and (d["severity"] in ("high", "critical") or d["is_sensor_fault"]):
                alert_rows.append(
                    {
                        "station_id": d["station_id"],
                        "city": d["city"],
                        "timestamp": ts.to_pydatetime(),
                        "alert_type": "data_quality" if d["is_sensor_fault"] else "anomaly_notification",
                        "severity": d["severity"],
                        "title": f"{'Sensor Fault' if d['is_sensor_fault'] else 'Anomaly'}: {d['anomaly_category'].replace('_', ' ').title()}",
                        "message": d["explanation"],
                        "pollutant": d["pollutant_involved"],
                        "metric_value": d["anomaly_score"],
                        "status": "active",
                    }
                )
        if anom_rows:
            db.bulk_insert_mappings(AnomalyRecord, anom_rows)
        if alert_rows:
            db.bulk_insert_mappings(AlertRecord, alert_rows[-25:])
        db.commit()
