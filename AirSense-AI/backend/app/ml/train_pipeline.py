import time
from pathlib import Path
import logging
import pandas as pd

from app.config import settings
from app.ml.anomaly_detector import AnomalyDetectorEngine
from app.ml.explainer import compute_and_save_global_shap
from app.ml.forecaster import train_all_forecasting_models
from app.preprocessing.pipeline import chronological_split
from app.simulation.generator import generate_full_synthetic_dataset

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def run_full_training_pipeline(force_regenerate: bool = False) -> dict:
    """
    Executes the complete offline pilot pipeline:
    1. Synthetic Data Generation (5 cities, 15 stations, >=12 months hourly)
    2. Preprocessing, feature engineering, chronological train/val/test split
    3. XGBoost, LightGBM, and Persistence forecasting training & test evaluation
    4. Isolation Forest + Fault Diagnostics training & ground-truth evaluation
    5. Global SHAP TreeExplainer importance calculation
    """
    t0 = time.perf_counter()
    obs_path = settings.datasets_synthetic_dir / "synthetic_observations.parquet"
    events_path = settings.datasets_synthetic_dir / "synthetic_events.parquet"

    if force_regenerate or not obs_path.exists() or not events_path.exists():
        logger.info("Generating 12+ months of synthetic environmental data across 5 Indian cities...")
        dataset = generate_full_synthetic_dataset(
            months=settings.simulation_months,
            seed=settings.simulation_seed,
            save_files=True,
        )
        obs_df = dataset.observations
        events_df = dataset.events
    else:
        logger.info("Loading existing synthetic dataset from %s", obs_path)
        obs_df = pd.read_parquet(obs_path)
        events_df = pd.read_parquet(events_path)

    logger.info("Observations shape: %s | Ground truth events: %d", obs_df.shape, len(events_df))

    logger.info("Training XGBoost & LightGBM multi-horizon forecasting models (1h, 6h, 12h, 24h)...")
    forecast_summary = train_all_forecasting_models(
        raw_df=obs_df,
        artifacts_dir=settings.artifacts_dir,
        seed=settings.simulation_seed,
    )

    train_cutoff = pd.Timestamp(forecast_summary["train_cutoff"])
    logger.info("Training Isolation Forest anomaly detector & evaluating against synthetic event labels...")
    _, anomaly_eval = AnomalyDetectorEngine.train(
        raw_df=obs_df,
        train_cutoff=train_cutoff,
        events_df=events_df,
        artifacts_dir=settings.artifacts_dir,
        seed=settings.simulation_seed,
    )

    logger.info("Computing global SHAP feature importance using TreeExplainer...")
    shap_summary = compute_and_save_global_shap(
        artifacts_dir=settings.artifacts_dir,
        sample_size=300,
        seed=settings.simulation_seed,
    )

    elapsed = round(time.perf_counter() - t0, 2)
    logger.info("Offline pipeline complete in %.2fs", elapsed)
    return {
        "elapsed_seconds": elapsed,
        "observations_count": int(len(obs_df)),
        "events_count": int(len(events_df)),
        "forecast_models_trained": 48,
        "anomaly_eval": anomaly_eval,
        "shap_keys": len(shap_summary.get("global_importance", {})),
    }


if __name__ == "__main__":
    result = run_full_training_pipeline(force_regenerate=True)
    print(result)
