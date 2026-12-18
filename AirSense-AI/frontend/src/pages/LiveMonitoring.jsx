import React, { useEffect, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AqiBadge, ErrorState, LoadingState } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatShortHour, formatSimTime } from "../services/formatters";

const POLLUTANT_META = [
  { key: "pm25", label: "PM2.5", unit: "µg/m³" },
  { key: "pm10", label: "PM10", unit: "µg/m³" },
  { key: "no2", label: "NO2", unit: "µg/m³" },
  { key: "so2", label: "SO2", unit: "µg/m³" },
  { key: "co", label: "CO", unit: "mg/m³" },
  { key: "o3", label: "O3", unit: "µg/m³" },
];

const WEATHER_META = [
  { key: "temperature", label: "Temperature", unit: "°C" },
  { key: "humidity", label: "Humidity", unit: "%" },
  { key: "pressure", label: "Pressure", unit: "hPa" },
  { key: "wind_speed", label: "Wind Speed", unit: "km/h" },
  { key: "wind_direction", label: "Wind Direction", unit: "°" },
  { key: "rainfall", label: "Rainfall", unit: "mm" },
];

export default function LiveMonitoring() {
  const { selectedStation, locations, selectStation, refreshTick } = useSimulation();
  const [hours, setHours] = useState(48);
  const [current, setCurrent] = useState(null);
  const [history, setHistory] = useState([]);
  const [aqiDetail, setAqiDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const [curRes, histRes, aqiRes] = await Promise.all([
        airsenseApi.getCurrentMonitoring({ station_id: selectedStation }),
        airsenseApi.getMonitoringHistory({ station_id: selectedStation, hours }),
        airsenseApi.getAqiBreakdown({ station_id: selectedStation }),
      ]);
      setCurrent(curRes.observations?.[0] || null);
      setHistory(histRes.records || []);
      setAqiDetail(aqiRes);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load live monitoring telemetry.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedStation, hours, refreshTick]);

  if (loading && !current) return <LoadingState label="Loading Live Station Telemetry..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Live Monitoring (Simulated Stream)
          </h1>
          <p className="text-xs text-slate-500">
            Station: <strong>{current?.station_name}</strong> ({selectedStation}) · Last Simulated Timestamp: <span className="font-mono">{formatSimTime(current?.timestamp)}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedStation}
            onChange={(e) => selectStation(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            {locations.map((l) => (
              <option key={l.station_id} value={l.station_id}>
                {l.station_id} — {l.city} ({l.station_name})
              </option>
            ))}
          </select>
          <select
            value={hours}
            onChange={(e) => setHours(Number(e.target.value))}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            <option value={24}>Last 24 Hours</option>
            <option value={48}>Last 48 Hours</option>
            <option value={72}>Last 72 Hours</option>
            <option value={168}>Last 7 Days</option>
          </select>
        </div>
      </div>

      {/* Data Quality & CPCB Status Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <div className="flex items-center gap-3 text-xs">
          <span className="font-semibold text-slate-600">Data Quality Flag:</span>
          <span
            className={`rounded-md px-2 py-0.5 font-mono font-bold ${
              current?.data_quality_flag === "VALID"
                ? "bg-emerald-50 text-emerald-700"
                : "bg-red-50 text-red-700"
            }`}
          >
            {current?.data_quality_flag}
          </span>
          <span className="text-slate-400">|</span>
          <span className="text-slate-600">
            {aqiDetail?.current_aqi?.sufficiency_reason}
          </span>
        </div>
        <AqiBadge category={current?.aqi_category} value={current?.aqi_value} />
      </div>

      {/* All 6 Pollutants */}
      <div>
        <h2 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
          Simulated Pollutant Concentrations
        </h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {POLLUTANT_META.map((p) => {
            const val = current?.[p.key];
            const sub = aqiDetail?.current_aqi?.sub_indices?.[p.key];
            return (
              <div key={p.key} className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
                <div className="text-xs font-semibold text-slate-500">{p.label}</div>
                <div className="mt-1 font-mono text-xl font-bold text-slate-900">
                  {val !== null && val !== undefined ? val : "NaN"}
                </div>
                <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                  <span>{p.unit}</span>
                  <span>Sub-idx: {sub !== null && sub !== undefined ? Math.round(sub) : "—"}</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Weather Telemetry */}
      <div>
        <h2 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
          Simulated Meteorological Conditions
        </h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {WEATHER_META.map((w) => {
            const val = current?.[w.key];
            return (
              <div key={w.key} className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
                <div className="text-xs font-semibold text-slate-500">{w.label}</div>
                <div className="mt-1 font-mono text-xl font-bold text-slate-900">
                  {val !== null && val !== undefined ? val : "—"}
                </div>
                <div className="mt-1 text-[11px] text-slate-500">{w.unit}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Time Series Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">
            Particulate &amp; Gaseous Pollutants ({hours}h)
          </h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="timestamp" tickFormatter={(v) => v?.slice(11, 16)} tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip labelFormatter={(v) => formatShortHour(v)} contentStyle={{ fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="pm25" name="PM2.5 (µg/m³)" stroke="#ef4444" dot={false} strokeWidth={2} connectNulls={false} />
                <Line type="monotone" dataKey="pm10" name="PM10 (µg/m³)" stroke="#f59e0b" dot={false} strokeWidth={2} connectNulls={false} />
                <Line type="monotone" dataKey="no2" name="NO2 (µg/m³)" stroke="#0284c7" dot={false} strokeWidth={1.8} connectNulls={false} />
                <Line type="monotone" dataKey="o3" name="O3 (µg/m³)" stroke="#10b981" dot={false} strokeWidth={1.5} connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">
            Weather Drivers &amp; Dispersion ({hours}h)
          </h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="timestamp" tickFormatter={(v) => v?.slice(11, 16)} tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip labelFormatter={(v) => formatShortHour(v)} contentStyle={{ fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="temperature" name="Temp (°C)" stroke="#f97316" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="humidity" name="Humidity (%)" stroke="#0ea5e9" dot={false} strokeWidth={1.8} />
                <Line type="monotone" dataKey="wind_speed" name="Wind (km/h)" stroke="#6366f1" dot={false} strokeWidth={1.8} />
                <Line type="monotone" dataKey="rainfall" name="Rain (mm)" stroke="#14b8a6" dot={false} strokeWidth={1.8} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
