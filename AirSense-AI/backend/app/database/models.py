from datetime import datetime
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
)
from app.database.connection import Base


class Station(Base):
    __tablename__ = "stations"

    station_id = Column(String(32), primary_key=True, index=True)
    station_name = Column(String(128), nullable=False)
    city = Column(String(64), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    zone_type = Column(String(64), nullable=False, default="urban_mixed")
    data_source = Column(String(32), nullable=False, default="SYNTHETIC")


class Observation(Base):
    __tablename__ = "observations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(String(32), nullable=False, index=True)
    city = Column(String(64), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    timestamp = Column(DateTime, nullable=False, index=True)

    # Air quality
    pm25 = Column(Float, nullable=True)
    pm10 = Column(Float, nullable=True)
    no2 = Column(Float, nullable=True)
    so2 = Column(Float, nullable=True)
    co = Column(Float, nullable=True)
    o3 = Column(Float, nullable=True)

    # Weather
    temperature = Column(Float, nullable=True)
    humidity = Column(Float, nullable=True)
    pressure = Column(Float, nullable=True)
    wind_speed = Column(Float, nullable=True)
    wind_direction = Column(Float, nullable=True)
    rainfall = Column(Float, nullable=True)

    # Metadata & quality
    data_source = Column(String(32), nullable=False, default="SYNTHETIC")
    data_quality_flag = Column(String(48), nullable=False, default="VALID")

    # Computed CPCB AQI cache for query efficiency
    aqi_value = Column(Float, nullable=True)
    aqi_category = Column(String(32), nullable=True)
    aqi_valid = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        Index("ix_obs_station_ts", "station_id", "timestamp", unique=True),
    )


class SyntheticEventLabel(Base):
    __tablename__ = "synthetic_event_labels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(64), nullable=False, unique=True, index=True)
    station_id = Column(String(32), nullable=False, index=True)
    city = Column(String(64), nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    event_group = Column(String(32), nullable=False)  # environmental | sensor_fault | data_quality
    pollutant_involved = Column(String(64), nullable=False)
    start_timestamp = Column(DateTime, nullable=False, index=True)
    end_timestamp = Column(DateTime, nullable=False)
    severity = Column(String(24), nullable=False)
    description = Column(Text, nullable=False)
    is_runtime_triggered = Column(Boolean, nullable=False, default=False)


class AnomalyRecord(Base):
    __tablename__ = "anomaly_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(String(32), nullable=False, index=True)
    city = Column(String(64), nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    anomaly_score = Column(Float, nullable=False)
    pollutant_involved = Column(String(64), nullable=False)
    anomaly_category = Column(String(64), nullable=False)
    severity = Column(String(24), nullable=False)
    detection_method = Column(String(64), nullable=False)
    explanation = Column(Text, nullable=False)
    is_sensor_fault = Column(Boolean, nullable=False, default=False)
    ground_truth_label = Column(String(64), nullable=True)


class AlertRecord(Base):
    __tablename__ = "alert_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    station_id = Column(String(32), nullable=False, index=True)
    city = Column(String(64), nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    alert_type = Column(String(48), nullable=False)  # pollution_alert | predicted_aqi_warning | anomaly_notification | data_quality
    severity = Column(String(24), nullable=False)  # low | moderate | high | critical
    title = Column(String(160), nullable=False)
    message = Column(Text, nullable=False)
    pollutant = Column(String(32), nullable=True)
    metric_value = Column(Float, nullable=True)
    status = Column(String(24), nullable=False, default="active", index=True)  # active | acknowledged | resolved
    acknowledged_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)


class SimulationState(Base):
    __tablename__ = "simulation_state"

    id = Column(Integer, primary_key=True, default=1)
    is_running = Column(Boolean, nullable=False, default=True)
    is_paused = Column(Boolean, nullable=False, default=False)
    current_sim_time = Column(DateTime, nullable=False)
    speed_seconds = Column(Integer, nullable=False, default=5)
    selected_city = Column(String(64), nullable=True)
    selected_station = Column(String(32), nullable=True)
    last_scenario = Column(String(64), nullable=True)
    total_steps = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
