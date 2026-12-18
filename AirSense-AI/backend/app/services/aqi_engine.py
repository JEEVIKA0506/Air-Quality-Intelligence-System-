from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


# Official Indian CPCB National Air Quality Index (NAQI) Breakpoints
# Each entry: (C_low, C_high, I_low, I_high)
CPCB_BREAKPOINTS: Dict[str, List[Tuple[float, float, float, float]]] = {
    "pm25": [
        (0.0, 30.0, 0.0, 50.0),
        (30.0, 60.0, 51.0, 100.0),
        (60.0, 90.0, 101.0, 200.0),
        (90.0, 120.0, 201.0, 300.0),
        (120.0, 250.0, 301.0, 400.0),
        (250.0, 500.0, 401.0, 500.0),
    ],
    "pm10": [
        (0.0, 50.0, 0.0, 50.0),
        (50.0, 100.0, 51.0, 100.0),
        (100.0, 250.0, 101.0, 200.0),
        (250.0, 350.0, 201.0, 300.0),
        (350.0, 430.0, 301.0, 400.0),
        (430.0, 600.0, 401.0, 500.0),
    ],
    "no2": [
        (0.0, 40.0, 0.0, 50.0),
        (40.0, 80.0, 51.0, 100.0),
        (80.0, 180.0, 101.0, 200.0),
        (180.0, 280.0, 201.0, 300.0),
        (280.0, 400.0, 301.0, 400.0),
        (400.0, 800.0, 401.0, 500.0),
    ],
    "so2": [
        (0.0, 40.0, 0.0, 50.0),
        (40.0, 80.0, 51.0, 100.0),
        (80.0, 380.0, 101.0, 200.0),
        (380.0, 800.0, 201.0, 300.0),
        (800.0, 1600.0, 301.0, 400.0),
        (1600.0, 2400.0, 401.0, 500.0),
    ],
    "co": [
        (0.0, 1.0, 0.0, 50.0),
        (1.0, 2.0, 51.0, 100.0),
        (2.0, 10.0, 101.0, 200.0),
        (10.0, 17.0, 201.0, 300.0),
        (17.0, 34.0, 301.0, 400.0),
        (34.0, 50.0, 401.0, 500.0),
    ],
    "o3": [
        (0.0, 50.0, 0.0, 50.0),
        (50.0, 100.0, 51.0, 100.0),
        (100.0, 168.0, 101.0, 200.0),
        (168.0, 208.0, 201.0, 300.0),
        (208.0, 748.0, 301.0, 400.0),
        (748.0, 1000.0, 401.0, 500.0),
    ],
}

# Averaging window (hours) and minimum valid hourly samples required per CPCB rules
CPCB_AVERAGING_RULES: Dict[str, Tuple[int, int]] = {
    "pm25": (24, 16),  # 24-hour avg, min 16 valid hours
    "pm10": (24, 16),  # 24-hour avg, min 16 valid hours
    "no2": (24, 16),   # 24-hour avg, min 16 valid hours
    "so2": (24, 16),   # 24-hour avg, min 16 valid hours
    "co": (8, 6),      # 8-hour avg, min 6 valid hours
    "o3": (8, 6),      # 8-hour avg, min 6 valid hours
}

AQI_CATEGORIES = [
    (0, 50, "Good"),
    (51, 100, "Satisfactory"),
    (101, 200, "Moderate"),
    (201, 300, "Poor"),
    (301, 400, "Very Poor"),
    (401, 500, "Severe"),
]


@dataclass
class CPCBResult:
    aqi_value: Optional[float]
    aqi_category: str
    is_valid: bool
    prominent_pollutant: Optional[str]
    sub_indices: Dict[str, Optional[float]]
    rolling_concentrations: Dict[str, Optional[float]]
    valid_hour_counts: Dict[str, int]
    sufficiency_reason: str
    methodology: str = "Indian CPCB NAQI (Simulated)"


def classify_aqi_category(aqi: Optional[float]) -> str:
    if aqi is None or np.isnan(aqi):
        return "Insufficient Data"
    rounded = int(round(aqi))
    if rounded <= 50:
        return "Good"
    if rounded <= 100:
        return "Satisfactory"
    if rounded <= 200:
        return "Moderate"
    if rounded <= 300:
        return "Poor"
    if rounded <= 400:
        return "Very Poor"
    return "Severe"


def compute_sub_index(pollutant: str, concentration: float) -> Optional[float]:
    if concentration is None or np.isnan(concentration) or concentration < 0:
        return None
    bps = CPCB_BREAKPOINTS.get(pollutant)
    if not bps:
        return None
    c = float(concentration)
    for c_low, c_high, i_low, i_high in bps:
        if c <= c_high:
            if c_high == c_low:
                return float(i_high)
            val = ((i_high - i_low) / (c_high - c_low)) * (c - c_low) + i_low
            return round(float(val), 2)
    # Above highest breakpoint ceiling: extrapolate capped at 500 per CPCB Severe ceiling
    return 500.0


def calculate_cpcb_aqi_from_window(
    window_df: pd.DataFrame,
    exclude_faulty: bool = True,
) -> CPCBResult:
    """
    Calculates Indian CPCB AQI for the latest timestamp in `window_df` (which should cover up to 24 trailing hours).
    Enforces:
    - 24h average with >=16 valid hours for PM2.5, PM10, NO2, SO2
    - 8h average with >=6 valid hours for CO, O3
    - >=3 valid pollutant sub-indices AND at least one of PM2.5 or PM10 present
    """
    if window_df.empty:
        return CPCBResult(
            aqi_value=None,
            aqi_category="Insufficient Data",
            is_valid=False,
            prominent_pollutant=None,
            sub_indices={},
            rolling_concentrations={},
            valid_hour_counts={},
            sufficiency_reason="No observations in averaging window.",
        )

    df = window_df.sort_values("timestamp").copy()
    if exclude_faulty and "data_quality_flag" in df.columns:
        fault_mask = df["data_quality_flag"].isin(["SENSOR_FAULT", "OUT_OF_RANGE_FAULT", "COMM_INTERRUPTION"])
        for p in CPCB_AVERAGING_RULES:
            if p in df.columns:
                df.loc[fault_mask, p] = np.nan

    sub_indices: Dict[str, Optional[float]] = {}
    rolling_concs: Dict[str, Optional[float]] = {}
    valid_counts: Dict[str, int] = {}

    for pollutant, (win_hours, min_hours) in CPCB_AVERAGING_RULES.items():
        if pollutant not in df.columns:
            sub_indices[pollutant] = None
            rolling_concs[pollutant] = None
            valid_counts[pollutant] = 0
            continue

        tail = df.tail(win_hours)[pollutant].dropna()
        # Filter negative/invalid
        tail = tail[tail >= 0]
        count = int(len(tail))
        valid_counts[pollutant] = count

        if count >= min_hours:
            avg_conc = float(tail.mean())
            rolling_concs[pollutant] = round(avg_conc, 3 if pollutant == "co" else 2)
            sub_indices[pollutant] = compute_sub_index(pollutant, avg_conc)
        else:
            rolling_concs[pollutant] = None
            sub_indices[pollutant] = None

    valid_subs = {k: v for k, v in sub_indices.items() if v is not None}
    has_pm = ("pm25" in valid_subs) or ("pm10" in valid_subs)

    if len(valid_subs) < 3 or not has_pm:
        missing_reason = []
        if len(valid_subs) < 3:
            missing_reason.append(f"Only {len(valid_subs)}/3 required pollutants have sufficient hours")
        if not has_pm:
            missing_reason.append("Neither PM2.5 nor PM10 meets the 16/24h data requirement")
        return CPCBResult(
            aqi_value=None,
            aqi_category="Insufficient Data",
            is_valid=False,
            prominent_pollutant=None,
            sub_indices=sub_indices,
            rolling_concentrations=rolling_concs,
            valid_hour_counts=valid_counts,
            sufficiency_reason="; ".join(missing_reason),
        )

    prominent = max(valid_subs, key=lambda k: valid_subs[k])
    overall_aqi = round(float(valid_subs[prominent]), 1)
    category = classify_aqi_category(overall_aqi)
    return CPCBResult(
        aqi_value=overall_aqi,
        aqi_category=category,
        is_valid=True,
        prominent_pollutant=prominent.upper(),
        sub_indices=sub_indices,
        rolling_concentrations=rolling_concs,
        valid_hour_counts=valid_counts,
        sufficiency_reason="Valid CPCB AQI (>=3 pollutants including PM2.5/PM10 with sufficient averaging hours).",
    )


def _compute_sub_index_vec(pollutant: str, vals: np.ndarray) -> np.ndarray:
    bps = CPCB_BREAKPOINTS.get(pollutant)
    out = np.full(vals.shape, np.nan, dtype=np.float64)
    valid = np.isfinite(vals) & (vals >= 0)
    if not bps or not valid.any():
        return out
    c = vals[valid]
    res = np.full(c.shape, 500.0, dtype=np.float64)
    # Walk breakpoints in reverse or assign masks cleanly
    assigned = np.zeros(c.shape, dtype=bool)
    for c_low, c_high, i_low, i_high in bps:
        mask = (~assigned) & (c <= c_high)
        if mask.any():
            if c_high == c_low:
                res[mask] = i_high
            else:
                res[mask] = np.round(((i_high - i_low) / (c_high - c_low)) * (c[mask] - c_low) + i_low, 2)
            assigned |= mask
    out[valid] = res
    return out


def compute_rolling_cpcb_aqi_series(df: pd.DataFrame) -> pd.DataFrame:
    """
    Vectorized CPCB AQI calculation across an aligned hourly DataFrame
    (supports single or multiple stations). Returns df with `aqi_value`, `aqi_category`, `aqi_valid`.
    """
    if df.empty:
        return df.copy()

    parts: List[pd.DataFrame] = []
    for st_id, grp in df.groupby("station_id", sort=False):
        g = grp.sort_values("timestamp").copy()
        work = g.copy()
        if "data_quality_flag" in work.columns:
            fault_mask = work["data_quality_flag"].isin(["SENSOR_FAULT", "OUT_OF_RANGE_FAULT", "COMM_INTERRUPTION"])
            for p in CPCB_AVERAGING_RULES:
                if p in work.columns:
                    work.loc[fault_mask, p] = np.nan

        sub_df = pd.DataFrame(index=work.index)
        for p, (win_h, min_h) in CPCB_AVERAGING_RULES.items():
            s = work[p].where(work[p] >= 0)
            roll_mean = s.rolling(window=win_h, min_periods=min_h).mean().to_numpy(dtype=np.float64)
            sub_df[p] = _compute_sub_index_vec(p, roll_mean)

        valid_count = sub_df.notna().sum(axis=1)
        has_pm = sub_df["pm25"].notna() | sub_df["pm10"].notna()
        is_valid = (valid_count >= 3) & has_pm

        raw_max = sub_df.max(axis=1, skipna=True)
        g["aqi_valid"] = is_valid.to_numpy()
        g["aqi_value"] = np.where(is_valid, np.round(raw_max, 1), np.nan)
        g["aqi_category"] = [
            classify_aqi_category(v) if ok else "Insufficient Data"
            for v, ok in zip(g["aqi_value"], g["aqi_valid"])
        ]
        parts.append(g)

    return pd.concat(parts, ignore_index=True)


def calculate_future_cpcb_aqi(
    history_df: pd.DataFrame,
    horizon_forecasts: Dict[int, Dict[str, float]],
    target_horizon: int,
) -> CPCBResult:
    """
    Constructs the future rolling window up to `t + target_horizon` using:
    - observed trailing history up to `t`
    - linearly interpolated forecasted pollutant trajectory across (0h -> 1h -> 6h -> 12h -> 24h)
      up to `target_horizon`
    Then applies the exact independent CPCB AQI engine and data sufficiency checks.
    """
    if history_df.empty:
        return CPCBResult(
            aqi_value=None,
            aqi_category="Insufficient Data",
            is_valid=False,
            prominent_pollutant=None,
            sub_indices={},
            rolling_concentrations={},
            valid_hour_counts={},
            sufficiency_reason="Insufficient historical context for future rolling window.",
            methodology="Indian CPCB NAQI (Predicted Rolling Window)",
        )

    hist = history_df.sort_values("timestamp").tail(24).copy()
    last_ts = pd.to_datetime(hist["timestamp"].iloc[-1])
    last_row = hist.iloc[-1]

    # Build hourly forecast trajectory from h=1..target_horizon
    known_h = sorted([h for h in horizon_forecasts.keys() if h <= target_horizon])
    if not known_h:
        known_h = sorted(horizon_forecasts.keys())

    anchor_points: Dict[str, List[Tuple[int, float]]] = {}
    for p in CPCB_AVERAGING_RULES:
        pts: List[Tuple[int, float]] = []
        base_val = last_row.get(p)
        if pd.notna(base_val) and float(base_val) >= 0:
            pts.append((0, float(base_val)))
        for h in sorted(horizon_forecasts.keys()):
            val = horizon_forecasts[h].get(p)
            if val is not None and not np.isnan(val):
                pts.append((h, max(0.0, float(val))))
        anchor_points[p] = pts

    future_rows = []
    for step_h in range(1, target_horizon + 1):
        row = {"timestamp": last_ts + pd.Timedelta(hours=step_h), "data_quality_flag": "VALID"}
        for p, pts in anchor_points.items():
            if not pts:
                row[p] = np.nan
            else:
                xs = [pt[0] for pt in pts]
                ys = [pt[1] for pt in pts]
                row[p] = float(np.interp(step_h, xs, ys))
        future_rows.append(row)

    future_df = pd.DataFrame(future_rows)
    keep_cols = ["timestamp", "data_quality_flag"] + list(CPCB_AVERAGING_RULES.keys())
    combined = pd.concat([hist[[c for c in keep_cols if c in hist.columns]], future_df], ignore_index=True)
    window = combined.tail(24)
    res = calculate_cpcb_aqi_from_window(window, exclude_faulty=True)
    res.methodology = "Indian CPCB NAQI (Simulated Forecast Window)"
    return res
