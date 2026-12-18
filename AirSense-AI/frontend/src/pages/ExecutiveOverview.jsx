import React, { useEffect, useState } from "react";
import {
  Activity,
  AlertOctagon,
  Bell,
  CloudRain,
  Cpu,
  Droplets,
  Thermometer,
  TrendingUp,
  Wind,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AqiBadge,
  ErrorState,
  KpiCard,
  LoadingState,
  SeverityBadge,
} from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatShortHour, formatSimTime } from "../services/formatters";

export default function ExecutiveOverview() {
  const { selectedCity, selectedStation, refreshTick } = useSimulation();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const res = await airsenseApi.getOverview({
        city: selectedCity,
        station_id: selectedStation,
      });
      setData(res);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load overview metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedCity, selectedStation, refreshTick]);

  if (loading && !data) return <LoadingState label="Loading Executive Overview..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return null;

  const { kpis, historical_aqi, forecast_chart, city_comparison, latest_events, system_status } = data;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Executive Overview
          </h1>
          <p className="text-xs text-slate-500">
            Active Focus: <strong className="text-slate-700">{data.station_name}</strong> ({data.selected_station}, {data.selected_city}) · Simulated Clock: {formatSimTime(data.current_sim_time)}
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className="rounded-md border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-600">
            Data Quality: <strong className="text-slate-900">{kpis.data_quality_flag}</strong>
          </span>
        </div>
      </div>

      {/* 8 KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Current Simulated AQI"
          value={kpis.current_aqi !== null ? Math.round(kpis.current_aqi) : "Invalid"}
          unit="CPCB NAQI"
          subtitle={kpis.aqi_valid ? "Valid 24h/8h rolling window" : "Insufficient valid hours"}
          badge={<AqiBadge category={kpis.current_aqi_category} />}
          icon={Wind}
          accent="sky"
        />
        <KpiCard
          title="Predicted AQI (+6h / +24h)"
          value={kpis.predicted_aqi_6h !== null ? Math.round(kpis.predicted_aqi_6h) : "—"}
          unit={kpis.predicted_aqi_24h !== null ? `24h: ${Math.round(kpis.predicted_aqi_24h)}` : "CPCB"}
          subtitle="XGBoost multi-horizon forecast"
          icon={TrendingUp}
          accent="slate"
        />
        <KpiCard
          title="PM2.5 Concentration"
          value={kpis.pm25 !== null ? kpis.pm25.toFixed(1) : "—"}
          unit="µg/m³"
          subtitle="Fine particulate matter"
          icon={Activity}
        />
        <KpiCard
          title="PM10 Concentration"
          value={kpis.pm10 !== null ? kpis.pm10.toFixed(1) : "—"}
          unit="µg/m³"
          subtitle="Coarse particulate matter"
          icon={CloudRain}
        />
        <KpiCard
          title="Temperature"
          value={kpis.temperature !== null ? kpis.temperature.toFixed(1) : "—"}
          unit="°C"
          subtitle="Simulated ambient temp"
          icon={Thermometer}
        />
        <KpiCard
          title="Relative Humidity"
          value={kpis.humidity !== null ? kpis.humidity.toFixed(0) : "—"}
          unit="%"
          subtitle="Simulated atmospheric RH"
          icon={Droplets}
        />
        <KpiCard
          title="Active Anomalies (72h)"
          value={kpis.active_anomalies}
          unit="events"
          subtitle="Isolation Forest + fault checks"
          icon={AlertOctagon}
          accent={kpis.active_anomalies > 0 ? "amber" : "emerald"}
        />
        <KpiCard
          title="Active Alerts"
          value={kpis.active_alerts}
          unit="unresolved"
          subtitle="Early warning & fault queue"
          icon={Bell}
          accent={kpis.active_alerts > 0 ? "red" : "emerald"}
        />
      </div>

      {/* Charts Row 1 */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Historical AQI */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Historical Simulated AQI &amp; PM2.5 (Last 48h)
              </h2>
              <p className="text-xs text-slate-500">
                Independent CPCB rolling AQI from synthetic station stream
              </p>
            </div>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              {data.selected_station}
            </span>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={historical_aqi}>
                <defs>
                  <linearGradient id="aqiGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#0284c7" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#0284c7" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  dataKey="timestamp"
                  tickFormatter={(v) => v?.slice(11, 16)}
                  tick={{ fontSize: 11, fill: "#64748b" }}
                />
                <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                <Tooltip
                  labelFormatter={(v) => formatShortHour(v)}
                  contentStyle={{ fontSize: 12, borderRadius: 8 }}
                />
                <Area
                  type="monotone"
                  dataKey="aqi"
                  name="Simulated AQI"
                  stroke="#0284c7"
                  strokeWidth={2}
                  fill="url(#aqiGrad)"
                  connectNulls
                />
                <Area
                  type="monotone"
                  dataKey="pm25"
                  name="PM2.5 (µg/m³)"
                  stroke="#f97316"
                  strokeWidth={1.6}
                  fill="none"
                  connectNulls
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Forecast Chart */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4">
            <h2 className="text-sm font-semibold text-slate-900">
              Multi-Horizon AQI Forecast
            </h2>
            <p className="text-xs text-slate-500">
              1h, 6h, 12h, 24h CPCB AQI from XGBoost outputs
            </p>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={forecast_chart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="horizon" tick={{ fontSize: 11, fill: "#64748b" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64748b" }} />
                <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                <Bar dataKey="predicted_aqi" name="Predicted AQI" fill="#0f172a" radius={[4, 4, 0, 0]} />
                <Bar dataKey="pm25" name="Pred PM2.5 (µg/m³)" fill="#0ea5e9" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Row 2: City Comparison + Latest Events + System Status */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* City Comparison */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">5-City Simulated Comparison</h2>
          <p className="mb-4 text-xs text-slate-500">Mean station AQI &amp; PM2.5 across India</p>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={city_comparison} layout="vertical" margin={{ left: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11, fill: "#64748b" }} />
                <YAxis dataKey="city" type="category" width={82} tick={{ fontSize: 11, fill: "#334155" }} />
                <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                <Bar dataKey="avg_aqi" name="Mean AQI" fill="#0284c7" radius={[0, 4, 4, 0]} />
                <Bar dataKey="avg_pm25" name="Mean PM2.5" fill="#f59e0b" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Latest Environmental & Fault Events */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Latest Detected Events</h2>
          <p className="mb-3 text-xs text-slate-500">Environmental anomalies vs sensor faults</p>
          <div className="max-h-60 space-y-2.5 overflow-y-auto pr-1">
            {latest_events.length === 0 ? (
              <p className="text-xs text-slate-500">No recent anomalies detected.</p>
            ) : (
              latest_events.map((ev) => (
                <div key={ev.id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800">
                      {ev.station_id} · {ev.category.replace(/_/g, " ")}
                    </span>
                    <SeverityBadge severity={ev.severity} />
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">{ev.explanation}</p>
                  <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400">
                    <span>{ev.is_sensor_fault ? "Sensor/Data Fault" : "Environmental Event"}</span>
                    <span>{formatShortHour(ev.timestamp)}</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* System Status */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-sky-600" />
            <h2 className="text-sm font-semibold text-slate-900">System &amp; Pipeline Status</h2>
          </div>
          <p className="mb-4 text-xs text-slate-500">Runtime health &amp; modular provider readiness</p>
          <div className="space-y-2.5 text-xs">
            {[
              ["Operating Mode", "SIMULATION MODE (Synthetic)", "text-amber-700 bg-amber-50"],
              ["Data Provider", "SyntheticDataProvider", "text-sky-700 bg-sky-50"],
              ["API Health", system_status.api_status.toUpperCase(), "text-emerald-700 bg-emerald-50"],
              ["Forecasting Models", system_status.models_loaded ? "48 Models Loaded (XGB + LGB)" : "Not Loaded", "text-emerald-700 bg-emerald-50"],
              ["Anomaly Detector", system_status.anomaly_detector_loaded ? "Isolation Forest Ready" : "Offline", "text-emerald-700 bg-emerald-50"],
              ["Explainable AI", system_status.shap_explainer_ready ? "SHAP TreeExplainer Ready" : "Offline", "text-emerald-700 bg-emerald-50"],
              ["Active Stations", `${system_status.total_stations} Simulated Stations`, "text-slate-700 bg-slate-100"],
            ].map(([label, val, cls]) => (
              <div key={label} className="flex items-center justify-between border-b border-slate-100 pb-2 last:border-0">
                <span className="text-slate-500">{label}</span>
                <span className={`rounded px-2 py-0.5 font-semibold ${cls}`}>{val}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
