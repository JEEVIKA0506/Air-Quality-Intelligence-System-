import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import joblib
import numpy as np
import pandas as pd
import shap

from app.config import settings
from app.ml.forecaster import HORIZONS
from app.preprocessing.pipeline import POLLUTANTS, PreprocessingArtifact


HUMAN_FEATURE_LABELS = {
    "cur_pm25": "Current PM2.5",
    "cur_pm10": "Current PM10",
    "cur_no2": "Current NO2",
    "cur_so2": "Current SO2",
    "cur_co": "Current CO",
    "cur_o3": "Current O3",
    "cur_temperature": "Temperature (°C)",
    "cur_humidity": "Humidity (%)",
    "cur_pressure": "Pressure (hPa)",
    "cur_wind_speed": "Wind Speed (km/h)",
    "cur_wind_direction": "Wind Direction (°)",
    "cur_rainfall": "Rainfall (mm)",
    "hour_of_day": "Hour of Day",
    "hour_sin": "Diurnal Cycle (sin)",
    "hour_cos": "Diurnal Cycle (cos)",
    "day_of_week": "Day of Week",
    "is_weekend": "Weekend Flag",
    "month": "Month",
    "season_idx": "Season",
    "city_idx": "City Profile",
    "station_idx": "Station ID",
    "zone_idx": "Station Zone Type",
}


def _prettify_feature(name: str) -> str:
    if name in HUMAN_FEATURE_LABELS:
        return HUMAN_FEATURE_LABELS[name]
    return name.replace("_", " ").upper()


def compute_and_save_global_shap(
    processed_parquet_path: Optional[Path] = None,
    artifacts_dir: Optional[Path] = None,
    sample_size: int = 350,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Computes genuine TreeExplainer global SHAP feature importances on held-out test samples
    for all pollutants and horizons across XGBoost models.
    """
    art_dir = artifacts_dir or settings.artifacts_dir
    models_dir = art_dir / "models"
    proc_path = processed_parquet_path or (settings.datasets_processed_dir / "processed_features.parquet")

    prep_artifact: PreprocessingArtifact = joblib.load(art_dir / "preprocessing_artifact.joblib")
    with open(art_dir / "evaluation_metrics.json", "r", encoding="utf-8") as f:
        eval_meta = json.load(f)

    df = pd.read_parquet(proc_path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    val_cutoff = pd.Timestamp(eval_meta["val_cutoff"])
    test_df = df[df["timestamp"] > val_cutoff]
    if len(test_df) > sample_size:
        test_sample = test_df.sample(n=sample_size, random_state=seed)
    else:
        test_sample = test_df

    X_sample = test_sample[prep_artifact.feature_columns].to_numpy(dtype=np.float32)

    global_shap: Dict[str, List[Dict[str, Any]]] = {}
    for p in POLLUTANTS:
        for h in HORIZONS:
            model_path = models_dir / f"xgb_{p}_{h}h.joblib"
            if not model_path.exists():
                continue
            model = joblib.load(model_path)
            explainer = shap.TreeExplainer(model)
            sv = explainer.shap_values(X_sample)
            mean_abs = np.mean(np.abs(sv), axis=0)

            ranked = sorted(
                zip(prep_artifact.feature_columns, mean_abs),
                key=lambda x: x[1],
                reverse=True,
            )[:15]
            global_shap[f"xgboost_{p}_{h}h"] = [
                {
                    "feature": feat,
                    "label": _prettify_feature(feat),
                    "mean_abs_shap": round(float(val), 4),
                }
                for feat, val in ranked
            ]

    out = {
        "sample_size": int(len(X_sample)),
        "global_importance": global_shap,
    }
    with open(art_dir / "shap_global.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    return out


class ShapExplainerService:
    """Computes genuine individual-prediction SHAP explanations using TreeExplainer."""

    def __init__(self, artifacts_dir: Optional[Path] = None):
        self.artifacts_dir = artifacts_dir or settings.artifacts_dir
        with open(self.artifacts_dir / "shap_global.json", "r", encoding="utf-8") as f:
            self.global_data = json.load(f)
        self._explainers: Dict[str, shap.TreeExplainer] = {}

    def get_global_importance(self, model_name: str, pollutant: str, horizon: int) -> List[Dict[str, Any]]:
        key = f"xgboost_{pollutant}_{horizon}h"
        return self.global_data.get("global_importance", {}).get(key, [])

    def explain_instance(
        self,
        model: Any,
        model_key: str,
        feature_df: pd.DataFrame,
        top_k: int = 12,
    ) -> Dict[str, Any]:
        if model_key not in self._explainers:
            self._explainers[model_key] = shap.TreeExplainer(model)
        explainer = self._explainers[model_key]

        X = feature_df.to_numpy(dtype=np.float32)
        shap_vals = explainer.shap_values(X)[0]
        expected_val = explainer.expected_value
        if isinstance(expected_val, (list, np.ndarray)):
            base_val = float(np.asarray(expected_val).ravel()[0])
        else:
            base_val = float(expected_val)

        pred_val = float(max(0.0, model.predict(X)[0]))

        contributions = []
        for col, sv, fv in zip(feature_df.columns, shap_vals, X[0]):
            contributions.append(
                {
                    "feature": col,
                    "label": _prettify_feature(col),
                    "feature_value": round(float(fv), 3),
                    "shap_value": round(float(sv), 4),
                    "direction": "increase" if sv >= 0 else "decrease",
                }
            )

        contributions.sort(key=lambda d: abs(d["shap_value"]), reverse=True)
        top_contribs = contributions[:top_k]

        increasing = [c for c in top_contribs if c["shap_value"] > 0][:3]
        decreasing = [c for c in top_contribs if c["shap_value"] < 0][:3]

        return {
            "base_value": round(base_val, 3),
            "predicted_value": round(pred_val, 3),
            "top_contributions": top_contribs,
            "increasing_factors": increasing,
            "decreasing_factors": decreasing,
        }
