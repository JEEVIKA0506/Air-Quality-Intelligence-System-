from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import uuid
import numpy as np
import pandas as pd

from app.config import settings
from app.simulation.station_catalog import (
    CITY_PROFILES,
    STATIONS,
    STATION_MAP,
    ZONE_MULTIPLIERS,
    CityProfile,
    StationMeta,
)


EVENT_TYPES = [
    "sudden_pm25_spike",
    "sudden_pm10_spike",
    "industrial_multi_pollutant",
    "unusual_no2_increase",
    "low_wind_accumulation",
    "heavy_rainfall_washout",
    "sensor_malfunction",
    "missing_data",
    "communication_interruption",
    "gradual_sensor_drift",
]

SENSOR_FAULT_TYPES = {
    "sensor_malfunction",
    "missing_data",
    "communication_interruption",
    "gradual_sensor_drift",
}


@dataclass
class GeneratedDataset:
    observations: pd.DataFrame
    events: pd.DataFrame


def _ar1_series(rng: np.random.Generator, n: int, phi: float, scale: float) -> np.ndarray:
    eps = rng.normal(0.0, scale, size=n)
    out = np.zeros(n, dtype=np.float64)
    for i in range(1, n):
        out[i] = phi * out[i - 1] + eps[i]
    return out


def _seasonal_factor(day_of_year: np.ndarray, winter_factor: float) -> np.ndarray:
    # Peak pollution around Dec-Jan (day ~15 or ~350), trough during monsoon Jul-Aug (day ~210)
    winter_wave = np.cos(2 * np.pi * (day_of_year - 10.0) / 365.0)
    # Map [-1, 1] -> [0.72, winter_factor]
    mid = (0.72 + winter_factor) / 2.0
    amp = (winter_factor - 0.72) / 2.0
    return mid + amp * winter_wave


def _monsoon_mask(day_of_year: np.ndarray, city: str) -> np.ndarray:
    # SW monsoon Jun-Sep (days 155..270); Chennai also gets NE monsoon Oct-Dec (days 285..345)
    sw = np.exp(-0.5 * ((day_of_year - 210.0) / 32.0) ** 2)
    if city == "Chennai":
        ne = 1.25 * np.exp(-0.5 * ((day_of_year - 315.0) / 22.0) ** 2)
        return np.clip(0.45 * sw + ne, 0.0, 1.5)
    return np.clip(sw, 0.0, 1.3)


def generate_station_timeseries(
    station: StationMeta,
    timestamps: pd.DatetimeIndex,
    seed: int,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(timestamps)
    profile: CityProfile = CITY_PROFILES[station.city]
    zmult = ZONE_MULTIPLIERS[station.zone_type]

    hours = timestamps.hour.to_numpy(dtype=np.float64)
    dow = timestamps.dayofweek.to_numpy(dtype=np.float64)
    doy = timestamps.dayofyear.to_numpy(dtype=np.float64)

    # 1. Meteorology
    # Seasonal temperature peaks around May (day 135), coolest in Jan (day 15)
    seasonal_temp = profile.temp_amp_seasonal * np.cos(2 * np.pi * (doy - 135.0) / 365.0)
    # Diurnal temperature peaks around 14:30, coolest around 05:00
    diurnal_temp = profile.temp_amp_diurnal * np.sin(2 * np.pi * (hours - 8.5) / 24.0)
    temp_synoptic = _ar1_series(rng, n, phi=0.92, scale=0.65)
    temperature = np.clip(
        profile.temp_mean + seasonal_temp + diurnal_temp + temp_synoptic + rng.normal(0, 0.4, n),
        4.0,
        46.5,
    )

    # Monsoon & rainfall
    monsoon_prob = _monsoon_mask(doy, station.city) * profile.monsoon_intensity
    rain_trigger = rng.random(n) < (0.012 + 0.085 * monsoon_prob)
    rain_amounts = np.where(rain_trigger, rng.gamma(shape=1.4, scale=3.2, size=n), 0.0)
    # Multi-hour persistence for rain spells
    rainfall = np.zeros(n, dtype=np.float64)
    for i in range(n):
        prev_rain = rainfall[i - 1] if i > 0 else 0.0
        if rain_amounts[i] > 0:
            rainfall[i] = round(float(min(48.0, rain_amounts[i] + 0.35 * prev_rain)), 2)
        elif prev_rain > 1.2 and rng.random() < 0.45:
            rainfall[i] = round(float(prev_rain * rng.uniform(0.3, 0.65)), 2)

    # Humidity: inversely related to diurnal temp, elevated in monsoon and during rain
    humidity_raw = (
        profile.humidity_base
        - 1.65 * diurnal_temp
        + 14.0 * monsoon_prob
        + np.where(rainfall > 0, 14.0, 0.0)
        + _ar1_series(rng, n, phi=0.88, scale=2.8)
        + rng.normal(0, 2.0, n)
    )
    humidity = np.clip(humidity_raw, 18.0, 99.0)

    # Atmospheric pressure (hPa): ~1013 at sea level, Bengaluru higher altitude (~918 hPa)
    base_pressure = 918.0 if station.city == "Bengaluru" else (990.0 if station.city == "Hyderabad" else 1011.0)
    pressure = np.clip(
        base_pressure
        + 4.5 * np.cos(2 * np.pi * (doy - 10.0) / 365.0)
        + 1.1 * np.cos(2 * np.pi * (hours - 10.0) / 12.0)
        + _ar1_series(rng, n, phi=0.94, scale=0.6),
        900.0,
        1030.0,
    )

    # Wind speed (km/h): afternoon breeze + monsoon gusts + AR(1)
    wind_diurnal = 2.6 * np.sin(2 * np.pi * (hours - 9.0) / 24.0)
    wind_raw = (
        profile.wind_base
        + wind_diurnal
        + 2.5 * monsoon_prob
        + _ar1_series(rng, n, phi=0.85, scale=1.7)
        + rng.normal(0, 0.8, n)
    )
    wind_speed = np.clip(wind_raw, 0.8, 42.0)

    # Wind direction (degrees): smoothly varying vector angle
    wd_base = 240.0 if monsoon_prob.mean() > 0.2 else 290.0
    wd_steps = rng.normal(0, 12.0, n)
    wind_dir = np.mod(wd_base + np.cumsum(wd_steps * 0.35) + 35.0 * np.sin(2 * np.pi * doy / 365.0), 360.0)

    # 2. Pollution drivers (not perfectly correlated with weather — realistic stochasticity)
    # Rush hour traffic peaks around 09:00 and 20:00
    morning_rush = np.exp(-0.5 * ((hours - 9.0) / 2.1) ** 2)
    evening_rush = np.exp(-0.5 * ((hours - 20.0) / 2.6) ** 2)
    traffic_wave = 0.78 + 0.36 * morning_rush + 0.44 * evening_rush
    weekday_factor = np.where(dow < 5, 1.08, 0.84)
    season_factor = _seasonal_factor(doy, profile.winter_inversion_factor)

    # Dispersion factor from wind & rain washout (smoothed so effects lag naturally)
    dispersion = np.clip((profile.wind_base / (wind_speed + 2.2)) ** 0.42, 0.58, 1.65)
    washout = np.ones(n, dtype=np.float64)
    for i in range(n):
        prev_w = washout[i - 1] if i > 0 else 1.0
        if rainfall[i] > 1.5:
            drop = max(0.42, 1.0 - 0.025 * rainfall[i])
            washout[i] = min(prev_w, drop)
        else:
            washout[i] = min(1.0, prev_w + 0.08 * (1.0 - prev_w))

    # Shared urban background synoptic wave + independent pollutant AR(1) waves
    urban_plume = _ar1_series(rng, n, phi=0.90, scale=0.09)

    # PM2.5 (µg/m³)
    pm25_ar = _ar1_series(rng, n, phi=0.86, scale=0.11)
    pm25_driver = (
        profile.base_pm25
        * zmult["pm25"]
        * season_factor
        * traffic_wave
        * weekday_factor
        * dispersion
        * washout
        * np.exp(0.55 * urban_plume + pm25_ar)
    )
    pm25 = np.clip(pm25_driver + rng.normal(0, 2.2, n), 4.0, 480.0)

    # PM10 (µg/m³) — correlated with PM2.5 plus coarse dust factor (dryness + wind resuspension)
    dust_factor = 1.0 + 0.08 * np.maximum(0.0, (55.0 - humidity) / 30.0) + 0.05 * np.maximum(0.0, (wind_speed - 12.0) / 15.0)
    pm10_ar = _ar1_series(rng, n, phi=0.84, scale=0.10)
    pm10 = np.clip(
        np.maximum(pm25 * 1.25, profile.base_pm10 * zmult["pm10"] * season_factor * traffic_wave * weekday_factor * dispersion * washout * dust_factor * np.exp(0.48 * urban_plume + pm10_ar))
        + rng.normal(0, 4.0, n),
        8.0,
        620.0,
    )

    # NO2 (µg/m³) — strong traffic & weekday dependence
    no2_ar = _ar1_series(rng, n, phi=0.80, scale=0.12)
    no2_traffic = 0.72 + 0.48 * morning_rush + 0.55 * evening_rush
    no2 = np.clip(
        profile.base_no2
        * zmult["no2"]
        * (0.85 + 0.25 * (season_factor - 0.72))
        * no2_traffic
        * np.where(dow < 5, 1.14, 0.76)
        * (0.7 + 0.3 * dispersion)
        * np.exp(0.4 * urban_plume + no2_ar)
        + rng.normal(0, 2.0, n),
        3.0,
        320.0,
    )

    # SO2 (µg/m³) — industrial / baseline + weaker rush hour
    so2_ar = _ar1_series(rng, n, phi=0.85, scale=0.13)
    so2 = np.clip(
        profile.base_so2
        * zmult["so2"]
        * (0.90 + 0.18 * (season_factor - 0.72))
        * (0.85 + 0.18 * dispersion)
        * np.exp(0.25 * urban_plume + so2_ar)
        + rng.normal(0, 1.1, n),
        1.5,
        240.0,
    )

    # CO (mg/m³) — traffic & incomplete combustion
    co_ar = _ar1_series(rng, n, phi=0.82, scale=0.11)
    co = np.clip(
        profile.base_co
        * zmult["co"]
        * traffic_wave
        * np.where(dow < 5, 1.10, 0.85)
        * (0.75 + 0.25 * dispersion)
        * np.exp(0.45 * urban_plume + co_ar)
        + rng.normal(0, 0.06, n),
        0.1,
        14.0,
    )

    # O3 (µg/m³) — photochemical daytime peak (12:00-16:00), NO2 titration at night
    solar_curve = np.exp(-0.5 * ((hours - 14.0) / 3.2) ** 2)
    o3_ar = _ar1_series(rng, n, phi=0.83, scale=0.10)
    temp_boost = 1.0 + 0.015 * (temperature - 25.0)
    titration = np.clip(1.08 - 0.0028 * no2, 0.55, 1.05)
    o3 = np.clip(
        profile.base_o3
        * zmult["o3"]
        * (0.55 + 0.95 * solar_curve)
        * temp_boost
        * titration
        * np.exp(o3_ar)
        + rng.normal(0, 2.2, n),
        5.0,
        240.0,
    )

    df = pd.DataFrame(
        {
            "station_id": station.station_id,
            "city": station.city,
            "latitude": station.latitude,
            "longitude": station.longitude,
            "timestamp": timestamps,
            "pm25": np.round(pm25, 2),
            "pm10": np.round(pm10, 2),
            "no2": np.round(no2, 2),
            "so2": np.round(so2, 2),
            "co": np.round(co, 3),
            "o3": np.round(o3, 2),
            "temperature": np.round(temperature, 2),
            "humidity": np.round(humidity, 1),
            "pressure": np.round(pressure, 1),
            "wind_speed": np.round(wind_speed, 2),
            "wind_direction": np.round(wind_dir, 1),
            "rainfall": np.round(rainfall, 2),
            "data_source": "SYNTHETIC",
            "data_quality_flag": "VALID",
        }
    )
    return df


def _inject_controlled_events(
    station_dfs: Dict[str, pd.DataFrame],
    seed: int,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Injects all 10 controlled synthetic event scenarios across stations and stores
    ground-truth labels separately from observations.
    """
    rng = np.random.default_rng(seed + 999)
    events: List[Dict] = []

    station_ids = sorted(station_dfs.keys())
    n_rows = len(station_dfs[station_ids[0]])

    # Schedule multiple occurrences of each of the 10 scenarios across the 12-month timeline
    # Keep first 72 hours clean for baseline rolling windows, and leave last 24h mostly clean
    # except 2-3 recent events in the last 48h so dashboard shows realistic active events on startup.
    def add_event(
        st_id: str,
        start_idx: int,
        duration: int,
        event_type: str,
        event_group: str,
        pollutant: str,
        severity: str,
        desc: str,
    ) -> None:
        df = station_dfs[st_id]
        end_idx = min(n_rows - 1, start_idx + duration - 1)
        events.append(
            {
                "event_id": f"EVT-{uuid.uuid4().hex[:10].upper()}",
                "station_id": st_id,
                "city": STATION_MAP[st_id].city,
                "event_type": event_type,
                "event_group": event_group,
                "pollutant_involved": pollutant,
                "start_timestamp": df.loc[start_idx, "timestamp"],
                "end_timestamp": df.loc[end_idx, "timestamp"],
                "severity": severity,
                "description": desc,
                "is_runtime_triggered": False,
            }
        )

    # 3 rounds across different stations + 1 recent round in last 72h
    for round_idx, st_id in enumerate(station_ids):
        df = station_dfs[st_id]
        # Spread event indices across the year (avoiding overlap within the same station)
        base_slots = [180 + round_idx * 420, 2600 + round_idx * 250, 5200 + round_idx * 210]
        event_kind = EVENT_TYPES[round_idx % len(EVENT_TYPES)]

        for slot_i, start_idx in enumerate(base_slots):
            # Vary event_type across slots so every station sees multiple scenario types
            etype = EVENT_TYPES[(round_idx + slot_i * 3) % len(EVENT_TYPES)]
            if start_idx + 80 >= n_rows - 48:
                continue

            _apply_scenario_to_df(df, start_idx, etype, rng, add_event, st_id)

    # Also inject 4 distinct recent events in the last 48 hours across different cities
    # so the Executive Overview, Anomaly Detection, and Alert Centre immediately showcase active insights.
    recent_injections = [
        ("DEL-01", n_rows - 18, "sudden_pm25_spike"),
        ("CHE-01", n_rows - 30, "industrial_multi_pollutant"),
        ("BLR-02", n_rows - 10, "unusual_no2_increase"),
        ("COI-02", n_rows - 14, "sensor_malfunction"),
        ("HYD-02", n_rows - 24, "low_wind_accumulation"),
    ]
    for st_id, idx, etype in recent_injections:
        _apply_scenario_to_df(station_dfs[st_id], idx, etype, rng, add_event, st_id)

    combined = pd.concat(station_dfs.values(), ignore_index=True)
    combined.sort_values(["station_id", "timestamp"], inplace=True)
    combined.reset_index(drop=True, inplace=True)

    events_df = pd.DataFrame(events)
    if not events_df.empty:
        events_df.sort_values(["start_timestamp", "station_id"], inplace=True)
        events_df.reset_index(drop=True, inplace=True)
    return combined, events_df


def _apply_scenario_to_df(
    df: pd.DataFrame,
    start_idx: int,
    etype: str,
    rng: np.random.Generator,
    record_fn,
    st_id: str,
) -> None:
    if etype == "sudden_pm25_spike":
        dur = int(rng.integers(4, 8))
        curve = np.sin(np.linspace(0.2, np.pi - 0.2, dur))
        boost = rng.uniform(115.0, 195.0) * curve
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "pm25"] = np.round(df.loc[sl, "pm25"].to_numpy() + boost, 2)
        df.loc[sl, "pm10"] = np.round(df.loc[sl, "pm10"].to_numpy() + 0.9 * boost, 2)
        df.loc[sl, "co"] = np.round(df.loc[sl, "co"].to_numpy() + 0.65 * curve, 3)
        record_fn(st_id, start_idx, dur, etype, "environmental", "PM2.5", "high",
                  "Controlled sudden PM2.5 biomass/combustion spike with co-elevated PM10 and CO.")

    elif etype == "sudden_pm10_spike":
        dur = int(rng.integers(4, 7))
        curve = np.sin(np.linspace(0.25, np.pi - 0.25, dur))
        boost = rng.uniform(180.0, 290.0) * curve
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "pm10"] = np.round(df.loc[sl, "pm10"].to_numpy() + boost, 2)
        df.loc[sl, "pm25"] = np.round(df.loc[sl, "pm25"].to_numpy() + 0.22 * boost, 2)
        record_fn(st_id, start_idx, dur, etype, "environmental", "PM10", "high",
                  "Controlled coarse particulate / construction dust PM10 surge.")

    elif etype == "industrial_multi_pollutant":
        dur = int(rng.integers(6, 12))
        curve = np.sin(np.linspace(0.15, np.pi - 0.15, dur))
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "so2"] = np.round(df.loc[sl, "so2"].to_numpy() + rng.uniform(65.0, 125.0) * curve, 2)
        df.loc[sl, "no2"] = np.round(df.loc[sl, "no2"].to_numpy() + rng.uniform(55.0, 95.0) * curve, 2)
        df.loc[sl, "pm25"] = np.round(df.loc[sl, "pm25"].to_numpy() + rng.uniform(65.0, 110.0) * curve, 2)
        df.loc[sl, "pm10"] = np.round(df.loc[sl, "pm10"].to_numpy() + rng.uniform(85.0, 145.0) * curve, 2)
        record_fn(st_id, start_idx, dur, etype, "environmental", "SO2,NO2,PM2.5,PM10", "critical",
                  "Controlled industrial plume releasing concurrent SO2, NO2, PM2.5, and PM10.")

    elif etype == "unusual_no2_increase":
        dur = int(rng.integers(5, 9))
        curve = np.sin(np.linspace(0.2, np.pi - 0.2, dur))
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "no2"] = np.round(df.loc[sl, "no2"].to_numpy() + rng.uniform(75.0, 130.0) * curve, 2)
        df.loc[sl, "co"] = np.round(df.loc[sl, "co"].to_numpy() + rng.uniform(0.8, 1.6) * curve, 3)
        df.loc[sl, "o3"] = np.round(np.maximum(6.0, df.loc[sl, "o3"].to_numpy() * (1.0 - 0.35 * curve)), 2)
        record_fn(st_id, start_idx, dur, etype, "environmental", "NO2", "high",
                  "Controlled severe traffic congestion NO2 surge with CO elevation and O3 titration.")

    elif etype == "low_wind_accumulation":
        dur = int(rng.integers(10, 16))
        ramp = np.linspace(0.2, 1.0, dur)
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "wind_speed"] = np.round(rng.uniform(0.8, 2.0, dur), 2)
        df.loc[sl, "pm25"] = np.round(df.loc[sl, "pm25"].to_numpy() * (1.0 + 0.85 * ramp), 2)
        df.loc[sl, "pm10"] = np.round(df.loc[sl, "pm10"].to_numpy() * (1.0 + 0.72 * ramp), 2)
        df.loc[sl, "no2"] = np.round(df.loc[sl, "no2"].to_numpy() * (1.0 + 0.55 * ramp), 2)
        df.loc[sl, "co"] = np.round(df.loc[sl, "co"].to_numpy() * (1.0 + 0.50 * ramp), 3)
        record_fn(st_id, start_idx, dur, etype, "environmental", "PM2.5,PM10,NO2,CO", "moderate",
                  "Controlled stagnant atmospheric boundary layer causing gradual multi-pollutant accumulation.")

    elif etype == "heavy_rainfall_washout":
        dur = int(rng.integers(4, 8))
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "rainfall"] = np.round(rng.uniform(18.0, 42.0, dur), 2)
        df.loc[sl, "humidity"] = np.round(np.clip(df.loc[sl, "humidity"].to_numpy() + 18.0, 78.0, 99.0), 1)
        df.loc[sl, "pm25"] = np.round(np.maximum(5.0, df.loc[sl, "pm25"].to_numpy() * 0.42), 2)
        df.loc[sl, "pm10"] = np.round(np.maximum(8.0, df.loc[sl, "pm10"].to_numpy() * 0.36), 2)
        record_fn(st_id, start_idx, dur, etype, "environmental", "PM2.5,PM10", "low",
                  "Controlled heavy rainfall (>18 mm/h) causing rapid wet deposition washout of particulates.")

    elif etype == "sensor_malfunction":
        dur = int(rng.integers(4, 7))
        sl = slice(start_idx, start_idx + dur - 1)
        mode = int(rng.integers(0, 2))
        if mode == 0:
            # Flatlined stuck sensor on PM2.5 at an artificial constant
            stuck_val = round(float(df.loc[start_idx, "pm25"]), 2)
            df.loc[sl, "pm25"] = stuck_val
        else:
            # Physically invalid spike / negative value on NO2 or PM10
            df.loc[sl, "pm25"] = -12.5
        df.loc[sl, "data_quality_flag"] = "SENSOR_FAULT"
        record_fn(st_id, start_idx, dur, etype, "sensor_fault", "PM2.5", "high",
                  "Controlled PM2.5 analyzer fault (flatlined or out-of-range invalid reading) without co-pollutant shift.")

    elif etype == "missing_data":
        dur = int(rng.integers(2, 5))
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, ["pm25", "no2"]] = np.nan
        df.loc[sl, "data_quality_flag"] = "MISSING_DATA"
        record_fn(st_id, start_idx, dur, etype, "data_quality", "PM2.5,NO2", "moderate",
                  "Controlled partial sensor missing-data window (NaN values on PM2.5 and NO2).")

    elif etype == "communication_interruption":
        dur = int(rng.integers(4, 7))
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, ["pm25", "pm10", "no2", "so2", "co", "o3"]] = np.nan
        df.loc[sl, "data_quality_flag"] = "COMM_INTERRUPTION"
        record_fn(st_id, start_idx, dur, etype, "data_quality", "ALL", "high",
                  "Controlled telemetry gateway communication interruption dropping all pollutant channels.")

    elif etype == "gradual_sensor_drift":
        dur = int(rng.integers(24, 42))
        drift = np.linspace(4.0, 58.0, dur)
        sl = slice(start_idx, start_idx + dur - 1)
        df.loc[sl, "so2"] = np.round(df.loc[sl, "so2"].to_numpy() + drift, 2)
        df.loc[sl, "data_quality_flag"] = "DRIFT_SUSPECTED"
        record_fn(st_id, start_idx, dur, etype, "sensor_fault", "SO2", "moderate",
                  "Controlled gradual positive calibration drift on SO2 sensor without matching PM/NO2 or weather changes.")


def generate_full_synthetic_dataset(
    months: int = 12,
    seed: int = 42,
    end_time: Optional[datetime] = None,
    save_files: bool = True,
) -> GeneratedDataset:
    """
    Generates >= 12 months of hourly synthetic environmental observations across
    5 Indian cities (15 stations) and saves both CSV & Parquet files.
    """
    total_hours = max(months, 12) * 30 * 24 + 24 * 15  # 375 days = 9,000 hours (> 12 months)
    if end_time is None:
        end_time = datetime(2026, 12, 10, 8, 0, 0)
    start_time = end_time - timedelta(hours=total_hours - 1)
    timestamps = pd.date_range(start=start_time, end=end_time, freq="1h")

    station_dfs: Dict[str, pd.DataFrame] = {}
    for idx, station in enumerate(STATIONS):
        station_dfs[station.station_id] = generate_station_timeseries(
            station=station,
            timestamps=timestamps,
            seed=seed + idx * 37,
        )

    obs_df, events_df = _inject_controlled_events(station_dfs, seed=seed)

    if save_files:
        out_dir: Path = settings.datasets_synthetic_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        obs_df.to_parquet(out_dir / "synthetic_observations.parquet", index=False)
        obs_df.to_csv(out_dir / "synthetic_observations.csv", index=False)
        events_df.to_parquet(out_dir / "synthetic_events.parquet", index=False)
        events_df.to_csv(out_dir / "synthetic_events.csv", index=False)

    return GeneratedDataset(observations=obs_df, events=events_df)
