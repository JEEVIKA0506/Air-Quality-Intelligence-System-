# Synthetic Environmental Data Specification

## 1. Geographic & Station Coverage

15 simulated monitoring stations across 5 Indian cities (3 zones per city: `industrial`, `urban_traffic`, `residential_background`):

| City | Stations | Coordinates (Approx.) | Distinct Synthetic Profile |
|---|---|---|---|
| **Coimbatore** | `COI-01`, `COI-02`, `COI-03` | `10.96–11.02°N, 76.95–76.97°E` | Moderate industrial/textile particulates, pleasant temperatures, dual monsoon touch |
| **Chennai** | `CHE-01`, `CHE-02`, `CHE-03` | `12.98–13.17°N, 80.20–80.27°E` | High coastal humidity, strong sea breeze dispersion, NE monsoon rainfall Oct–Dec |
| **Bengaluru** | `BLR-01`, `BLR-02`, `BLR-03` | `12.92–13.03°N, 77.52–77.62°E` | Higher elevation (~918 hPa), cooler temps, elevated urban traffic NO2 |
| **Hyderabad** | `HYD-01`, `HYD-02`, `HYD-03` | `17.43–17.55°N, 78.35–78.45°E` | Semi-arid summer dust (PM10), moderate winter inversion |
| **Delhi** | `DEL-01`, `DEL-02`, `DEL-03` | `28.59–28.65°N, 77.23–77.32°E` | High winter PM2.5/PM10 inversion, wide seasonal temperature swing |

## 2. Temporal Resolution & Variables

- **Span**: 375 days (9,000 hourly observations per station; 135,000 rows total), exceeding the 12-month minimum.
- **Seed**: Deterministic NumPy `default_rng(seed=42 + station_offset)`.
- **Air Quality**: `pm25` (µg/m³), `pm10` (µg/m³), `no2` (µg/m³), `so2` (µg/m³), `co` (mg/m³), `o3` (µg/m³).
- **Weather**: `temperature` (°C), `humidity` (%), `pressure` (hPa), `wind_speed` (km/h), `wind_direction` (°), `rainfall` (mm).
- **Metadata**: `station_id`, `city`, `latitude`, `longitude`, `timestamp`, `data_source = "SYNTHETIC"`, `data_quality_flag`.

## 3. Realism Mechanisms

- **AR(1) persistence** in weather and pollutant plumes (`phi = 0.80–0.94`) avoiding i.i.d. white noise.
- **Diurnal cycles**: Temperature peak ~14:30, O3 photochemical peak ~14:00 with NO2 nighttime titration, morning (09:00) & evening (20:00) rush-hour peaks for PM/NO2/CO.
- **Weekday vs Weekend**: Lower commuter emissions on Saturdays and Sundays.
- **Meteorological coupling (imperfect)**: Wind speed increases dispersion; rainfall triggers wet-deposition washout on PM2.5 and PM10; independent stochastic noise prevents unrealistic deterministic correlation.

## 4. Controlled Synthetic Event Scenarios

All 10 scenarios are injected across the timeline and stored separately in `synthetic_events.parquet` / `.csv` as ground-truth evaluation labels:

1. `sudden_pm25_spike` (environmental)
2. `sudden_pm10_spike` (environmental)
3. `industrial_multi_pollutant` (environmental)
4. `unusual_no2_increase` (environmental)
5. `low_wind_accumulation` (environmental)
6. `heavy_rainfall_washout` (environmental)
7. `sensor_malfunction` (sensor fault: flatlined stuck register or physically invalid value)
8. `missing_data` (data quality: partial NaN channels)
9. `communication_interruption` (data quality: full telemetry drop)
10. `gradual_sensor_drift` (sensor fault: single-channel monotonic calibration drift)
