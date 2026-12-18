import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Download } from "lucide-react";
import { ErrorState, LoadingState } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatShortHour } from "../services/formatters";

const DAYS_OF_WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function HistoricalAnalytics() {
  const { locations, refreshTick } = useSimulation();
  const [city, setCity] = useState("");
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const params = { days };
      if (city) params.city = city;
      const res = await airsenseApi.getAnalyticsTrends(params);
      setData(res);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load historical analytics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [city, days, refreshTick]);

  if (loading && !data) return <LoadingState label="Aggregating Historical Synthetic Trends..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return null;

  const cities = Array.from(new Set(locations.map((l) => l.city))).sort();

  // Build Hour x Day-of-Week lookup for PM2.5 heatmap
  const hmMap = {};
  let maxPm = 1;
  (data.hourly_heatmap || []).forEach((cell) => {
    hmMap[`${cell.dow}-${cell.hour}`] = cell.pm25;
    if (cell.pm25 > maxPm) maxPm = cell.pm25;
  });

  const corrCols = data.correlations?.map((c) => c.variable) || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Historical Analytics &amp; CSV Export
          </h1>
          <p className="text-xs text-slate-500">
            Daily/weekly synthetic trends, city comparisons, correlations, diurnal heatmaps, and ground-truth event history
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select value={city} onChange={(e) => setCity(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            <option value="">All 5 Cities</option>
            {cities.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            <option value={7}>Last 7 Days</option>
            <option value={30}>Last 30 Days</option>
            <option value={90}>Last 90 Days</option>
            <option value={365}>Last 365 Days (12m)</option>
          </select>
          <a
            href={airsenseApi.exportCsvUrl({ city, days })}
            className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-navy-800"
          >
            <Download className="h-3.5 w-3.5" />
            Export Synthetic CSV
          </a>
        </div>
      </div>

      {/* Daily & Weekly Trends */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Daily Average Trends ({days}d)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.daily_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="aqi" name="Mean AQI" stroke="#0284c7" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="pm25" name="PM2.5 (µg/m³)" stroke="#ef4444" dot={false} strokeWidth={1.8} />
                <Line type="monotone" dataKey="pm10" name="PM10 (µg/m³)" stroke="#f59e0b" dot={false} strokeWidth={1.6} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Weekly Trends &amp; City Comparison</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.city_comparisons}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="city" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="aqi" name="Mean AQI" fill="#0f172a" radius={[3, 3, 0, 0]} />
                <Bar dataKey="pm25" name="PM2.5" fill="#0ea5e9" radius={[3, 3, 0, 0]} />
                <Bar dataKey="pm10" name="PM10" fill="#f59e0b" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Diurnal Pollution Heatmap (Day x Hour) */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-1 text-sm font-semibold text-slate-900">
          Diurnal Pollution Heatmap — Mean PM2.5 (µg/m³) by Day &amp; Hour
        </h2>
        <p className="mb-4 text-xs text-slate-500">
          Captures morning/evening traffic rush-hour peaks and weekday vs weekend profiles
        </p>
        <div className="overflow-x-auto">
          <div className="min-w-[700px]">
            <div className="mb-1 grid grid-cols-[50px_repeat(24,minmax(0,1fr))] gap-1 text-center text-[10px] font-medium text-slate-500">
              <div />
              {Array.from({ length: 24 }, (_, h) => (
                <div key={h}>{String(h).padStart(2, "0")}</div>
              ))}
            </div>
            {DAYS_OF_WEEK.map((dow) => (
              <div key={dow} className="mb-1 grid grid-cols-[50px_repeat(24,minmax(0,1fr))] items-center gap-1">
                <div className="text-[11px] font-semibold text-slate-600">{dow}</div>
                {Array.from({ length: 24 }, (_, h) => {
                  const val = hmMap[`${dow}-${h}`] ?? 0;
                  const ratio = Math.min(1, val / maxPm);
                  const bg =
                    ratio > 0.75
                      ? "bg-red-500 text-white"
                      : ratio > 0.5
                      ? "bg-orange-400 text-white"
                      : ratio > 0.3
                      ? "bg-amber-300 text-slate-900"
                      : "bg-emerald-100 text-slate-700";
                  return (
                    <div
                      key={h}
                      title={`${dow} ${String(h).padStart(2, "0")}:00 — PM2.5: ${val} µg/m³`}
                      className={`flex h-7 items-center justify-center rounded text-[10px] font-mono font-semibold ${bg}`}
                    >
                      {Math.round(val)}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Pollutant Correlation Matrix + Anomaly History */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Pollutant &amp; Weather Correlation Matrix</h2>
          <table className="min-w-full text-center font-mono text-[11px]">
            <thead>
              <tr>
                <th className="p-1.5 text-left font-sans text-slate-500">Var</th>
                {corrCols.map((c) => (
                  <th key={c} className="p-1.5 text-slate-600">{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data.correlations || []).map((row) => (
                <tr key={row.variable}>
                  <td className="p-1.5 text-left font-sans font-semibold text-slate-700">{row.variable}</td>
                  {corrCols.map((c) => {
                    const v = row.values[c] ?? 0;
                    const cls =
                      v >= 0.5
                        ? "bg-sky-100 text-sky-900 font-bold"
                        : v <= -0.3
                        ? "bg-amber-100 text-amber-900 font-bold"
                        : "text-slate-600";
                    return (
                      <td key={c} className={`rounded p-1.5 ${cls}`}>
                        {v.toFixed(2)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Synthetic Ground-Truth Event Log (Recent)
          </h2>
          <div className="max-h-72 space-y-2 overflow-y-auto pr-1 text-xs">
            {(data.ground_truth_events || []).map((ev) => (
              <div key={ev.event_id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5">
                <div className="flex items-center justify-between font-semibold text-slate-800">
                  <span>{ev.station_id} ({ev.city}) · {ev.event_type.replace(/_/g, " ")}</span>
                  <span className="font-mono text-[10px] text-slate-500">{formatShortHour(ev.start_timestamp)}</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">{ev.description}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
