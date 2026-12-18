from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.preprocessing.pipeline import (
    POLLUTANTS,
    build_causal_features,
    chronological_split,
    validate_and_align_station_df,
)
from app.services.aqi_engine import (
    calculate_cpcb_aqi_from_window,
    classify_aqi_category,
    compute_sub_index,
)
from app.simulation.generator import EVENT_TYPES, generate_full_synthetic_dataset
from app.simulation.station_catalog import STATIONS


def test_synthetic_data_generation_and_events():
    ds = generate_full_synthetic_dataset(months=12, seed=42, save_files=False)
    obs = ds.observations
    ev = ds.events

    assert not obs.empty
    assert set(obs["city"].unique()) == {"Coimbatore", "Chennai", "Bengaluru", "Hyderabad", "Delhi"}
    assert obs["station_id"].nunique() == len(STATIONS) == 15
    assert (obs["data_source"] == "SYNTHETIC").all()

    # Minimum 12 months (>= 8640 hours per station)
    counts_per_station = obs.groupby("station_id")["timestamp"].count()
    assert (counts_per_station >= 8640).all()

    # All 10 controlled scenarios present in separate ground-truth label table
    assert set(ev["event_type"].unique()) == set(EVENT_TYPES)


def test_preprocessing_no_leakage_and_validation():
    base_ts = datetime(2026, 1, 1, 0, 0)
    rows = []
    for h in range(40):
        rows.append(
            {
                "station_id": "DEL-01",
                "city": "Delhi",
                "latitude": 28.64,
                "longitude": 77.31,
                "timestamp": base_ts + timedelta(hours=h),
                "pm25": 60.0 + h,
                "pm10": 120.0 + h,
                "no2": 40.0,
                "so2": 15.0,
                "co": 1.1,
                "o3": 35.0,
                "temperature": 20.0,
                "humidity": 55.0,
                "pressure": 1012.0,
                "wind_speed": 6.0,
                "wind_direction": 270.0,
                "rainfall": 0.0,
                "data_source": "SYNTHETIC",
                "data_quality_flag": "VALID",
            }
        )
    # Add duplicate and out-of-range fault
    rows.append(dict(rows[5]))
    rows[10]["pm25"] = -25.0

    df = pd.DataFrame(rows)
    cleaned, stats = validate_and_align_station_df(df)
    assert stats["duplicates_removed"] == 1
    assert stats["out_of_bounds_flagged"] >= 1
    assert pd.isna(cleaned.loc[cleaned["timestamp"] == base_ts + timedelta(hours=10), "pm25"].iloc[0])

    # Verify causal features: changing future row 30 must not alter feature values at row 20
    feat_a, art = build_causal_features(cleaned, fit_medians=True)
    cleaned_mod = cleaned.copy()
    cleaned_mod.loc[30:, "pm25"] = 450.0
    feat_b, _ = build_causal_features(cleaned_mod, artifact=art, fit_medians=False)
    row20_a = feat_a.iloc[20][art.feature_columns].to_numpy(dtype=np.float64)
    row20_b = feat_b.iloc[20][art.feature_columns].to_numpy(dtype=np.float64)
    np.testing.assert_allclose(row20_a, row20_b)

    tr, va, te, _, _ = chronological_split(feat_a)
    assert tr["timestamp"].max() < va["timestamp"].min() < te["timestamp"].min()


def test_cpcb_aqi_calculation_and_sufficiency():
    # Sub-index verification: PM2.5 = 60 -> 100; PM2.5 = 90 -> 200
    assert compute_sub_index("pm25", 60.0) == 100.0
    assert compute_sub_index("pm25", 90.0) == 200.0
    assert classify_aqi_category(150.0) == "Moderate"
    assert classify_aqi_category(350.0) == "Very Poor"

    # Valid 24h window
    base = datetime(2026, 5, 1, 0, 0)
    rows = [
        {
            "timestamp": base + timedelta(hours=h),
            "pm25": 75.0,   # sub-index ~ 150.5
            "pm10": 150.0,  # sub-index ~ 134.0
            "no2": 50.0,    # sub-index ~ 63.25
            "so2": 20.0,
            "co": 1.2,
            "o3": 45.0,
            "data_quality_flag": "VALID",
        }
        for h in range(24)
    ]
    res = calculate_cpcb_aqi_from_window(pd.DataFrame(rows))
    assert res.is_valid is True
    assert res.prominent_pollutant == "PM25"
    assert 145 <= res.aqi_value <= 155

    # Missing data scenario: only 10 valid hours out of 24 -> invalid AQI
    sparse_df = pd.DataFrame(rows)
    sparse_df.loc[:13, ["pm25", "pm10", "no2", "so2"]] = np.nan
    sparse_res = calculate_cpcb_aqi_from_window(sparse_df)
    assert sparse_res.is_valid is False
    assert sparse_res.aqi_value is None
    assert sparse_res.aqi_category == "Insufficient Data"


def test_fastapi_endpoints_and_simulation_flow():
    from app.main import app

    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["simulation_mode"] is True

        # Core endpoints
        assert client.get("/api/locations").status_code == 200
        assert client.get("/api/overview").status_code == 200
        assert client.get("/api/monitoring/current").status_code == 200
        assert client.get("/api/monitoring/history?station_id=DEL-01&hours=24").status_code == 200
        assert client.get("/api/aqi?station_id=DEL-01").status_code == 200

        # Forecast & ML endpoints
        fc = client.get("/api/forecast?station_id=DEL-01&model=xgboost")
        assert fc.status_code == 200
        assert [h["horizon_hours"] for h in fc.json()["horizons"]] == [1, 6, 12, 24]

        pf = client.get("/api/forecast/pollutants?station_id=DEL-01&pollutant=pm25")
        assert pf.status_code == 200
        assert len(pf.json()["forecast_comparison"]) == 4

        perf = client.get("/api/model/performance")
        assert perf.status_code == 200
        assert len(perf.json()["metrics"]) >= 24 * 3

        exp = client.get("/api/model/explainability?station_id=DEL-01&pollutant=pm25&horizon=6")
        assert exp.status_code == 200
        assert len(exp.json()["global_importance"]) > 0
        assert len(exp.json()["local_explanation"]["top_contributions"]) > 0

        # Anomaly, Alerts, Analytics & CSV Export
        assert client.get("/api/anomalies").status_code == 200
        alerts_res = client.get("/api/alerts")
        assert alerts_res.status_code == 200
        assert client.get("/api/analytics/trends?days=14").status_code == 200
        csv_res = client.get("/api/analytics/export?city=Delhi&days=7")
        assert csv_res.status_code == 200
        assert "pm25_ug_m3" in csv_res.text

        # Simulation controls: pause, resume, trigger PM2.5 spike, verify anomaly + forecast + AQI update
        assert client.post("/api/simulation/pause").json()["is_paused"] is True
        assert client.post("/api/simulation/resume").json()["is_paused"] is False

        sim_before = client.get("/api/simulation/status").json()["current_sim_time"]
        trig = client.post(
            "/api/simulation/scenario",
            json={"scenario": "sudden_pm25_spike", "station_id": "BLR-01", "advance_hours": 1, "intensity": 1.2},
        )
        assert trig.status_code == 200
        body = trig.json()
        assert body["status"]["current_sim_time"] != sim_before
        assert body["latest_target_observation"]["pm25"] > 150.0
        assert len(body["anomalies_detected"]) >= 1
        assert body["anomalies_detected"][0]["is_sensor_fault"] is False

        # Trigger missing data scenario and verify sensor/data-quality flag separation
        miss_trig = client.post(
            "/api/simulation/scenario",
            json={"scenario": "communication_interruption", "station_id": "COI-01", "advance_hours": 1},
        )
        assert miss_trig.status_code == 200
        miss_body = miss_trig.json()
        assert miss_body["latest_target_observation"]["data_quality_flag"] == "COMM_INTERRUPTION"
        assert miss_body["anomalies_detected"][0]["is_sensor_fault"] is True

        # Alert acknowledge/resolve
        latest_alerts = client.get("/api/alerts?status=active").json()["alerts"]
        if latest_alerts:
            aid = latest_alerts[0]["id"]
            assert client.post(f"/api/alerts/{aid}/acknowledge").json()["status"] == "acknowledged"
            assert client.post(f"/api/alerts/{aid}/resolve").json()["status"] == "resolved"

        # Reset back to clean baseline
        reset_res = client.post("/api/simulation/reset")
        assert reset_res.status_code == 200
        assert reset_res.json()["reset"] is True
