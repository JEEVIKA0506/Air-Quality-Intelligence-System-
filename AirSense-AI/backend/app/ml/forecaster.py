import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from xgboost import XGBRegressor

from app.config import settings
from app.preprocessing.pipeline import (
    POLLUTANTS,
    PreprocessingArtifact,
    build_causal_features,
    chronological_split,
    save_preprocessing_artifact,
    validate_and_align_station_df,
)

HORIZONS = [1, 6, 12, 24]


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred))
    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": round(r2, 4),
    }


def train_all_forecasting_models(
    raw_df: pd.DataFrame,
    artifacts_dir: Optional[Path] = None,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Cleans raw observations, builds strictly causal features, splits chronologically
    (70% train / 15% val / 15% test), trains direct XGBoost and LightGBM regressors
    for all 6 pollutants x 4 horizons (1h, 6h, 12h, 24h), compares against a persistence
    baseline on the held-out test set, computes empirical residual intervals from validation,
    and saves all model artifacts + metrics.
    """
    art_dir = artifacts_dir or settings.artifacts_dir
    models_dir = art_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    cleaned_df, prep_stats = validate_and_align_station_df(raw_df)
    _, _, _, train_cutoff, val_cutoff = chronological_split(cleaned_df)
    featured_df, prep_artifact = build_causal_features(
        cleaned_df,
        fit_medians=True,
        train_cutoff=train_cutoff,
    )

    # Save processed dataset for inspection/reproducibility
    proc_dir = settings.datasets_processed_dir
    proc_dir.mkdir(parents=True, exist_ok=True)
    featured_df.to_parquet(proc_dir / "processed_features.parquet", index=False)

    feature_cols = prep_artifact.feature_columns
    save_preprocessing_artifact(prep_artifact, art_dir / "preprocessing_artifact.joblib")

    # Sort once by station & timestamp so shift(-h) aligns per station
    featured_df = featured_df.sort_values(["station_id", "timestamp"]).reset_index(drop=True)

    metrics_records: List[Dict[str, Any]] = []
    residual_quantiles: Dict[str, Dict[str, float]] = {}
    sample_test_series: Dict[str, List[Dict[str, Any]]] = {}

    for pollutant in POLLUTANTS:
        for h in HORIZONS:
            target_col = f"_target_{pollutant}_{h}h"
            featured_df[target_col] = featured_df.groupby("station_id")[pollutant].shift(-h)

            # Exclude rows where target is missing or marked as sensor/comm fault
            valid_target = featured_df[target_col].notna() & (featured_df[target_col] >= 0)
            if "data_quality_flag" in featured_df.columns:
                # Only train/eval on valid ground targets (keep realistic weather/spikes, exclude sensor faults)
                valid_target &= ~featured_df["data_quality_flag"].isin(
                    ["SENSOR_FAULT", "OUT_OF_RANGE_FAULT", "COMM_INTERRUPTION"]
                )

            sub = featured_df[valid_target].copy()
            train_sub = sub[sub["timestamp"] <= train_cutoff]
            val_sub = sub[(sub["timestamp"] > train_cutoff) & (sub["timestamp"] <= val_cutoff)]
            test_sub = sub[sub["timestamp"] > val_cutoff]

            X_train = train_sub[feature_cols].to_numpy(dtype=np.float32)
            y_train = train_sub[target_col].to_numpy(dtype=np.float32)
            X_val = val_sub[feature_cols].to_numpy(dtype=np.float32)
            y_val = val_sub[target_col].to_numpy(dtype=np.float32)
            X_test = test_sub[feature_cols].to_numpy(dtype=np.float32)
            y_test = test_sub[target_col].to_numpy(dtype=np.float32)

            # Persistence baseline: y_hat(t+h) = current imputed observation y(t)
            persist_test = test_sub[f"cur_{pollutant}"].to_numpy(dtype=np.float32)
            persist_metrics = _compute_metrics(y_test, persist_test)
            metrics_records.append(
                {
                    "pollutant": pollutant,
                    "horizon": h,
                    "model": "persistence",
                    "split": "test",
                    "n_train": int(len(train_sub)),
                    "n_test": int(len(test_sub)),
                    **persist_metrics,
                }
            )

            # XGBoost
            xgb = XGBRegressor(
                n_estimators=160,
                max_depth=5,
                learning_rate=0.07,
                subsample=0.85,
                colsample_bytree=0.85,
                random_state=seed,
                n_jobs=-1,
                early_stopping_rounds=15,
                eval_metric="rmse",
            )
            xgb.fit(
                X_train,
                y_train,
                eval_set=[(X_val, y_val)],
                verbose=False,
            )
            xgb_val_pred = np.clip(xgb.predict(X_val), 0.0, None)
            xgb_test_pred = np.clip(xgb.predict(X_test), 0.0, None)
            xgb_metrics = _compute_metrics(y_test, xgb_test_pred)
            metrics_records.append(
                {
                    "pollutant": pollutant,
                    "horizon": h,
                    "model": "xgboost",
                    "split": "test",
                    "n_train": int(len(train_sub)),
                    "n_test": int(len(test_sub)),
                    **xgb_metrics,
                }
            )
            joblib.dump(xgb, models_dir / f"xgb_{pollutant}_{h}h.joblib")

            xgb_res = y_val - xgb_val_pred
            residual_quantiles[f"xgboost_{pollutant}_{h}h"] = {
                "q05": round(float(np.quantile(xgb_res, 0.05)), 4),
                "q95": round(float(np.quantile(xgb_res, 0.95)), 4),
                "std": round(float(np.std(xgb_res)), 4),
            }

            # LightGBM
            lgb = LGBMRegressor(
                n_estimators=160,
                max_depth=6,
                num_leaves=31,
                learning_rate=0.07,
                subsample=0.85,
                colsample_bytree=0.85,
                random_state=seed,
                n_jobs=-1,
                verbose=-1,
            )
            lgb.fit(
                X_train,
                y_train,
                eval_set=[(X_val, y_val)],
            )
            lgb_val_pred = np.clip(lgb.predict(X_val), 0.0, None)
            lgb_test_pred = np.clip(lgb.predict(X_test), 0.0, None)
            lgb_metrics = _compute_metrics(y_test, lgb_test_pred)
            metrics_records.append(
                {
                    "pollutant": pollutant,
                    "horizon": h,
                    "model": "lightgbm",
                    "split": "test",
                    "n_train": int(len(train_sub)),
                    "n_test": int(len(test_sub)),
                    **lgb_metrics,
                }
            )
            joblib.dump(lgb, models_dir / f"lgb_{pollutant}_{h}h.joblib")

            lgb_res = y_val - lgb_val_pred
            residual_quantiles[f"lightgbm_{pollutant}_{h}h"] = {
                "q05": round(float(np.quantile(lgb_res, 0.05)), 4),
                "q95": round(float(np.quantile(lgb_res, 0.95)), 4),
                "std": round(float(np.std(lgb_res)), 4),
            }

            # Save actual vs predicted sample on test set for a representative station (DEL-01 & BLR-02)
            if h in (1, 6, 24) and pollutant in ("pm25", "pm10", "no2"):
                sample_mask = test_sub["station_id"] == "DEL-01"
                sample_df = test_sub[sample_mask].tail(72).copy()
                if not sample_df.empty:
                    s_x = sample_df[feature_cols].to_numpy(dtype=np.float32)
                    s_xgb = np.clip(xgb.predict(s_x), 0.0, None)
                    s_lgb = np.clip(lgb.predict(s_x), 0.0, None)
                    s_per = sample_df[f"cur_{pollutant}"].to_numpy(dtype=np.float32)
                    key = f"{pollutant}_{h}h"
                    sample_test_series[key] = [
                        {
                            "timestamp": pd.Timestamp(ts).isoformat(),
                            "actual": round(float(act), 2),
                            "xgboost": round(float(px), 2),
                            "lightgbm": round(float(pl), 2),
                            "persistence": round(float(pp), 2),
                        }
                        for ts, act, px, pl, pp in zip(
                            sample_df["timestamp"],
                            sample_df[target_col],
                            s_xgb,
                            s_lgb,
                            s_per,
                        )
                    ]

            featured_df.drop(columns=[target_col], inplace=True)

    summary = {
        "train_cutoff": train_cutoff.isoformat(),
        "val_cutoff": val_cutoff.isoformat(),
        "preprocessing_stats": prep_stats,
        "feature_count": len(feature_cols),
        "metrics": metrics_records,
        "residual_quantiles": residual_quantiles,
        "sample_test_series": sample_test_series,
        "disclaimer": (
            "All metrics are evaluated on chronological held-out synthetic test observations "
            "and do not demonstrate real-world forecasting accuracy."
        ),
    }
    with open(art_dir / "evaluation_metrics.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


class ForecastEngine:
    """Loads saved XGBoost & LightGBM models lazily (cached in memory) and runs multi-horizon inference."""

    def __init__(self, artifacts_dir: Optional[Path] = None):
        self.artifacts_dir = artifacts_dir or settings.artifacts_dir
        self.models_dir = self.artifacts_dir / "models"
        self.prep_artifact: PreprocessingArtifact = joblib.load(
            self.artifacts_dir / "preprocessing_artifact.joblib"
        )
        with open(self.artifacts_dir / "evaluation_metrics.json", "r", encoding="utf-8") as f:
            self.eval_meta: Dict[str, Any] = json.load(f)

        self._model_cache: Dict[Tuple[str, str, int], Any] = {}
        self.models = self

    def get(self, key: Tuple[str, str, int]) -> Any:
        if key in self._model_cache:
            return self._model_cache[key]
        model_name, p, h = key
        prefix = "xgb" if model_name == "xgboost" else "lgb"
        path = self.models_dir / f"{prefix}_{p}_{h}h.joblib"
        if not path.exists():
            return None
        model = joblib.load(path)
        try:
            model.set_params(n_jobs=1)
        except Exception:
            pass
        self._model_cache[key] = model
        return model

    def build_latest_feature_row(self, station_history_df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
        cleaned, _ = validate_and_align_station_df(station_history_df)
        featured, _ = build_causal_features(cleaned, artifact=self.prep_artifact, fit_medians=False)
        featured = featured.sort_values("timestamp")
        latest_row = featured.tail(1)
        X = latest_row[self.prep_artifact.feature_columns]
        return latest_row, X

    def predict_station(
        self,
        station_history_df: pd.DataFrame,
        model_name: str = "xgboost",
        horizons: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        if model_name not in ("xgboost", "lightgbm"):
            model_name = "xgboost"

        target_horizons = list(horizons) if horizons else HORIZONS
        latest_row, X = self.build_latest_feature_row(station_history_df)
        base_ts = pd.Timestamp(latest_row["timestamp"].iloc[0])
        X_arr = X.to_numpy(dtype=np.float32)

        horizons_out: Dict[int, Dict[str, Dict[str, float]]] = {}
        flat_for_aqi: Dict[int, Dict[str, float]] = {}

        quantiles = self.eval_meta.get("residual_quantiles", {})

        for h in target_horizons:
            horizons_out[h] = {}
            flat_for_aqi[h] = {}
            for p in POLLUTANTS:
                model = self.get((model_name, p, h))
                if model is None:
                    continue
                pred = float(max(0.0, model.predict(X_arr)[0]))
                q_info = quantiles.get(f"{model_name}_{p}_{h}h", {"q05": -10.0, "q95": 10.0})
                lower = float(max(0.0, pred + q_info["q05"]))
                upper = float(max(pred, pred + q_info["q95"]))
                decimals = 3 if p == "co" else 2
                horizons_out[h][p] = {
                    "predicted": round(pred, decimals),
                    "lower_90": round(lower, decimals),
                    "upper_90": round(upper, decimals),
                    "current": round(float(latest_row[f"cur_{p}"].iloc[0]), decimals),
                }
                flat_for_aqi[h][p] = pred

        return {
            "base_timestamp": base_ts,
            "model_used": model_name,
            "horizons": horizons_out,
            "flat_for_aqi": flat_for_aqi,
            "feature_df": X,
        }
