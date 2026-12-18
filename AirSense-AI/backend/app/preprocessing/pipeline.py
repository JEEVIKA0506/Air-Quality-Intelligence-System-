from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import joblib
import numpy as np
import pandas as pd

from app.config import settings
from app.simulation.station_catalog import CITY_PROFILES, STATION_MAP


POLLUTANTS = ["pm25", "pm10", "no2", "so2", "co", "o3"]
WEATHER_VARS = ["temperature", "humidity", "pressure", "wind_speed", "wind_direction", "rainfall"]

PHYSICAL_BOUNDS: Dict[str, Tuple[float, float]] = {
    "pm25": (0.0, 999.0),
    "pm10": (0.0, 1200.0),
    "no2": (0.0, 800.0),
    "so2": (0.0, 1600.0),
    "co": (0.0, 50.0),
    "o3": (0.0, 600.0),
    "temperature": (-5.0, 55.0),
    "humidity": (0.0, 100.0),
    "pressure": (850.0, 1060.0),
    "wind_speed": (0.0, 150.0),
    "wind_direction": (0.0, 360.0),
    "rainfall": (0.0, 200.0),
}

CITIES_ORDER = sorted(CITY_PROFILES.keys())
STATIONS_ORDER = sorted(STATION_MAP.keys())
ZONES_ORDER = ["industrial", "urban_traffic", "residential_background"]


def _month_to_season_idx(month: int) -> int:
    # 0: Winter (Dec-Feb), 1: Summer (Mar-May), 2: Monsoon (Jun-Sep), 3: Post-Monsoon (Oct-Nov)
    if month in (12, 1, 2):
        return 0
    if month in (3, 4, 5):
        return 1
    if month in (6, 7, 8, 9):
        return 2
    return 3


@dataclass
class PreprocessingArtifact:
    feature_columns: List[str]
    station_medians: Dict[str, Dict[str, float]] = field(default_factory=dict)
    global_medians: Dict[str, float] = field(default_factory=dict)
    city_map: Dict[str, int] = field(default_factory=lambda: {c: i for i, c in enumerate(CITIES_ORDER)})
    station_map: Dict[str, int] = field(default_factory=lambda: {s: i for i, s in enumerate(STATIONS_ORDER)})
    zone_map: Dict[str, int] = field(default_factory=lambda: {z: i for i, z in enumerate(ZONES_ORDER)})


def validate_and_align_station_df(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """
    Cleans raw observations for one or more stations:
    - removes duplicate (station_id, timestamp)
    - validates physical bounds and flags invalid values
    - aligns onto continuous hourly timestamps per station
    - identifies missing values and causal outliers
    """
    if df.empty:
        return df.copy(), {"duplicates_removed": 0, "out_of_bounds_flagged": 0, "missing_cells": 0, "gaps_filled": 0}

    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"])
    before_len = len(work)
    work = work.sort_values(["station_id", "timestamp"]).drop_duplicates(subset=["station_id", "timestamp"], keep="last")
    duplicates_removed = before_len - len(work)

    out_of_bounds_count = 0
    aligned_parts: List[pd.DataFrame] = []
    gaps_added = 0

    for st_id, grp in work.groupby("station_id", sort=True):
        grp = grp.sort_values("timestamp").set_index("timestamp")
        full_idx = pd.date_range(start=grp.index.min(), end=grp.index.max(), freq="1h")
        gaps_added += max(0, len(full_idx) - len(grp))
        reindexed = grp.reindex(full_idx)
        reindexed.index.name = "timestamp"
        reindexed["station_id"] = st_id
        meta = STATION_MAP.get(st_id)
        if meta is not None:
            reindexed["city"] = reindexed["city"].fillna(meta.city)
            reindexed["latitude"] = reindexed["latitude"].fillna(meta.latitude)
            reindexed["longitude"] = reindexed["longitude"].fillna(meta.longitude)
        reindexed["data_source"] = reindexed["data_source"].fillna("SYNTHETIC")
        reindexed["data_quality_flag"] = reindexed["data_quality_flag"].fillna("TIMESTAMP_GAP")
        reindexed = reindexed.reset_index()

        # Unit / physical bound validation
        for col, (lo, hi) in PHYSICAL_BOUNDS.items():
            if col not in reindexed.columns:
                continue
            vals = reindexed[col]
            invalid_mask = vals.notna() & ((vals < lo) | (vals > hi))
            if invalid_mask.any():
                out_of_bounds_count += int(invalid_mask.sum())
                reindexed.loc[invalid_mask, col] = np.nan
                reindexed.loc[invalid_mask, "data_quality_flag"] = "OUT_OF_RANGE_FAULT"

        # Stuck-sensor detection (4+ identical consecutive non-null readings on pm25/pm10/no2)
        for col in ["pm25", "pm10", "no2"]:
            if col in reindexed.columns:
                s = reindexed[col]
                stuck = s.notna() & (s == s.shift(1)) & (s == s.shift(2)) & (s == s.shift(3))
                if stuck.any():
                    reindexed.loc[stuck, "data_quality_flag"] = np.where(
                        reindexed.loc[stuck, "data_quality_flag"] == "VALID",
                        "STUCK_SENSOR_SUSPECT",
                        reindexed.loc[stuck, "data_quality_flag"],
                    )

        # Causal outlier flag (strictly past/current 24h rolling window)
        pm25_roll_mean = reindexed["pm25"].rolling(window=24, min_periods=6).mean()
        pm25_roll_std = reindexed["pm25"].rolling(window=24, min_periods=6).std().fillna(10.0).clip(lower=5.0)
        reindexed["is_outlier_pm25"] = (
            reindexed["pm25"].notna() & ((reindexed["pm25"] - pm25_roll_mean).abs() > 3.5 * pm25_roll_std)
        ).astype(int)

        reindexed["missing_pollutant_count"] = reindexed[POLLUTANTS].isna().sum(axis=1)
        aligned_parts.append(reindexed)

    cleaned = pd.concat(aligned_parts, ignore_index=True)
    missing_cells = int(cleaned[POLLUTANTS + WEATHER_VARS].isna().sum().sum())
    stats = {
        "duplicates_removed": int(duplicates_removed),
        "out_of_bounds_flagged": int(out_of_bounds_count),
        "missing_cells": missing_cells,
        "gaps_filled": int(gaps_added),
    }
    return cleaned, stats


def build_causal_features(
    cleaned_df: pd.DataFrame,
    artifact: Optional[PreprocessingArtifact] = None,
    fit_medians: bool = False,
    train_cutoff: Optional[pd.Timestamp] = None,
) -> Tuple[pd.DataFrame, PreprocessingArtifact]:
    """
    Engineers causal lag, rolling, rate-of-change, weather, and calendar features.
    Strictly avoids future data leakage (never uses bfill or centered windows).
    """
    if cleaned_df.empty:
        return cleaned_df.copy(), artifact or PreprocessingArtifact(feature_columns=[])

    df = cleaned_df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values(["station_id", "timestamp"]).reset_index(drop=True)

    if artifact is None:
        artifact = PreprocessingArtifact(feature_columns=[])

    if fit_medians:
        ref = df if train_cutoff is None else df[df["timestamp"] <= train_cutoff]
        artifact.global_medians = {c: float(ref[c].median()) for c in POLLUTANTS + WEATHER_VARS}
        artifact.station_medians = {}
        for st_id, grp in ref.groupby("station_id"):
            artifact.station_medians[st_id] = {
                c: float(grp[c].median()) if grp[c].notna().any() else artifact.global_medians[c]
                for c in POLLUTANTS + WEATHER_VARS
            }

    # Causal imputation for feature matrix construction (forward fill up to 6h, then train station median)
    # Keep raw pollutant columns untouched under `raw_<col>` or use separate imputed feature columns
    feat_parts: List[pd.DataFrame] = []
    for st_id, grp in df.groupby("station_id", sort=False):
        g = grp.copy()
        st_meds = artifact.station_medians.get(st_id, artifact.global_medians)

        for col in POLLUTANTS + WEATHER_VARS:
            # Causal forward fill only (never backward fill!)
            imputed = g[col].ffill(limit=6).fillna(st_meds.get(col, 0.0))
            g[f"cur_{col}"] = imputed

        # Lag features (strictly past)
        for p in POLLUTANTS:
            s = g[f"cur_{p}"]
            for lag in (1, 3, 6, 12, 24):
                g[f"{p}_lag_{lag}"] = s.shift(lag).fillna(s)
            # Rolling stats (causal)
            g[f"{p}_roll_mean_6h"] = s.rolling(6, min_periods=1).mean()
            g[f"{p}_roll_mean_24h"] = s.rolling(24, min_periods=1).mean()
            g[f"{p}_roll_std_24h"] = s.rolling(24, min_periods=1).std().fillna(0.0)
            # Rate of change (causal)
            g[f"{p}_roc_1h"] = s - s.shift(1).fillna(s)
            g[f"{p}_roc_3h"] = s - s.shift(3).fillna(s)

        for w in ["temperature", "humidity", "wind_speed", "rainfall"]:
            ws = g[f"cur_{w}"]
            g[f"{w}_lag_1"] = ws.shift(1).fillna(ws)
            g[f"{w}_lag_6"] = ws.shift(6).fillna(ws)
            g[f"{w}_roll_mean_6h"] = ws.rolling(6, min_periods=1).mean()

        # Calendar / cyclical time features
        ts = g["timestamp"]
        hour = ts.dt.hour
        dow = ts.dt.dayofweek
        month = ts.dt.month
        g["hour_of_day"] = hour
        g["hour_sin"] = np.sin(2 * np.pi * hour / 24.0)
        g["hour_cos"] = np.cos(2 * np.pi * hour / 24.0)
        g["day_of_week"] = dow
        g["is_weekend"] = (dow >= 5).astype(int)
        g["month"] = month
        g["season_idx"] = month.map(_month_to_season_idx)

        # Static station encodings
        meta = STATION_MAP.get(st_id)
        g["city_idx"] = artifact.city_map.get(g["city"].iloc[0], 0)
        g["station_idx"] = artifact.station_map.get(st_id, 0)
        zone = meta.zone_type if meta else "urban_traffic"
        g["zone_idx"] = artifact.zone_map.get(zone, 1)

        feat_parts.append(g)

    featured = pd.concat(feat_parts, ignore_index=True)

    if not artifact.feature_columns:
        exclude = set(
            [
                "station_id",
                "city",
                "latitude",
                "longitude",
                "timestamp",
                "data_source",
                "data_quality_flag",
                "is_outlier_pm25",
                "missing_pollutant_count",
            ]
            + POLLUTANTS
            + WEATHER_VARS
        )
        artifact.feature_columns = [c for c in featured.columns if c not in exclude]

    return featured, artifact


def chronological_split(
    df: pd.DataFrame,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Timestamp, pd.Timestamp]:
    """
    Splits dataset strictly chronologically across unique sorted timestamps.
    """
    unique_ts = np.sort(df["timestamp"].unique())
    n_ts = len(unique_ts)
    train_end_idx = int(n_ts * train_frac)
    val_end_idx = int(n_ts * (train_frac + val_frac))

    train_cutoff = pd.Timestamp(unique_ts[max(0, train_end_idx - 1)])
    val_cutoff = pd.Timestamp(unique_ts[max(0, val_end_idx - 1)])

    train_df = df[df["timestamp"] <= train_cutoff].copy()
    val_df = df[(df["timestamp"] > train_cutoff) & (df["timestamp"] <= val_cutoff)].copy()
    test_df = df[df["timestamp"] > val_cutoff].copy()
    return train_df, val_df, test_df, train_cutoff, val_cutoff


def save_preprocessing_artifact(artifact: PreprocessingArtifact, path: Optional[Path] = None) -> Path:
    target = path or (settings.artifacts_dir / "preprocessing_artifact.joblib")
    target.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, target)
    return target


def load_preprocessing_artifact(path: Optional[Path] = None) -> PreprocessingArtifact:
    target = path or (settings.artifacts_dir / "preprocessing_artifact.joblib")
    return joblib.load(target)
