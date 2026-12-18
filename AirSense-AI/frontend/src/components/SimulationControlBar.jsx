import React, { useState } from "react";
import {
  FastForward,
  Flame,
  Pause,
  Play,
  Radio,
  RotateCcw,
  SlidersHorizontal,
  Zap,
} from "lucide-react";
import { useSimulation } from "../hooks/useSimulation";
import { formatSimTime } from "../services/formatters";

export default function SimulationControlBar() {
  const {
    simStatus,
    locations,
    selectedCity,
    selectedStation,
    autoAdvance,
    setAutoAdvance,
    busyAction,
    lastActionBanner,
    stepSimulation,
    selectCity,
    selectStation,
    togglePause,
    setSpeed,
    resetAll,
  } = useSimulation();

  const [chosenScenario, setChosenScenario] = useState("sudden_pm25_spike");

  const cities = Array.from(new Set(locations.map((l) => l.city))).sort();
  const cityStations = locations.filter((l) => l.city === selectedCity);
  const scenarios = simStatus?.available_scenarios || [];

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      {/* Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 lg:px-6">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-bold tracking-wide text-amber-800">
            <Radio className="h-3.5 w-3.5 animate-pulse text-amber-600" />
            SIMULATION MODE · SYNTHETIC DATA ONLY
          </span>
          <span className="hidden text-xs text-slate-500 xl:inline">
            Sim Clock:{" "}
            <strong className="font-mono text-slate-800">
              {formatSimTime(simStatus?.current_sim_time)}
            </strong>{" "}
            (Steps: {simStatus?.total_steps ?? 0})
          </span>
        </div>

        {/* Interactive Simulation Controls */}
        <div className="flex flex-wrap items-center gap-2">
          {/* City & Station Selectors */}
          <select
            aria-label="Select City"
            value={selectedCity}
            onChange={(e) => selectCity(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-sky-500 focus:outline-none"
          >
            {cities.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            aria-label="Select Station"
            value={selectedStation}
            onChange={(e) => selectStation(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-sky-500 focus:outline-none"
          >
            {cityStations.map((st) => (
              <option key={st.station_id} value={st.station_id}>
                {st.station_id} — {st.station_name}
              </option>
            ))}
          </select>

          {/* Pause / Resume */}
          <button
            type="button"
            disabled={busyAction}
            onClick={togglePause}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
              simStatus?.is_paused
                ? "border-emerald-300 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                : "border-slate-300 bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
            title={simStatus?.is_paused ? "Resume simulation" : "Pause simulation"}
          >
            {simStatus?.is_paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            {simStatus?.is_paused ? "Resume" : "Pause"}
          </button>

          {/* Auto-advance & speed */}
          <button
            type="button"
            disabled={simStatus?.is_paused}
            onClick={() => setAutoAdvance((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
              autoAdvance && !simStatus?.is_paused
                ? "border-sky-500 bg-sky-600 text-white"
                : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
            } disabled:opacity-50`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            {autoAdvance && !simStatus?.is_paused ? "Auto: ON" : "Auto: OFF"}
          </button>

          <select
            aria-label="Simulation Speed"
            value={simStatus?.speed_seconds || 5}
            onChange={(e) => setSpeed(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs font-medium text-slate-700"
            title="Simulation auto-step interval"
          >
            <option value={2}>2s / hr</option>
            <option value={5}>5s / hr</option>
            <option value={10}>10s / hr</option>
          </select>

          {/* Step +1h */}
          <button
            type="button"
            disabled={busyAction || simStatus?.is_paused}
            onClick={() => stepSimulation(null, selectedStation, 1)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <FastForward className="h-3.5 w-3.5 text-sky-600" />
            +1h Step
          </button>

          {/* Controlled Scenario Injector */}
          <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            <select
              aria-label="Select Scenario"
              value={chosenScenario}
              onChange={(e) => setChosenScenario(e.target.value)}
              className="bg-transparent px-2 py-1 text-xs font-medium text-slate-700 focus:outline-none"
            >
              {scenarios.map((sc) => (
                <option key={sc.id} value={sc.id}>
                  {sc.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={busyAction || simStatus?.is_paused}
              onClick={() => stepSimulation(chosenScenario, selectedStation, 1)}
              className="inline-flex items-center gap-1 rounded-md bg-navy-900 px-2.5 py-1 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
            >
              <Zap className="h-3 w-3 text-amber-400" />
              Trigger
            </button>
          </div>

          {/* Dedicated Quick PM2.5 Spike Button */}
          <button
            type="button"
            disabled={busyAction || simStatus?.is_paused}
            onClick={() => stepSimulation("sudden_pm25_spike", selectedStation, 1)}
            className="inline-flex items-center gap-1 rounded-lg bg-red-600 px-2.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-red-700 disabled:opacity-50"
            title="Trigger controlled PM2.5 spike at selected station"
          >
            <Flame className="h-3.5 w-3.5" />
            PM2.5 Spike
          </button>

          {/* Reset */}
          <button
            type="button"
            disabled={busyAction}
            onClick={resetAll}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
            title="Reset simulated database to initial baseline"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
        </div>
      </div>

      {/* Action Feedback Banner */}
      {lastActionBanner && (
        <div
          className={`border-t px-4 py-1.5 text-xs font-medium lg:px-6 ${
            lastActionBanner.type === "warning"
              ? "border-amber-200 bg-amber-50 text-amber-800"
              : "border-sky-200 bg-sky-50 text-sky-800"
          }`}
        >
          {lastActionBanner.text}
        </div>
      )}
    </header>
  );
}
