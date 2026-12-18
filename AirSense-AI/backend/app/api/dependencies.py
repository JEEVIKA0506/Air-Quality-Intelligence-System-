import json
import logging
from pathlib import Path
from typing import Optional

from app.config import settings
from app.database.connection import SessionLocal, init_db
from app.ml.anomaly_detector import AnomalyDetectorEngine
from app.ml.explainer import ShapExplainerService
from app.ml.forecaster import ForecastEngine
from app.ml.train_pipeline import run_full_training_pipeline
from app.services.bootstrap import seed_database_from_synthetic_files
from app.simulation.controller import SimulationController

logger = logging.getLogger(__name__)


class AppRuntimeState:
    def __init__(self):
        self.forecast_engine: Optional[ForecastEngine] = None
        self.anomaly_engine: Optional[AnomalyDetectorEngine] = None
        self.shap_service: Optional[ShapExplainerService] = None
        self.sim_controller: Optional[SimulationController] = None
        self.eval_metrics: dict = {}
        self.anomaly_eval: dict = {}
        self.initialized: bool = False

    def initialize(self, force_retrain: bool = False) -> None:
        if self.initialized and not force_retrain:
            return

        init_db()
        art_dir = settings.artifacts_dir
        required_artifacts = [
            art_dir / "preprocessing_artifact.joblib",
            art_dir / "evaluation_metrics.json",
            art_dir / "anomaly_detector.joblib",
            art_dir / "shap_global.json",
            art_dir / "models" / "xgb_pm25_1h.joblib",
        ]
        if force_retrain or not all(p.exists() for p in required_artifacts):
            logger.info("Artifacts missing or retrain requested; running offline training pipeline...")
            run_full_training_pipeline(force_regenerate=False)

        self.forecast_engine = ForecastEngine(art_dir)
        self.anomaly_engine = AnomalyDetectorEngine.load(art_dir)
        self.shap_service = ShapExplainerService(art_dir)
        self.sim_controller = SimulationController(
            forecast_engine=self.forecast_engine,
            anomaly_engine=self.anomaly_engine,
        )

        with open(art_dir / "evaluation_metrics.json", "r", encoding="utf-8") as f:
            self.eval_metrics = json.load(f)
        anom_eval_path = art_dir / "anomaly_eval.json"
        if anom_eval_path.exists():
            with open(anom_eval_path, "r", encoding="utf-8") as f:
                self.anomaly_eval = json.load(f)

        db = SessionLocal()
        try:
            seed_database_from_synthetic_files(db, anomaly_engine=self.anomaly_engine, force_reset=False)
        finally:
            db.close()

        self.initialized = True
        logger.info("AirSense AI runtime initialized successfully in SIMULATION MODE.")


runtime = AppRuntimeState()
