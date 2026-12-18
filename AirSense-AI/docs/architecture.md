# AirSense AI — Architecture Specification (Stage 1 Synthetic Pilot)

## 1. System Overview

AirSense AI is a modular, full-stack environmental intelligence platform designed to forecast multi-pollutant air quality, compute Indian CPCB AQI independently, detect anomalies while separating atmospheric spikes from sensor/data-quality faults, and explain model predictions with SHAP.

In **Stage 1**, the platform operates exclusively in **SIMULATION MODE** using a deterministic synthetic data generation engine (`SyntheticDataProvider`). No external weather or air-quality APIs are connected and no API keys are required.

## 2. Layered Architecture

```
+-------------------------------------------------------------------+
|                   React + Vite + Tailwind Frontend                 |
|  9 Pages: Overview, Map, Live, Forecast, Anomalies, SHAP, Alerts, |
|  Model Performance, Historical Analytics + Persistent Sim Controls |
+---------------------------------+---------------------------------+
                                  | REST / JSON (Axios)
+---------------------------------v---------------------------------+
|                      FastAPI Backend (/api/*)                      |
|  Modular Routers: core, ml, ops | Pydantic Schemas | Lifespan      |
+--------+-----------------+------------------+---------------------+
         |                 |                  |
+--------v-------+ +-------v--------+ +-------v---------------------+
| DataProvider   | | CPCB AQI       | | ML & Explainability Engine  |
| Interface      | | Engine         | | - XGBoost & LightGBM (48)   |
| - Synthetic    | | - NAQI rules   | | - Isolation Forest + Rules  |
| - (OpenAQ stub)| | - 24h / 8h avg | | - SHAP TreeExplainer        |
| - (CPCB stub)  | | - Sufficiency  | | - Chronological split       |
+--------+-------+ +----------------+ +-----------------------------+
         |
+--------v----------------------------------------------------------+
|         PostgreSQL (Preferred) / SQLite (Local Fallback)           |
|   Stations, Observations, SyntheticEventLabels, Anomalies, Alerts  |
+--------------------------------------------------------------------+
```

## 3. Data-Provider Abstraction (Stage 2 Readiness)

`backend/app/simulation/data_provider.py` defines the abstract `DataProvider` contract:

- `get_locations()`
- `get_current_observations(city, station_id)`
- `get_historical_observations(station_id, city, start_time, end_time, limit)`
- `get_weather_observations(station_id, city, hours)`

Stage 1 implements `SyntheticDataProvider`. Future Stage 2 collectors (`OpenAQDataProvider`, `OpenMeteoDataProvider`, `CPCBDataProvider`) implement the same interface without altering preprocessing, ML inference, CPCB AQI logic, or the React frontend.

## 4. Non-Leakage & Evaluation Discipline

- Preprocessing (`backend/app/preprocessing/pipeline.py`) uses strictly causal rolling windows, causal lags, forward-fill capped at 6h, and training-split medians. Backward-fill (`bfill`) and centered windows are prohibited.
- Chronological split: `70%` train, `15%` validation (early stopping & empirical residual quantile calibration), `15%` held-out test.
- Test-set metrics (`MAE`, `RMSE`, `R²`) are stored separately from training and displayed honestly alongside a Persistence baseline and synthetic disclaimer.

## 5. Independent CPCB AQI Engine

`backend/app/services/aqi_engine.py` is completely decoupled from the ML regressors:

- **24-hour rolling average** (min 16 valid hours): `PM2.5`, `PM10`, `NO2`, `SO2`.
- **8-hour rolling average** (min 6 valid hours): `CO`, `O3`.
- **Overall validity check**: Requires $\ge 3$ valid pollutant sub-indices including at least one of `PM2.5` or `PM10`. Otherwise `is_valid=False` (`Insufficient Data`).
- **Future AQI**: Constructs the future rolling window from recent valid observations combined with ML-predicted trajectories and applies the same CPCB sufficiency and breakpoint rules.
