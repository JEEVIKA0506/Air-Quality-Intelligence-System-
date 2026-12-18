from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class SimulationContext(BaseModel):
    simulation_mode: bool = True
    data_source: str = "SYNTHETIC"
    disclaimer: str = (
        "SIMULATION MODE: Values originate from synthetic datasets and offline pilot models, "
        "not real-world environmental observations."
    )


class StationLocationOut(BaseModel):
    station_id: str
    station_name: str
    city: str
    latitude: float
    longitude: float
    zone_type: str
    data_source: str = "SYNTHETIC"


class SimulationScenarioRequest(BaseModel):
    scenario: Optional[str] = Field(
        default=None,
        description="Controlled scenario ID (e.g. sudden_pm25_spike, industrial_multi_pollutant, sensor_malfunction). Omit to advance normal simulated time.",
    )
    station_id: Optional[str] = Field(default=None, description="Target station ID")
    city: Optional[str] = Field(default=None, description="Target city if station_id not given")
    advance_hours: int = Field(default=1, ge=1, le=6)
    intensity: float = Field(default=1.0, ge=0.5, le=2.0)


class SimulationConfigRequest(BaseModel):
    city: Optional[str] = None
    station_id: Optional[str] = None
    speed_seconds: Optional[int] = Field(default=None, ge=1, le=60)


class AlertActionResponse(BaseModel):
    id: int
    status: str
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
