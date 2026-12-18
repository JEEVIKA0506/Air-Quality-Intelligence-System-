# AirSense AI — Synthetic Data Pilot Prototype

> **SIMULATION MODE NOTICE:** This Stage 1 pilot prototype uses **exclusively synthetic environmental data** and offline-trained ML models across 5 simulated Indian cities (Coimbatore, Chennai, Bengaluru, Hyderabad, Delhi). No external weather or air-quality APIs are connected, no API keys are required, and synthetic test metrics do not demonstrate real-world forecasting accuracy.

## Key Capabilities

- **Synthetic Data Generation Engine**: Generates 12+ months (9,000 hourly rows/station, 15 stations total) of physically realistic pollutants (`PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`) and weather (`Temperature`, `Humidity`, `Pressure`, `Wind Speed`, `Wind Direction`, `Rainfall`) with 10 controlled environmental & sensor-fault scenarios labeled separately.
- **Causal Preprocessing Engine**: Deduplication, physical unit validation, hourly timestamp alignment, strictly causal lags/rolling/rate-of-change features (zero future leakage), and chronological 70/15/15 split.
- **Multi-Horizon ML Forecasting**: Direct `XGBoost` & `LightGBM` models for `1h`, `6h`, `12h`, and `24h` horizons across all 6 pollutants, evaluated on the held-out test split against a `Persistence` baseline (`MAE`, `RMSE`, `R²`) with validation-calibrated 90% residual intervals.
- **Independent Indian CPCB AQI Engine**: Implements official CPCB breakpoints, 24h (`PM2.5`, `PM10`, `NO2`, `SO2`) & 8h (`CO`, `O3`) averaging windows, and strict minimum data-availability checks (`>=16/24h`, `>=6/8h`, `>=3` pollutants including PM2.5/PM10).
- **Anomaly Detection & Fault Separation**: Hybrid `Isolation Forest` + deterministic telemetry diagnostics that explicitly distinguish atmospheric pollution events from sensor malfunctions, drift, missing data, and communication interruptions.
- **Explainable AI (SHAP)**: Real `TreeExplainer` global feature importance and per-prediction feature contributions.
- **Interactive Simulation & 9-Page Dashboard**: Dark-navy React + Vite + Tailwind + Recharts + React Leaflet dashboard with live simulation clock, pause/resume/reset, speed control, and one-click scenario triggers.

## Quick Local Startup (Without Docker)

### 1. Backend (FastAPI + ML Pipeline)

```powershell
cd AirSense-AI/backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Generate synthetic data, train all 48 forecasting models, Isolation Forest & SHAP
python -m app.ml.train_pipeline

# Run automated test suite
pytest -v

# Start FastAPI server (uses SQLite fallback by default)
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

API documentation will be available at `http://localhost:8000/docs`.

### 2. Frontend (React + Vite)

```powershell
cd AirSense-AI/frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

## Docker Compose Startup (With PostgreSQL)

```bash
cd AirSense-AI
docker compose up --build
```

- PostgreSQL: `localhost:5432`
- Backend API: `http://localhost:8000`
- Frontend UI: `http://localhost:5173`
