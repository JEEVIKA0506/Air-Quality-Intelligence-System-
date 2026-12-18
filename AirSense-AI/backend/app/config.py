from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent  # AirSense-AI/backend
PROJECT_ROOT = BASE_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AirSense AI - Synthetic Pilot"
    app_env: str = "development"
    simulation_mode: bool = True
    data_provider: str = "synthetic"

    database_url: str = f"sqlite:///{(BASE_DIR / 'airsense.db').as_posix()}"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    simulation_seed: int = 42
    simulation_months: int = 12
    simulation_speed_seconds: int = 5

    # Directories
    datasets_synthetic_dir: Path = BASE_DIR / "datasets" / "synthetic"
    datasets_processed_dir: Path = BASE_DIR / "datasets" / "processed"
    artifacts_dir: Path = BASE_DIR / "artifacts"

    # Future external integration keys (unused in simulation mode)
    openaq_api_key: str = ""
    cpcb_api_key: str = ""
    openmeteo_base_url: str = ""


settings = Settings()
