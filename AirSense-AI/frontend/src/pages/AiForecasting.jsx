import React, { useEffect, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AqiBadge, ErrorState, LoadingState } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatShortHour } from "../services/formatters";

const POLLUTANTS = [
  { id: "pm25", label: "PM2.5 (µg/m³)" },
  { id: "pm10", label: "PM10 (µg/m³)" },
  { id: "no2", label: "NO2 (µg/m³)" },
  { id: "so2", label: "SO2 (µg/m³)" },
  { id: "co", label: "CO (mg/m³)" },
  { id: "o3", label: "O3 (µg/m³)" },
];

export default function AiForecasting() {
  const { selectedStation, refreshTick } = useSimulation();
  const [model, setModel] = useState("xgboost");
  const [pollutant, setPollutant] = useState("pm25");
  const [aqiForecast, setAqiForecast] = useState(null);
  const [pollutantData, setPollutantData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const [fcRes, polRes] = await Promise.all([
        airsenseApi.getForecast({ station_id: selectedStation, model }),
        airsenseApi.getPollutantForecasts({ station_id: selectedStation, pollutant }),
      ]);
      setAqiForecast(fcRes);
      setPollutantData(polRes);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load forecasts.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedStation, model, pollutant, refreshTick]);

  if (loading && !aqiForecast) return <LoadingState label="Generating Multi-Horizon Forecasts..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  // Merge observed tail + forecast horizon points for continuous chart
  const observedPts = (pollutantData?.observed_series || []).slice(-12).map((o) => ({
    label: o.timestamp.slice(11, 16),
    observed: o.observed,
  }));
  const forecastPts = (pollutantData?.forecast_comparison || []).map((f) => ({
    label: f.horizon,
    xgboost: f.xgboost,
    lightgbm: f.lightgbm,
    persistence: f.persistence,
    band: model === "xgboost"
      ? [f.xgboost_lower_90, f.xgboost_upper_90]
      : [f.lightgbm_lower_90, f.lightgbm_upper_90],
    lower_90: model === "xgboost" ? f.xgboost_lower_90 : f.lightgbm_lower_90,
    upper_90: model === "xgboost" ? f.xgboost_upper_90 : f.lightgbm_upper_90,
  }));
  const chartData = [...observedPts, ...forecastPts];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            AI Multi-Horizon Forecasting
          </h1>
          <p className="text-xs text-slate-500">
            Station: <strong>{aqiForecast?.station_name}</strong> ({selectedStation}) · 90% uncertainty intervals calibrated from held-out validation residuals
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-xs">
            {["xgboost", "lightgbm"].map((m) => (
              <button
                key={m}
                onClick={() => setModel(m)}
                className={`rounded-md px-3 py-1 font-semibold capitalize transition ${
                  model === m ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {m === "xgboost" ? "XGBoost" : "LightGBM"}
              </button>
            ))}
          </div>

          <select
            value={pollutant}
            onChange={(e) => setPollutant(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            {POLLUTANTS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* 4 Horizon AQI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {(aqiForecast?.horizons || []).map((h) => (
          <div key={h.horizon_hours} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-sky-700">
                +{h.horizon_hours} Hour Forecast
              </span>
              <span className="text-[11px] text-slate-400">{formatShortHour(h.target_timestamp)}</span>
            </div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-bold text-slate-900">
                {h.aqi_value !== null ? Math.round(h.aqi_value) : "Invalid"}
              </span>
              <AqiBadge category={h.aqi_category} />
            </div>
            <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
              <span>Driver: <strong>{h.prominent_pollutant || "—"}</strong></span>
              <span>
                {h.comparison_model === "lightgbm" ? "LGB" : "XGB"}:{" "}
                <strong>{h.comparison_aqi !== null ? Math.round(h.comparison_aqi) : "—"}</strong>
              </span>
            </div>
            <div className="mt-1.5 text-[10px] text-slate-400">
              {h.is_valid ? "Valid CPCB future rolling window" : h.sufficiency_reason}
            </div>
          </div>
        ))}
      </div>

      {/* Observed vs Predicted Chart with Uncertainty */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Observed vs Predicted {pollutant.toUpperCase()} ({pollutantData?.unit})
            </h2>
            <p className="text-xs text-slate-500">
              Comparing XGBoost, LightGBM, and Persistence baseline with 90% validation-residual interval
            </p>
          </div>
          <span className="rounded bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-800">
            Simulated Pilot Predictions
          </span>
        </div>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area
                type="monotone"
                dataKey="upper_90"
                name="90% Upper Bound"
                stroke="none"
                fill="#0ea5e9"
                fillOpacity={0.14}
              />
              <Area
                type="monotone"
                dataKey="lower_90"
                name="90% Lower Bound"
                stroke="none"
                fill="#ffffff"
                fillOpacity={1}
              />
              <Line type="monotone" dataKey="observed" name="Observed (Synthetic)" stroke="#0f172a" strokeWidth={2.2} dot={{ r: 2 }} />
              <Line type="monotone" dataKey="xgboost" name="XGBoost Forecast" stroke="#0284c7" strokeWidth={2.4} dot={{ r: 4 }} />
              <Line type="monotone" dataKey="lightgbm" name="LightGBM Forecast" stroke="#10b981" strokeWidth={2} strokeDasharray="4 4" dot={{ r: 3 }} />
              <Line type="monotone" dataKey="persistence" name="Persistence Baseline" stroke="#94a3b8" strokeWidth={1.6} strokeDasharray="2 2" dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Multi-Pollutant Horizon Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-900">
            Individual Pollutant Forecasts ({model.toUpperCase()})
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Horizon</th>
                <th className="px-4 py-2.5">PM2.5 (µg/m³)</th>
                <th className="px-4 py-2.5">PM10 (µg/m³)</th>
                <th className="px-4 py-2.5">NO2 (µg/m³)</th>
                <th className="px-4 py-2.5">SO2 (µg/m³)</th>
                <th className="px-4 py-2.5">CO (mg/m³)</th>
                <th className="px-4 py-2.5">O3 (µg/m³)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-mono">
              {(aqiForecast?.horizons || []).map((h) => (
                <tr key={h.horizon_hours} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-sans font-semibold text-slate-800">+{h.horizon_hours}h</td>
                  {["pm25", "pm10", "no2", "so2", "co", "o3"].map((p) => {
                    const item = h.pollutants?.[p];
                    return (
                      <td key={p} className="px-4 py-2.5 text-slate-700">
                        {item ? (
                          <div>
                            <div className="font-semibold text-slate-900">{item.predicted}</div>
                            <div className="text-[10px] text-slate-400">
                              [{item.lower_90} – {item.upper_90}]
                            </div>
                          </div>
                        ) : "—"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
