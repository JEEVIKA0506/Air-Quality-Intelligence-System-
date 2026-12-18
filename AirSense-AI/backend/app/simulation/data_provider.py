from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database.models import Observation, Station


class DataProvider(ABC):
    """
    Modular data-provider interface for AirSense AI.

    Stage 1 implements SyntheticDataProvider exclusively.
    Future stages can implement OpenAQDataProvider, OpenMeteoDataProvider,
    and CPCBDataProvider without modifying ML, AQI, or frontend layers.
    """

    @abstractmethod
    def get_locations(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def get_current_observations(
        self,
        city: Optional[str] = None,
        station_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def get_historical_observations(
        self,
        station_id: Optional[str] = None,
        city: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 500,
    ) -> pd.DataFrame:
        raise NotImplementedError

    @abstractmethod
    def get_weather_observations(
        self,
        station_id: Optional[str] = None,
        city: Optional[str] = None,
        hours: int = 48,
    ) -> pd.DataFrame:
        raise NotImplementedError


class SyntheticDataProvider(DataProvider):
    """Database-backed synthetic observation provider."""

    def __init__(self, db: Session):
        self.db = db

    def get_locations(self) -> List[Dict[str, Any]]:
        stations = self.db.query(Station).order_by(Station.city, Station.station_id).all()
        return [
            {
                "station_id": s.station_id,
                "station_name": s.station_name,
                "city": s.city,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "zone_type": s.zone_type,
                "data_source": s.data_source,
            }
            for s in stations
        ]

    def get_current_observations(
        self,
        city: Optional[str] = None,
        station_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        stations_q = self.db.query(Station)
        if city:
            stations_q = stations_q.filter(Station.city == city)
        if station_id:
            stations_q = stations_q.filter(Station.station_id == station_id)
        stations = stations_q.order_by(Station.city, Station.station_id).all()

        results: List[Dict[str, Any]] = []
        for st in stations:
            latest = (
                self.db.query(Observation)
                .filter(Observation.station_id == st.station_id)
                .order_by(desc(Observation.timestamp))
                .first()
            )
            if latest:
                results.append(self._obs_to_dict(latest, st.station_name, st.zone_type))
        return results

    def get_historical_observations(
        self,
        station_id: Optional[str] = None,
        city: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 500,
    ) -> pd.DataFrame:
        query = self.db.query(Observation)
        if station_id:
            query = query.filter(Observation.station_id == station_id)
        if city:
            query = query.filter(Observation.city == city)
        if start_time:
            query = query.filter(Observation.timestamp >= start_time)
        if end_time:
            query = query.filter(Observation.timestamp <= end_time)

        rows = query.order_by(desc(Observation.timestamp)).limit(limit).all()
        if not rows:
            return pd.DataFrame()
        records = [self._obs_to_dict(r) for r in reversed(rows)]
        return pd.DataFrame(records)

    def get_weather_observations(
        self,
        station_id: Optional[str] = None,
        city: Optional[str] = None,
        hours: int = 48,
    ) -> pd.DataFrame:
        df = self.get_historical_observations(
            station_id=station_id,
            city=city,
            limit=hours * (1 if station_id else 15),
        )
        if df.empty:
            return df
        weather_cols = [
            "station_id",
            "city",
            "timestamp",
            "temperature",
            "humidity",
            "pressure",
            "wind_speed",
            "wind_direction",
            "rainfall",
            "data_source",
        ]
        return df[[c for c in weather_cols if c in df.columns]]

    @staticmethod
    def _obs_to_dict(
        obs: Observation,
        station_name: Optional[str] = None,
        zone_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {
            "station_id": obs.station_id,
            "station_name": station_name,
            "zone_type": zone_type,
            "city": obs.city,
            "latitude": obs.latitude,
            "longitude": obs.longitude,
            "timestamp": obs.timestamp,
            "pm25": obs.pm25,
            "pm10": obs.pm10,
            "no2": obs.no2,
            "so2": obs.so2,
            "co": obs.co,
            "o3": obs.o3,
            "temperature": obs.temperature,
            "humidity": obs.humidity,
            "pressure": obs.pressure,
            "wind_speed": obs.wind_speed,
            "wind_direction": obs.wind_direction,
            "rainfall": obs.rainfall,
            "data_source": obs.data_source,
            "data_quality_flag": obs.data_quality_flag,
            "aqi_value": obs.aqi_value,
            "aqi_category": obs.aqi_category,
            "aqi_valid": obs.aqi_valid,
        }


# Future Stage Integration Placeholders (not active in Stage 1 Synthetic Pilot)
class OpenAQDataProvider(DataProvider):
    """Placeholder for future OpenAQ v3 live air-quality collector."""

    def __init__(self, api_key: str = ""):
        self.api_key = api_key

    def get_locations(self) -> List[Dict[str, Any]]:
        raise NotImplementedError("OpenAQ integration is deferred to Stage 2.")

    def get_current_observations(self, city=None, station_id=None) -> List[Dict[str, Any]]:
        raise NotImplementedError("OpenAQ integration is deferred to Stage 2.")

    def get_historical_observations(self, station_id=None, city=None, start_time=None, end_time=None, limit=500) -> pd.DataFrame:
        raise NotImplementedError("OpenAQ integration is deferred to Stage 2.")

    def get_weather_observations(self, station_id=None, city=None, hours=48) -> pd.DataFrame:
        raise NotImplementedError("OpenAQ integration is deferred to Stage 2.")


class OpenMeteoDataProvider(DataProvider):
    """Placeholder for future Open-Meteo weather collector."""

    def get_locations(self) -> List[Dict[str, Any]]:
        raise NotImplementedError("Open-Meteo integration is deferred to Stage 2.")

    def get_current_observations(self, city=None, station_id=None) -> List[Dict[str, Any]]:
        raise NotImplementedError("Open-Meteo integration is deferred to Stage 2.")

    def get_historical_observations(self, station_id=None, city=None, start_time=None, end_time=None, limit=500) -> pd.DataFrame:
        raise NotImplementedError("Open-Meteo integration is deferred to Stage 2.")

    def get_weather_observations(self, station_id=None, city=None, hours=48) -> pd.DataFrame:
        raise NotImplementedError("Open-Meteo integration is deferred to Stage 2.")


class CPCBDataProvider(DataProvider):
    """Placeholder for future Indian CPCB station feed collector."""

    def __init__(self, api_key: str = ""):
        self.api_key = api_key

    def get_locations(self) -> List[Dict[str, Any]]:
        raise NotImplementedError("CPCB live feed integration is deferred to Stage 2.")

    def get_current_observations(self, city=None, station_id=None) -> List[Dict[str, Any]]:
        raise NotImplementedError("CPCB live feed integration is deferred to Stage 2.")

    def get_historical_observations(self, station_id=None, city=None, start_time=None, end_time=None, limit=500) -> pd.DataFrame:
        raise NotImplementedError("CPCB live feed integration is deferred to Stage 2.")

    def get_weather_observations(self, station_id=None, city=None, hours=48) -> pd.DataFrame:
        raise NotImplementedError("CPCB live feed integration is deferred to Stage 2.")
