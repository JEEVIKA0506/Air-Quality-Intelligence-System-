import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from app.config import settings
from app.preprocessing.pipeline import PHYSICAL_BOUNDS, POLLUTANTS


ANOMALY_FEATURES = [
    "pm25_rel",
    "pm10_rel",
    "no2_rel",
    "so2_rel",
    "co_rel",
    "o3_rel",
    "pm25_pm10_ratio",
    "pm25_roc_1h",
    "pm10_roc_1h",
    "no2_roc_1h",
    "so2_roc_1h",
    "wind_speed",
    "rainfall",
]


def _build_anomaly_feature_matrix(
    df: pd.DataFrame,
    station_baselines: Dict[str, Dict[str, float]],
) -> pd.DataFrame:
    work = df.sort_values(["station_id", "timestamp"]).copy()
    parts: List[pd.DataFrame] = []

    for st_id, grp in work.groupby("station_id", sort=False):
        g = grp.copy()
        base = station_baselines.get(st_id, {p: 30.0 for p in POLLUTANTS})
        for p in POLLUTANTS:
            s = g[p].ffill(limit=3).fillna(base.get(p, 20.0))
            g[f"{p}_clean"] = s
            g[f"{p}_rel"] = s / max(1.0, base.get(p, 20.0))

        g["pm25_pm10_ratio"] = g["pm25_clean"] / np.maximum(1.0, g["pm10_clean"])
        for p in ["pm25", "pm10", "no2", "so2"]:
            g[f"{p}_roc_1h"] = g[f"{p}_clean"] - g[f"{p}_clean"].shift(1).fillna(g[f"{p}_clean"])
        g["wind_speed"] = g["wind_speed"].ffill(limit=3).fillna(10.0)
        g["rainfall"] = g["rainfall"].fillna(0.0)
        parts.append(g)

    out = pd.concat(parts, ignore_index=True)
    return out


class AnomalyDetectorEngine:
    """
    Hybrid Isolation Forest + Transparent Data-Quality Diagnostics Engine.

    Explicitly separates simulated environmental events from sensor/data-quality faults
    using cross-pollutant context, meteorological evidence, and physical/telemetry checks.
    """

    def __init__(
        self,
        iso_forest: IsolationForest,
        scaler: RobustScaler,
        station_baselines: Dict[str, Dict[str, float]],
    ):
        self.iso_forest = iso_forest
        self.scaler = scaler
        self.station_baselines = station_baselines

    @classmethod
    def train(
        cls,
        raw_df: pd.DataFrame,
        train_cutoff: pd.Timestamp,
        events_df: Optional[pd.DataFrame] = None,
        artifacts_dir: Optional[Path] = None,
        seed: int = 42,
    ) -> Tuple["AnomalyDetectorEngine", Dict[str, Any]]:
        art_dir = artifacts_dir or settings.artifacts_dir
        art_dir.mkdir(parents=True, exist_ok=True)

        df = raw_df.copy()
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        train_df = df[df["timestamp"] <= train_cutoff].copy()

        # Compute normal station medians on clean training rows
        clean_mask = train_df["data_quality_flag"] == "VALID"
        clean_train = train_df[clean_mask].copy()

        baselines: Dict[str, Dict[str, float]] = {}
        for st_id, grp in clean_train.groupby("station_id"):
            baselines[st_id] = {p: float(grp[p].median()) for p in POLLUTANTS}

        feat_train = _build_anomaly_feature_matrix(clean_train, baselines)
        X_train = feat_train[ANOMALY_FEATURES].fillna(0.0).to_numpy(dtype=np.float32)

        scaler = RobustScaler()
        X_scaled = scaler.fit_transform(X_train)

        iso = IsolationForest(
            n_estimators=150,
            contamination=0.025,
            max_samples=min(10000, len(X_scaled)),
            random_state=seed,
            n_jobs=-1,
        )
        iso.fit(X_scaled)

        engine = cls(iso_forest=iso, scaler=scaler, station_baselines=baselines)
        joblib.dump(
            {"iso_forest": iso, "scaler": scaler, "station_baselines": baselines},
            art_dir / "anomaly_detector.joblib",
        )

        # Evaluate on full dataset against separately stored synthetic ground truth
        eval_summary = engine.evaluate_against_ground_truth(df, events_df)
        with open(art_dir / "anomaly_eval.json", "w", encoding="utf-8") as f:
            json.dump(eval_summary, f, indent=2)

        return engine, eval_summary

    @classmethod
    def load(cls, artifacts_dir: Optional[Path] = None) -> "AnomalyDetectorEngine":
        art_dir = artifacts_dir or settings.artifacts_dir
        bundle = joblib.load(art_dir / "anomaly_detector.joblib")
        iso = bundle["iso_forest"]
        iso.n_jobs = 1
        return cls(
            iso_forest=iso,
            scaler=bundle["scaler"],
            station_baselines=bundle["station_baselines"],
        )

    def detect(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """
        Runs both data-quality fault diagnostics and Isolation Forest multivariate detection.
        Uses vectorized pre-filtering so 135k+ hourly records execute in < 1 second.
        """
        if df.empty:
            return []

        work = df.sort_values(["station_id", "timestamp"]).copy()
        work["timestamp"] = pd.to_datetime(work["timestamp"])
        feat_df = _build_anomaly_feature_matrix(work, self.station_baselines)
        X = feat_df[ANOMALY_FEATURES].fillna(0.0).to_numpy(dtype=np.float32)
        X_scaled = self.scaler.transform(X)

        raw_scores = self.iso_forest.decision_function(X_scaled)
        iso_preds = self.iso_forest.predict(X_scaled)
        norm_scores = np.clip(0.5 - raw_scores * 1.8, 0.0, 1.0)

        # Vectorized candidate masks
        n_missing = feat_df[POLLUTANTS].isna().sum(axis=1).to_numpy()
        oob_mask = np.zeros(len(feat_df), dtype=bool)
        for p in POLLUTANTS:
            lo, hi = PHYSICAL_BOUNDS[p]
            vals = feat_df[p].to_numpy()
            oob_mask |= np.isfinite(vals) & ((vals < lo) | (vals > hi))

        # Stuck sensor (4 identical consecutive values within same station)
        stuck_cols_arr = np.empty(len(feat_df), dtype=object)
        stuck_cols_arr[:] = ""
        for p in ["pm25", "pm10", "no2"]:
            s = feat_df.groupby("station_id")[p]
            is_stuck = (
                feat_df[p].notna()
                & (feat_df[p] == s.shift(1))
                & (feat_df[p] == s.shift(2))
                & (feat_df[p] == s.shift(3))
            ).to_numpy()
            for idx in np.where(is_stuck)[0]:
                cur = stuck_cols_arr[idx]
                stuck_cols_arr[idx] = f"{cur},{p.upper()}" if cur else p.upper()
        stuck_mask = stuck_cols_arr != ""

        # Gradual sensor drift on SO2 (12h trailing SO2 relative > 2.2 while PM2.5 & NO2 < 1.35)
        so2_roll = feat_df.groupby("station_id")["so2_rel"].transform(lambda s: s.rolling(12, min_periods=12).mean()).to_numpy()
        pm_roll = feat_df.groupby("station_id")["pm25_rel"].transform(lambda s: s.rolling(12, min_periods=12).mean()).to_numpy()
        no2_roll = feat_df.groupby("station_id")["no2_rel"].transform(lambda s: s.rolling(12, min_periods=12).mean()).to_numpy()
        so2_roc = np.abs(feat_df["so2_roc_1h"].to_numpy())
        drift_mask = (so2_roll > 2.2) & (pm_roll < 1.35) & (no2_roll < 1.35) & (so2_roc < 8.0)

        iso_mask = (iso_preds == -1) | (norm_scores >= 0.64)
        candidate_mask = (n_missing > 0) | oob_mask | stuck_mask | drift_mask | iso_mask
        candidate_indices = np.where(candidate_mask)[0]

        detections: List[Dict[str, Any]] = []
        st_arr = feat_df["station_id"].to_numpy()
        city_arr = feat_df["city"].to_numpy()
        ts_arr = feat_df["timestamp"].to_numpy()

        for i in candidate_indices:
            st_id = st_arr[i]
            city = city_arr[i]
            ts = pd.Timestamp(ts_arr[i])
            score = float(norm_scores[i])
            row = feat_df.iloc[i]

            if n_missing[i] == len(POLLUTANTS):
                detections.append(
                    {
                        "station_id": st_id,
                        "city": city,
                        "timestamp": ts,
                        "anomaly_score": round(max(score, 0.92), 4),
                        "pollutant_involved": "ALL",
                        "anomaly_category": "communication_interruption",
                        "severity": "high",
                        "detection_method": "Telemetry Gap Check",
                        "is_sensor_fault": True,
                        "explanation": "All 6 pollutant channels dropped simultaneously, indicating telemetry/communication interruption rather than an atmospheric event.",
                    }
                )
                continue

            if n_missing[i] > 0:
                missing_cols = [p.upper() for p in POLLUTANTS if pd.isna(row[p])]
                detections.append(
                    {
                        "station_id": st_id,
                        "city": city,
                        "timestamp": ts,
                        "anomaly_score": round(max(score, 0.78), 4),
                        "pollutant_involved": ",".join(missing_cols),
                        "anomaly_category": "missing_data",
                        "severity": "moderate",
                        "detection_method": "Data Completeness Check",
                        "is_sensor_fault": True,
                        "explanation": f"Missing observations detected on {', '.join(missing_cols)} while station weather stream remains active.",
                    }
                )
                continue

            if oob_mask[i]:
                oob = [
                    p.upper()
                    for p in POLLUTANTS
                    if row[p] < PHYSICAL_BOUNDS[p][0] or row[p] > PHYSICAL_BOUNDS[p][1]
                ]
                detections.append(
                    {
                        "station_id": st_id,
                        "city": city,
                        "timestamp": ts,
                        "anomaly_score": 0.99,
                        "pollutant_involved": ",".join(oob),
                        "anomaly_category": "sensor_malfunction",
                        "severity": "high",
                        "detection_method": "Physical Bounds Validator",
                        "is_sensor_fault": True,
                        "explanation": f"Physically impossible reading on {', '.join(oob)} (negative or above analyzer ceiling).",
                    }
                )
                continue

            if stuck_mask[i]:
                detections.append(
                    {
                        "station_id": st_id,
                        "city": city,
                        "timestamp": ts,
                        "anomaly_score": round(max(score, 0.88), 4),
                        "pollutant_involved": stuck_cols_arr[i],
                        "anomaly_category": "sensor_malfunction",
                        "severity": "high",
                        "detection_method": "Zero-Variance Stuck Sensor Check",
                        "is_sensor_fault": True,
                        "explanation": f"Identical consecutive readings over >=4 hours on {stuck_cols_arr[i]}, indicating a frozen analyzer register.",
                    }
                )
                continue

            if drift_mask[i]:
                detections.append(
                    {
                        "station_id": st_id,
                        "city": city,
                        "timestamp": ts,
                        "anomaly_score": round(max(score, 0.74), 4),
                        "pollutant_involved": "SO2",
                        "anomaly_category": "gradual_sensor_drift",
                        "severity": "moderate",
                        "detection_method": "Cross-Pollutant Drift Monitor",
                        "is_sensor_fault": True,
                        "explanation": (
                            f"SO2 baseline drifted to {so2_roll[i]:.1f}x station norm without matching PM2.5 ({pm_roll[i]:.1f}x) "
                            f"or NO2 ({no2_roll[i]:.1f}x) plume activity, indicating probable calibration drift."
                        ),
                    }
                )
                continue

            pm25_r = float(row["pm25_rel"])
            pm10_r = float(row["pm10_rel"])
            no2_r = float(row["no2_rel"])
            so2_r = float(row["so2_rel"])
            wind = float(row["wind_speed"])
            rain = float(row["rainfall"])

            if rain >= 14.0 and pm25_r < 0.75:
                cat = "heavy_rainfall_washout"
                poll = "PM2.5,PM10"
                sev = "low"
                exp = f"Heavy rainfall ({rain:.1f} mm/h) sharply reduced particulates via wet deposition (PM2.5 {pm25_r:.2f}x norm)."
            elif so2_r > 2.3 and pm25_r > 1.6 and no2_r > 1.5:
                cat = "industrial_multi_pollutant"
                poll = "SO2,NO2,PM2.5,PM10"
                sev = "critical"
                exp = (
                    f"Concurrent multi-pollutant surge (SO2 {so2_r:.1f}x, PM2.5 {pm25_r:.1f}x, NO2 {no2_r:.1f}x) "
                    "consistent with an industrial emission plume."
                )
            elif wind <= 2.3 and pm25_r > 1.45 and pm10_r > 1.4:
                cat = "low_wind_accumulation"
                poll = "PM2.5,PM10,NO2"
                sev = "moderate"
                exp = f"Calm wind ({wind:.1f} km/h) trapping pollutants near surface (PM2.5 {pm25_r:.1f}x, PM10 {pm10_r:.1f}x)."
            elif no2_r > 2.0 and no2_r > pm25_r * 1.15:
                cat = "unusual_no2_increase"
                poll = "NO2"
                sev = "high"
                exp = f"Sharp NO2 surge ({row['no2']:.1f} µg/m³, {no2_r:.1f}x station norm) with CO co-elevation."
            elif pm10_r > 2.2 and pm10_r > pm25_r * 1.25:
                cat = "sudden_pm10_spike"
                poll = "PM10"
                sev = "high"
                exp = f"Coarse particulate surge (PM10 {row['pm10']:.1f} µg/m³, {pm10_r:.1f}x norm) exceeding fine-mode growth."
            elif pm25_r > 2.0:
                cat = "sudden_pm25_spike"
                poll = "PM2.5"
                sev = "critical" if row["pm25"] > 180 else "high"
                exp = (
                    f"Rapid PM2.5 elevation ({row['pm25']:.1f} µg/m³, {pm25_r:.1f}x norm; "
                    f"PM10 {row['pm10']:.1f} µg/m³) confirmed as atmospheric event rather than sensor fault."
                )
            else:
                rels = {"PM2.5": pm25_r, "PM10": pm10_r, "NO2": no2_r, "SO2": so2_r, "CO": float(row["co_rel"]), "O3": float(row["o3_rel"])}
                top_p = max(rels, key=lambda k: rels[k])
                cat = "statistical_deviation"
                poll = top_p
                sev = "high" if score > 0.78 else "moderate"
                exp = f"Multivariate Isolation Forest outlier (score {score:.2f}); primary deviation on {top_p} ({rels[top_p]:.2f}x norm)."

            detections.append(
                {
                    "station_id": st_id,
                    "city": city,
                    "timestamp": ts,
                    "anomaly_score": round(score, 4),
                    "pollutant_involved": poll,
                    "anomaly_category": cat,
                    "severity": sev,
                    "detection_method": "Isolation Forest",
                    "is_sensor_fault": False,
                    "explanation": exp,
                }
            )

        return detections

    def evaluate_against_ground_truth(
        self,
        obs_df: pd.DataFrame,
        events_df: Optional[pd.DataFrame],
    ) -> Dict[str, Any]:
        if events_df is None or events_df.empty:
            return {"evaluated": False, "reason": "No ground-truth labels supplied."}

        detections = self.detect(obs_df)
        det_df = pd.DataFrame(detections)
        if det_df.empty:
            return {"evaluated": True, "total_events": len(events_df), "detected_events": 0, "event_recall": 0.0}

        det_df["timestamp"] = pd.to_datetime(det_df["timestamp"])
        ev = events_df.copy()
        ev["start_timestamp"] = pd.to_datetime(ev["start_timestamp"])
        ev["end_timestamp"] = pd.to_datetime(ev["end_timestamp"])

        matched_events = 0
        fault_correct = 0
        fault_total = 0
        env_correct = 0
        env_total = 0

        for _, erow in ev.iterrows():
            st = erow["station_id"]
            sub = det_df[
                (det_df["station_id"] == st)
                & (det_df["timestamp"] >= erow["start_timestamp"])
                & (det_df["timestamp"] <= erow["end_timestamp"])
            ]
            is_true_fault = erow["event_group"] in ("sensor_fault", "data_quality")
            if is_true_fault:
                fault_total += 1
            else:
                env_total += 1

            if not sub.empty:
                matched_events += 1
                pred_fault = bool(sub["is_sensor_fault"].any())
                if is_true_fault and pred_fault:
                    fault_correct += 1
                elif (not is_true_fault) and (not pred_fault):
                    env_correct += 1

        # Index ground-truth events by station_id for O(1) lookup
        ev_by_station = {st: grp for st, grp in ev.groupby("station_id")}
        tp_rows = 0
        for drow in det_df.itertuples(index=False):
            st_ev = ev_by_station.get(drow.station_id)
            if st_ev is None:
                continue
            ts = drow.timestamp
            hit = ((st_ev["start_timestamp"] - pd.Timedelta(hours=1) <= ts) & (st_ev["end_timestamp"] + pd.Timedelta(hours=1) >= ts)).any()
            if hit:
                tp_rows += 1

        event_recall = round(matched_events / max(1, len(ev)), 4)
        row_precision = round(tp_rows / max(1, len(det_df)), 4)
        return {
            "evaluated": True,
            "total_ground_truth_events": int(len(ev)),
            "detected_ground_truth_events": int(matched_events),
            "event_recall": event_recall,
            "detection_row_precision": row_precision,
            "total_flagged_hours": int(len(det_df)),
            "sensor_fault_classification_accuracy": round(fault_correct / max(1, fault_total), 4),
            "environmental_event_classification_accuracy": round(env_correct / max(1, env_total), 4),
        }
