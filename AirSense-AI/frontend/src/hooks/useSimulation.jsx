import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import airsenseApi from "../services/api";

const SimulationContext = createContext(null);

export function SimulationProvider({ children }) {
  const [simStatus, setSimStatus] = useState(null);
  const [locations, setLocations] = useState([]);
  const [selectedCity, setSelectedCity] = useState("Delhi");
  const [selectedStation, setSelectedStation] = useState("DEL-01");
  const [autoAdvance, setAutoAdvance] = useState(false);
  const [busyAction, setBusyAction] = useState(false);
  const [lastActionBanner, setLastActionBanner] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const timerRef = useRef(null);

  const loadInitial = useCallback(async () => {
    try {
      const [statusData, locData] = await Promise.all([
        airsenseApi.getSimulationStatus(),
        airsenseApi.getLocations(),
      ]);
      setSimStatus(statusData);
      setLocations(locData.locations || []);
      if (statusData.selected_city) setSelectedCity(statusData.selected_city);
      if (statusData.selected_station) setSelectedStation(statusData.selected_station);
    } catch (err) {
      console.error("Failed to fetch simulation status:", err);
    }
  }, []);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  const bumpRefresh = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  const stepSimulation = useCallback(
    async (scenario = null, overrideStation = null, hours = 1) => {
      setBusyAction(true);
      try {
        const res = await airsenseApi.triggerSimulationScenario({
          scenario,
          station_id: overrideStation || selectedStation,
          city: selectedCity,
          advance_hours: hours,
          intensity: 1.0,
        });
        setSimStatus(res.status);
        const msg = scenario
          ? `Simulated "${scenario.replace(/_/g, " ")}" at ${res.target_station} (${res.anomalies_detected?.length || 0} anomalies, ${res.alerts_generated?.length || 0} alerts)`
          : `Advanced simulated time to ${res.status?.current_sim_time?.slice(0, 16).replace("T", " ")}`;
        setLastActionBanner({ text: msg, type: scenario ? "warning" : "info", ts: Date.now() });
        bumpRefresh();
        return res;
      } finally {
        setBusyAction(false);
      }
    },
    [selectedStation, selectedCity, bumpRefresh]
  );

  const selectCity = useCallback(
    async (city) => {
      setSelectedCity(city);
      const firstSt = locations.find((l) => l.city === city);
      const stId = firstSt ? firstSt.station_id : selectedStation;
      if (firstSt) setSelectedStation(stId);
      try {
        const status = await airsenseApi.updateSimulationConfig({ city, station_id: stId });
        setSimStatus(status);
        bumpRefresh();
      } catch (err) {
        console.error(err);
      }
    },
    [locations, selectedStation, bumpRefresh]
  );

  const selectStation = useCallback(
    async (stationId) => {
      setSelectedStation(stationId);
      const st = locations.find((l) => l.station_id === stationId);
      const city = st ? st.city : selectedCity;
      if (st) setSelectedCity(city);
      try {
        const status = await airsenseApi.updateSimulationConfig({ city, station_id: stationId });
        setSimStatus(status);
        bumpRefresh();
      } catch (err) {
        console.error(err);
      }
    },
    [locations, selectedCity, bumpRefresh]
  );

  const togglePause = useCallback(async () => {
    setBusyAction(true);
    try {
      const isPaused = simStatus?.is_paused;
      const next = isPaused ? await airsenseApi.resumeSimulation() : await airsenseApi.pauseSimulation();
      setSimStatus(next);
      if (!isPaused) setAutoAdvance(false);
    } finally {
      setBusyAction(false);
    }
  }, [simStatus]);

  const setSpeed = useCallback(async (speedSeconds) => {
    try {
      const next = await airsenseApi.updateSimulationConfig({ speed_seconds: Number(speedSeconds) });
      setSimStatus(next);
    } catch (err) {
      console.error(err);
    }
  }, []);

  const resetAll = useCallback(async () => {
    setBusyAction(true);
    setAutoAdvance(false);
    try {
      const res = await airsenseApi.resetSimulation();
      setSimStatus(res.status);
      setLastActionBanner({ text: "Simulation dataset and alerts reset to baseline state.", type: "info", ts: Date.now() });
      bumpRefresh();
    } finally {
      setBusyAction(false);
    }
  }, [bumpRefresh]);

  useEffect(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    if (autoAdvance && simStatus && !simStatus.is_paused) {
      const intervalMs = Math.max(2000, (simStatus.speed_seconds || 5) * 1000);
      timerRef.current = setInterval(() => {
        stepSimulation(null, null, 1);
      }, intervalMs);
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [autoAdvance, simStatus?.is_paused, simStatus?.speed_seconds, stepSimulation]);

  return (
    <SimulationContext.Provider
      value={{
        simStatus,
        locations,
        selectedCity,
        selectedStation,
        autoAdvance,
        setAutoAdvance,
        busyAction,
        lastActionBanner,
        refreshTick,
        bumpRefresh,
        stepSimulation,
        selectCity,
        selectStation,
        togglePause,
        setSpeed,
        resetAll,
      }}
    >
      {children}
    </SimulationContext.Provider>
  );
}

export function useSimulation() {
  return useContext(SimulationContext);
}
