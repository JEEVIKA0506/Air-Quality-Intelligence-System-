from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class StationMeta:
    station_id: str
    station_name: str
    city: str
    latitude: float
    longitude: float
    zone_type: str


@dataclass(frozen=True)
class CityProfile:
    city: str
    base_pm25: float
    base_pm10: float
    base_no2: float
    base_so2: float
    base_co: float
    base_o3: float
    temp_mean: float
    temp_amp_seasonal: float
    temp_amp_diurnal: float
    humidity_base: float
    wind_base: float
    monsoon_intensity: float
    winter_inversion_factor: float


CITY_PROFILES: Dict[str, CityProfile] = {
    "Coimbatore": CityProfile(
        city="Coimbatore",
        base_pm25=34.0,
        base_pm10=66.0,
        base_no2=28.0,
        base_so2=14.0,
        base_co=0.72,
        base_o3=42.0,
        temp_mean=27.5,
        temp_amp_seasonal=4.2,
        temp_amp_diurnal=5.8,
        humidity_base=65.0,
        wind_base=11.5,
        monsoon_intensity=1.0,
        winter_inversion_factor=1.12,
    ),
    "Chennai": CityProfile(
        city="Chennai",
        base_pm25=38.0,
        base_pm10=74.0,
        base_no2=33.0,
        base_so2=16.0,
        base_co=0.85,
        base_o3=40.0,
        temp_mean=29.8,
        temp_amp_seasonal=4.5,
        temp_amp_diurnal=4.2,
        humidity_base=76.0,
        wind_base=14.5,
        monsoon_intensity=1.25,
        winter_inversion_factor=1.05,
    ),
    "Bengaluru": CityProfile(
        city="Bengaluru",
        base_pm25=32.0,
        base_pm10=68.0,
        base_no2=38.0,
        base_so2=11.0,
        base_co=0.90,
        base_o3=44.0,
        temp_mean=24.2,
        temp_amp_seasonal=3.8,
        temp_amp_diurnal=5.5,
        humidity_base=66.0,
        wind_base=11.0,
        monsoon_intensity=1.15,
        winter_inversion_factor=1.15,
    ),
    "Hyderabad": CityProfile(
        city="Hyderabad",
        base_pm25=44.0,
        base_pm10=88.0,
        base_no2=36.0,
        base_so2=15.0,
        base_co=0.92,
        base_o3=46.0,
        temp_mean=27.8,
        temp_amp_seasonal=6.2,
        temp_amp_diurnal=6.0,
        humidity_base=58.0,
        wind_base=10.5,
        monsoon_intensity=0.95,
        winter_inversion_factor=1.25,
    ),
    "Delhi": CityProfile(
        city="Delhi",
        base_pm25=96.0,
        base_pm10=182.0,
        base_no2=56.0,
        base_so2=22.0,
        base_co=1.45,
        base_o3=48.0,
        temp_mean=25.4,
        temp_amp_seasonal=11.5,
        temp_amp_diurnal=6.5,
        humidity_base=56.0,
        wind_base=8.2,
        monsoon_intensity=0.85,
        winter_inversion_factor=1.95,
    ),
}


STATIONS: List[StationMeta] = [
    # Coimbatore
    StationMeta("COI-01", "SIDCO Industrial Estate", "Coimbatore", 10.9612, 76.9685, "industrial"),
    StationMeta("COI-02", "Gandhipuram Central", "Coimbatore", 11.0183, 76.9674, "urban_traffic"),
    StationMeta("COI-03", "RS Puram Ecological", "Coimbatore", 11.0079, 76.9498, "residential_background"),
    # Chennai
    StationMeta("CHE-01", "Manali Petrochemical Hub", "Chennai", 13.1667, 80.2667, "industrial"),
    StationMeta("CHE-02", "Alandur Metro Corridor", "Chennai", 13.0025, 80.2014, "urban_traffic"),
    StationMeta("CHE-03", "Velachery Residential", "Chennai", 12.9792, 80.2184, "residential_background"),
    # Bengaluru
    StationMeta("BLR-01", "Peenya Industrial Zone", "Bengaluru", 13.0285, 77.5197, "industrial"),
    StationMeta("BLR-02", "Silk Board Junction", "Bengaluru", 12.9177, 77.6238, "urban_traffic"),
    StationMeta("BLR-03", "Jayanagar Park", "Bengaluru", 12.9250, 77.5938, "residential_background"),
    # Hyderabad
    StationMeta("HYD-01", "Bollaram Industrial", "Hyderabad", 17.5471, 78.3484, "industrial"),
    StationMeta("HYD-02", "Punjagutta Traffic", "Hyderabad", 17.4256, 78.4512, "urban_traffic"),
    StationMeta("HYD-03", "Jubilee Hills Station", "Hyderabad", 17.4326, 78.4071, "residential_background"),
    # Delhi
    StationMeta("DEL-01", "Anand Vihar Terminal", "Delhi", 28.6469, 77.3160, "industrial"),
    StationMeta("DEL-02", "ITO Traffic Crossing", "Delhi", 28.6289, 77.2410, "urban_traffic"),
    StationMeta("DEL-03", "Lodhi Road Observatory", "Delhi", 28.5918, 77.2273, "residential_background"),
]

STATION_MAP: Dict[str, StationMeta] = {s.station_id: s for s in STATIONS}

ZONE_MULTIPLIERS: Dict[str, Dict[str, float]] = {
    "industrial": {"pm25": 1.24, "pm10": 1.28, "no2": 1.15, "so2": 1.55, "co": 1.18, "o3": 0.92},
    "urban_traffic": {"pm25": 1.12, "pm10": 1.15, "no2": 1.38, "so2": 1.05, "co": 1.32, "o3": 0.95},
    "residential_background": {"pm25": 0.82, "pm10": 0.80, "no2": 0.74, "so2": 0.72, "co": 0.76, "o3": 1.08},
}
