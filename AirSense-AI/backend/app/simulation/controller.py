from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
import uuid
import numpy as np
import pandas as pd
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database.models import (
    AlertRecord,
    AnomalyRecord,
    Observation,
    SimulationState,
    Station,
    SyntheticEventLabel,
)
from app.ml.anomaly_detector import AnomalyDetectorEngine
from app.ml.forecaster import ForecastEngine
from app.preprocessing.pipeline import POLLUTANTS, PHYSICAL_BOUNDS
from app.services.aqi_engine import calculate_cpcb_aqi_from_window, calculate_future_cpcb_aqi
from app.simulation.generator import EVENT_TYPES, SENSOR_FAULT_TYPES
from app.simulation.station_catalog import CITY_PROFILES, STATIONS, STATION_MAP, ZONE_MULTIPLIERS


SCENARIO_CATALOG: List[Dict[str, str]] = [
    {"id": "sudden_pm25_spike", "label": "Sudden PM2.5 Spike", "group": "environmental"},
    {"id": "sudden_pm10_spike", "label": "Sudden PM10 Spike", "group": "environmental"},
    {"id": "industrial_multi_pollutant", "label": "Industrial Multi-Pollutant Plume", "group": "environmental"},
    {"id": "unusual_no2_increase", "label": "Unusual NO2 Traffic Surge", "group": "environmental"},
    {"id": "low_wind_accumulation", "label": "Low-Wind Accumulation", "group": "environmental"},
    {"id": "heavy_rainfall_washout", "label": "Heavy Rainfall Washout", "group": "environmental"},
    {"id": "sensor_malfunction", "label": "Sensor Malfunction (Fault)", "group": "sensor_fault"},
    {"id": "missing_data", "label": "Missing Data Window", "group": "data_quality"},
    {"id": "communication_interruption", "label": "Communication Interruption", "group": "data_quality"},
    {"id": "gradual_sensor_drift", "label": "Gradual Sensor Drift (Fault)", "group": "sensor_fault"},
]


class SimulationController:
    """
    Manages interactive simulation state, advances simulated timestamps,
    injects controlled event scenarios, updates AQI, triggers anomaly detection,
    refreshes forecasts, and generates alerts.
    """

    def __init__(
        self,
        forecast_engine: Optional[ForecastEngine],
        anomaly_engine: Optional[AnomalyDetectorEngine],
    ):
        self.forecast_engine = forecast_engine
        self.anomaly_engine = anomaly_engine

    def get_state(self, db: Session) -> SimulationState:
        state = db.query(SimulationState).filter(SimulationState.id == 1).first()
        if not state:
            latest_obs = db.query(Observation).order_by(desc(Observation.timestamp)).first()
            sim_time = latest_obs.timestamp if latest_obs else datetime(2026, 12, 10, 8, 0, 0)
            state = SimulationState(
                id=1,
                is_running=True,
                is_paused=False,
                current_sim_time=sim_time,
                speed_seconds=5,
                selected_city="Delhi",
                selected_station="DEL-01",
                last_scenario=None,
                total_steps=0,
                updated_at=datetime.utcnow(),
            )
            db.add(state)
            db.commit()
            db.refresh(state)
        return state

    def status_dict(self, db: Session) -> Dict[str, Any]:
        s = self.get_state(db)
        return {
            "simulation_mode": True,
            "data_source": "SYNTHETIC",
            "is_running": s.is_running,
            "is_paused": s.is_paused,
            "current_sim_time": s.current_sim_time.isoformat(),
            "speed_seconds": s.speed_seconds,
            "selected_city": s.selected_city,
            "selected_station": s.selected_station,
            "last_scenario": s.last_scenario,
            "total_steps": s.total_steps,
            "available_scenarios": SCENARIO_CATALOG,
            "disclaimer": "SIMULATION MODE ACTIVE: All observations, forecasts, AQI, and alerts originate from synthetic data and offline pilot models.",
        }

    def pause(self, db: Session) -> Dict[str, Any]:
        s = self.get_state(db)
        s.is_paused = True
        s.is_running = False
        s.updated_at = datetime.utcnow()
        db.commit()
        return self.status_dict(db)

    def resume(self, db: Session) -> Dict[str, Any]:
        s = self.get_state(db)
        s.is_paused = False
        s.is_running = True
        s.updated_at = datetime.utcnow()
        db.commit()
        return self.status_dict(db)

    def update_config(
        self,
        db: Session,
        city: Optional[str] = None,
        station_id: Optional[str] = None,
        speed_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        s = self.get_state(db)
        if city is not None:
            s.selected_city = city
        if station_id is not None and station_id in STATION_MAP:
            s.selected_station = station_id
            s.selected_city = STATION_MAP[station_id].city
        if speed_seconds is not None:
            s.speed_seconds = max(1, min(60, int(speed_seconds)))
        s.updated_at = datetime.utcnow()
        db.commit()
        return self.status_dict(db)

    def trigger_scenario_or_step(
        self,
        db: Session,
        scenario: Optional[str] = None,
        station_id: Optional[str] = None,
        city: Optional[str] = None,
        advance_hours: int = 1,
        intensity: float = 1.0,
    ) -> Dict[str, Any]:
        """
        Advances simulated time by `advance_hours` (default 1h), generates new synthetic
        observations for all 15 stations, applies `scenario` if provided to the target station,
        validates data, recalculates CPCB AQI, runs anomaly detection, refreshes forecasts,
        and generates alerts.
        """
        state = self.get_state(db)

        target_station = station_id or state.selected_station or "DEL-01"
        if target_station not in STATION_MAP:
            # Pick first station in city if city provided
            if city:
                matches = [st.station_id for st in STATIONS if st.city == city]
                target_station = matches[0] if matches else "DEL-01"
            else:
                target_station = "DEL-01"

        if scenario and scenario not in EVENT_TYPES:
            raise ValueError(f"Unsupported scenario '{scenario}'. Valid options: {EVENT_TYPES}")

        state.selected_station = target_station
        state.selected_city = STATION_MAP[target_station].city

        advance_hours = max(1, min(6, int(advance_hours)))
        created_anomalies: List[Dict[str, Any]] = []
        created_alerts: List[Dict[str, Any]] = []
        updated_stations: List[Dict[str, Any]] = []

        for step in range(advance_hours):
            next_ts = state.current_sim_time + timedelta(hours=1)
            state.current_sim_time = next_ts
            state.total_steps += 1
            rng = np.random.default_rng(42 + state.total_steps * 131 + step)

            for st in STATIONS:
                prev_obs = (
                    db.query(Observation)
                    .filter(Observation.station_id == st.station_id)
                    .order_by(desc(Observation.timestamp))
                    .first()
                )
                new_vals = self._generate_next_hour_for_station(st.station_id, next_ts, prev_obs, rng)
                quality_flag = "VALID"

                # Apply controlled scenario to target station
                if scenario and st.station_id == target_station:
                    quality_flag = self._apply_runtime_scenario(
                        new_vals=new_vals,
                        scenario=scenario,
                        intensity=intensity,
                        prev_obs=prev_obs,
                    )

                obs_row = Observation(
                    station_id=st.station_id,
                    city=st.city,
                    latitude=st.latitude,
                    longitude=st.longitude,
                    timestamp=next_ts,
                    pm25=new_vals["pm25"],
                    pm10=new_vals["pm10"],
                    no2=new_vals["no2"],
                    so2=new_vals["so2"],
                    co=new_vals["co"],
                    o3=new_vals["o3"],
                    temperature=new_vals["temperature"],
                    humidity=new_vals["humidity"],
                    pressure=new_vals["pressure"],
                    wind_speed=new_vals["wind_speed"],
                    wind_direction=new_vals["wind_direction"],
                    rainfall=new_vals["rainfall"],
                    data_source="SYNTHETIC",
                    data_quality_flag=quality_flag,
                )
                db.add(obs_row)
                db.flush()

                # Pull trailing 24h for independent CPCB AQI calculation & anomaly detection
                tail_rows = (
                    db.query(Observation)
                    .filter(Observation.station_id == st.station_id)
                    .order_by(desc(Observation.timestamp))
                    .limit(24)
                    .all()
                )
                tail_df = pd.DataFrame(
                    [
                        {
                            "station_id": r.station_id,
                            "city": r.city,
                            "latitude": r.latitude,
                            "longitude": r.longitude,
                            "timestamp": r.timestamp,
                            "pm25": r.pm25,
                            "pm10": r.pm10,
                            "no2": r.no2,
                            "so2": r.so2,
                            "co": r.co,
                            "o3": r.o3,
                            "temperature": r.temperature,
                            "humidity": r.humidity,
                            "pressure": r.pressure,
                            "wind_speed": r.wind_speed,
                            "wind_direction": r.wind_direction,
                            "rainfall": r.rainfall,
                            "data_source": r.data_source,
                            "data_quality_flag": r.data_quality_flag,
                        }
                        for r in reversed(tail_rows)
                    ]
                )

                aqi_res = calculate_cpcb_aqi_from_window(tail_df, exclude_faulty=True)
                obs_row.aqi_value = aqi_res.aqi_value
                obs_row.aqi_category = aqi_res.aqi_category
                obs_row.aqi_valid = aqi_res.is_valid

                # Run anomaly detection on trailing window and retain detection for `next_ts`
                if self.anomaly_engine is not None:
                    dets = self.anomaly_engine.detect(tail_df)
                    for d in dets:
                        if pd.Timestamp(d["timestamp"]) == pd.Timestamp(next_ts):
                            anom = AnomalyRecord(
                                station_id=d["station_id"],
                                city=d["city"],
                                timestamp=next_ts,
                                anomaly_score=d["anomaly_score"],
                                pollutant_involved=d["pollutant_involved"],
                                anomaly_category=d["anomaly_category"],
                                severity=d["severity"],
                                detection_method=d["detection_method"],
                                explanation=d["explanation"],
                                is_sensor_fault=d["is_sensor_fault"],
                                ground_truth_label=scenario if (scenario and st.station_id == target_station) else None,
                            )
                            db.add(anom)
                            created_anomalies.append(
                                {
                                    "station_id": anom.station_id,
                                    "city": anom.city,
                                    "category": anom.anomaly_category,
                                    "severity": anom.severity,
                                    "is_sensor_fault": anom.is_sensor_fault,
                                    "score": anom.anomaly_score,
                                }
                            )
                            if anom.severity in ("high", "critical") or anom.is_sensor_fault:
                                alert = AlertRecord(
                                    station_id=anom.station_id,
                                    city=anom.city,
                                    timestamp=next_ts,
                                    alert_type="data_quality" if anom.is_sensor_fault else "anomaly_notification",
                                    severity=anom.severity,
                                    title=f"{'Sensor Fault' if anom.is_sensor_fault else 'Environmental Anomaly'}: {anom.anomaly_category.replace('_', ' ').title()}",
                                    message=anom.explanation,
                                    pollutant=anom.pollutant_involved,
                                    metric_value=anom.anomaly_score,
                                    status="active",
                                )
                                db.add(alert)
                                created_alerts.append({"station_id": alert.station_id, "title": alert.title, "severity": alert.severity})

                # Generate AQI threshold alerts if valid AQI is Poor or worse
                if aqi_res.is_valid and aqi_res.aqi_value is not None and aqi_res.aqi_value >= 201:
                    sev = "critical" if aqi_res.aqi_value >= 301 else "high"
                    alert = AlertRecord(
                        station_id=st.station_id,
                        city=st.city,
                        timestamp=next_ts,
                        alert_type="pollution_alert",
                        severity=sev,
                        title=f"{aqi_res.aqi_category} Simulated AQI ({aqi_res.aqi_value:.0f}) at {st.station_name}",
                        message=f"Simulated CPCB AQI reached {aqi_res.aqi_value:.0f} ({aqi_res.aqi_category}), driven by {aqi_res.prominent_pollutant}.",
                        pollutant=aqi_res.prominent_pollutant,
                        metric_value=aqi_res.aqi_value,
                        status="active",
                    )
                    db.add(alert)
                    created_alerts.append({"station_id": alert.station_id, "title": alert.title, "severity": alert.severity})

                if st.station_id == target_station:
                    updated_stations.append(
                        {
                            "station_id": st.station_id,
                            "timestamp": next_ts.isoformat(),
                            "pm25": obs_row.pm25,
                            "pm10": obs_row.pm10,
                            "no2": obs_row.no2,
                            "aqi_value": obs_row.aqi_value,
                            "aqi_category": obs_row.aqi_category,
                            "aqi_valid": obs_row.aqi_valid,
                            "data_quality_flag": obs_row.data_quality_flag,
                        }
                    )

            # Record synthetic ground-truth label for runtime-triggered scenario
            if scenario:
                state.last_scenario = scenario
                evt = SyntheticEventLabel(
                    event_id=f"RT-{uuid.uuid4().hex[:10].upper()}",
                    station_id=target_station,
                    city=STATION_MAP[target_station].city,
                    event_type=scenario,
                    event_group=(
                        "sensor_fault"
                        if scenario in ("sensor_malfunction", "gradual_sensor_drift")
                        else ("data_quality" if scenario in ("missing_data", "communication_interruption") else "environmental")
                    ),
                    pollutant_involved="PM2.5" if "pm25" in scenario else ("ALL" if scenario == "communication_interruption" else "MULTI"),
                    start_timestamp=next_ts,
                    end_timestamp=next_ts,
                    severity="high",
                    description=f"Runtime interactive simulation scenario '{scenario}' triggered at {target_station}.",
                    is_runtime_triggered=True,
                )
                db.add(evt)

        # Refresh forecast for target station so predicted AQI warnings can also fire
        refreshed_forecast = None
        if self.forecast_engine is not None:
            hist_rows = (
                db.query(Observation)
                .filter(Observation.station_id == target_station)
                .order_by(desc(Observation.timestamp))
                .limit(48)
                .all()
            )
            hist_df = pd.DataFrame(
                [
                    {
                        "station_id": r.station_id,
                        "city": r.city,
                        "latitude": r.latitude,
                        "longitude": r.longitude,
                        "timestamp": r.timestamp,
                        "pm25": r.pm25,
                        "pm10": r.pm10,
                        "no2": r.no2,
                        "so2": r.so2,
                        "co": r.co,
                        "o3": r.o3,
                        "temperature": r.temperature,
                        "humidity": r.humidity,
                        "pressure": r.pressure,
                        "wind_speed": r.wind_speed,
                        "wind_direction": r.wind_direction,
                        "rainfall": r.rainfall,
                        "data_source": r.data_source,
                        "data_quality_flag": r.data_quality_flag,
                    }
                    for r in reversed(hist_rows)
                ]
            )
            fc = self.forecast_engine.predict_station(hist_df, model_name="xgboost")
            aqi_6h = calculate_future_cpcb_aqi(hist_df, fc["flat_for_aqi"], 6)
            aqi_24h = calculate_future_cpcb_aqi(hist_df, fc["flat_for_aqi"], 24)
            refreshed_forecast = {
                "station_id": target_station,
                "aqi_6h": aqi_6h.aqi_value,
                "aqi_24h": aqi_24h.aqi_value,
            }
            if aqi_6h.is_valid and aqi_6h.aqi_value is not None and aqi_6h.aqi_value >= 201:
                alert = AlertRecord(
                    station_id=target_station,
                    city=STATION_MAP[target_station].city,
                    timestamp=state.current_sim_time,
                    alert_type="predicted_aqi_warning",
                    severity="high" if aqi_6h.aqi_value < 301 else "critical",
                    title=f"6h Predicted AQI Warning ({aqi_6h.aqi_value:.0f}) at {STATION_MAP[target_station].station_name}",
                    message=f"XGBoost forecast projects {aqi_6h.aqi_category} AQI ({aqi_6h.aqi_value:.0f}) in 6 hours.",
                    pollutant=aqi_6h.prominent_pollutant,
                    metric_value=aqi_6h.aqi_value,
                    status="active",
                )
                db.add(alert)
                created_alerts.append({"station_id": alert.station_id, "title": alert.title, "severity": alert.severity})

        state.updated_at = datetime.utcnow()
        db.commit()

        return {
            "status": self.status_dict(db),
            "target_station": target_station,
            "scenario_applied": scenario,
            "latest_target_observation": updated_stations[-1] if updated_stations else None,
            "anomalies_detected": created_anomalies,
            "alerts_generated": created_alerts,
            "refreshed_forecast": refreshed_forecast,
        }

    def _generate_next_hour_for_station(
        self,
        station_id: str,
        ts: datetime,
        prev_obs: Optional[Observation],
        rng: np.random.Generator,
    ) -> Dict[str, Optional[float]]:
        meta = STATION_MAP[station_id]
        profile = CITY_PROFILES[meta.city]
        zmult = ZONE_MULTIPLIERS[meta.zone_type]

        hour = ts.hour
        dow = ts.weekday()
        doy = ts.timetuple().tm_yday

        diurnal_temp = profile.temp_amp_diurnal * np.sin(2 * np.pi * (hour - 8.5) / 24.0)
        seasonal_temp = profile.temp_amp_seasonal * np.cos(2 * np.pi * (doy - 135.0) / 365.0)
        target_temp = profile.temp_mean + seasonal_temp + diurnal_temp

        prev_temp = prev_obs.temperature if (prev_obs and prev_obs.temperature is not None) else target_temp
        temp = float(np.clip(0.75 * prev_temp + 0.25 * target_temp + rng.normal(0, 0.45), 4.0, 46.5))

        prev_wind = prev_obs.wind_speed if (prev_obs and prev_obs.wind_speed is not None) else profile.wind_base
        wind_target = profile.wind_base + 2.6 * np.sin(2 * np.pi * (hour - 9.0) / 24.0)
        wind_speed = float(np.clip(0.75 * prev_wind + 0.25 * wind_target + rng.normal(0, 1.1), 0.8, 38.0))

        prev_wd = prev_obs.wind_direction if (prev_obs and prev_obs.wind_direction is not None) else 270.0
        wind_dir = float((prev_wd + rng.normal(0, 10.0)) % 360.0)

        rain = 0.0
        if rng.random() < 0.03:
            rain = float(round(rng.gamma(1.3, 2.5), 2))

        hum_target = profile.humidity_base - 1.6 * diurnal_temp + (12.0 if rain > 0 else 0.0)
        prev_hum = prev_obs.humidity if (prev_obs and prev_obs.humidity is not None) else hum_target
        humidity = float(np.clip(0.75 * prev_hum + 0.25 * hum_target + rng.normal(0, 2.0), 18.0, 99.0))

        base_p = 918.0 if meta.city == "Bengaluru" else (990.0 if meta.city == "Hyderabad" else 1011.0)
        prev_p = prev_obs.pressure if (prev_obs and prev_obs.pressure is not None) else base_p
        pressure = float(np.clip(0.85 * prev_p + 0.15 * base_p + rng.normal(0, 0.5), 900.0, 1030.0))

        # Pollutant targets
        morning_rush = np.exp(-0.5 * ((hour - 9.0) / 2.1) ** 2)
        evening_rush = np.exp(-0.5 * ((hour - 20.0) / 2.6) ** 2)
        traffic_wave = 0.78 + 0.36 * morning_rush + 0.44 * evening_rush
        weekday_f = 1.08 if dow < 5 else 0.84
        winter_wave = np.cos(2 * np.pi * (doy - 10.0) / 365.0)
        season_f = ((0.72 + profile.winter_inversion_factor) / 2.0) + ((profile.winter_inversion_factor - 0.72) / 2.0) * winter_wave
        disp = np.clip((profile.wind_base / (wind_speed + 2.2)) ** 0.42, 0.58, 1.65)
        wash = 0.65 if rain > 5.0 else 1.0

        def blend(prev_v: Optional[float], target_v: float, noise_sd: float, lo: float, hi: float, dec: int = 2) -> float:
            base = prev_v if (prev_v is not None and prev_v >= 0) else target_v
            val = 0.72 * base + 0.28 * target_v + rng.normal(0, noise_sd)
            return round(float(np.clip(val, lo, hi)), dec)

        pm25 = blend(prev_obs.pm25 if prev_obs else None, profile.base_pm25 * zmult["pm25"] * season_f * traffic_wave * weekday_f * disp * wash, 3.0, 4.0, 480.0)
        pm10 = blend(prev_obs.pm10 if prev_obs else None, max(pm25 * 1.3, profile.base_pm10 * zmult["pm10"] * season_f * traffic_wave * weekday_f * disp * wash), 5.0, 8.0, 620.0)
        no2 = blend(prev_obs.no2 if prev_obs else None, profile.base_no2 * zmult["no2"] * traffic_wave * weekday_f * disp, 2.2, 3.0, 320.0)
        so2 = blend(prev_obs.so2 if prev_obs else None, profile.base_so2 * zmult["so2"] * disp, 1.2, 1.5, 240.0)
        co = blend(prev_obs.co if prev_obs else None, profile.base_co * zmult["co"] * traffic_wave * weekday_f, 0.08, 0.1, 14.0, dec=3)
        solar = np.exp(-0.5 * ((hour - 14.0) / 3.2) ** 2)
        o3 = blend(prev_obs.o3 if prev_obs else None, profile.base_o3 * zmult["o3"] * (0.55 + 0.95 * solar), 2.5, 5.0, 240.0)

        return {
            "pm25": pm25,
            "pm10": pm10,
            "no2": no2,
            "so2": so2,
            "co": co,
            "o3": o3,
            "temperature": round(temp, 2),
            "humidity": round(humidity, 1),
            "pressure": round(pressure, 1),
            "wind_speed": round(wind_speed, 2),
            "wind_direction": round(wind_dir, 1),
            "rainfall": rain,
        }

    def _apply_runtime_scenario(
        self,
        new_vals: Dict[str, Optional[float]],
        scenario: str,
        intensity: float,
        prev_obs: Optional[Observation],
    ) -> str:
        scale = max(0.5, min(2.0, float(intensity)))
        if scenario == "sudden_pm25_spike":
            new_vals["pm25"] = round((new_vals["pm25"] or 40.0) + 155.0 * scale, 2)
            new_vals["pm10"] = round((new_vals["pm10"] or 80.0) + 135.0 * scale, 2)
            new_vals["co"] = round((new_vals["co"] or 1.0) + 0.7 * scale, 3)
            return "VALID"
        if scenario == "sudden_pm10_spike":
            new_vals["pm10"] = round((new_vals["pm10"] or 80.0) + 240.0 * scale, 2)
            new_vals["pm25"] = round((new_vals["pm25"] or 40.0) + 45.0 * scale, 2)
            return "VALID"
        if scenario == "industrial_multi_pollutant":
            new_vals["so2"] = round((new_vals["so2"] or 15.0) + 95.0 * scale, 2)
            new_vals["no2"] = round((new_vals["no2"] or 35.0) + 75.0 * scale, 2)
            new_vals["pm25"] = round((new_vals["pm25"] or 40.0) + 90.0 * scale, 2)
            new_vals["pm10"] = round((new_vals["pm10"] or 80.0) + 120.0 * scale, 2)
            return "VALID"
        if scenario == "unusual_no2_increase":
            new_vals["no2"] = round((new_vals["no2"] or 35.0) + 105.0 * scale, 2)
            new_vals["co"] = round((new_vals["co"] or 1.0) + 1.2 * scale, 3)
            new_vals["o3"] = round(max(6.0, (new_vals["o3"] or 40.0) * 0.65), 2)
            return "VALID"
        if scenario == "low_wind_accumulation":
            new_vals["wind_speed"] = 1.1
            new_vals["pm25"] = round((new_vals["pm25"] or 40.0) * 1.9, 2)
            new_vals["pm10"] = round((new_vals["pm10"] or 80.0) * 1.75, 2)
            new_vals["no2"] = round((new_vals["no2"] or 35.0) * 1.65, 2)
            return "VALID"
        if scenario == "heavy_rainfall_washout":
            new_vals["rainfall"] = 28.5
            new_vals["humidity"] = 95.0
            new_vals["pm25"] = round(max(6.0, (new_vals["pm25"] or 40.0) * 0.35), 2)
            new_vals["pm10"] = round(max(10.0, (new_vals["pm10"] or 80.0) * 0.30), 2)
            return "VALID"
        if scenario == "sensor_malfunction":
            new_vals["pm25"] = -14.0
            return "SENSOR_FAULT"
        if scenario == "missing_data":
            new_vals["pm25"] = None
            new_vals["no2"] = None
            return "MISSING_DATA"
        if scenario == "communication_interruption":
            for p in POLLUTANTS:
                new_vals[p] = None
            return "COMM_INTERRUPTION"
        if scenario == "gradual_sensor_drift":
            prev_so2 = prev_obs.so2 if (prev_obs and prev_obs.so2 is not None) else 15.0
            new_vals["so2"] = round(max(prev_so2, 15.0) + 42.0 * scale, 2)
            return "DRIFT_SUSPECTED"
        return "VALID"
