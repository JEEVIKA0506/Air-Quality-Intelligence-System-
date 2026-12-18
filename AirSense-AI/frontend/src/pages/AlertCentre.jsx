import React, { useEffect, useState } from "react";
import { Bell, Check, CheckCheck } from "lucide-react";
import { EmptyState, ErrorState, LoadingState, SeverityBadge } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatSimTime } from "../services/formatters";

export default function AlertCentre() {
  const { locations, refreshTick, bumpRefresh } = useSimulation();
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [cityFilter, setCityFilter] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const params = {};
      if (statusFilter) params.status = statusFilter;
      if (severityFilter) params.severity = severityFilter;
      if (cityFilter) params.city = cityFilter;
      const res = await airsenseApi.getAlerts(params);
      setData(res);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load alerts.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [statusFilter, severityFilter, cityFilter, refreshTick]);

  const handleAck = async (id) => {
    await airsenseApi.acknowledgeAlert(id);
    await load();
    bumpRefresh();
  };

  const handleResolve = async (id) => {
    await airsenseApi.resolveAlert(id);
    await load();
    bumpRefresh();
  };

  if (loading && !data) return <LoadingState label="Loading Alert Centre..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  const counts = data?.counts || { active: 0, acknowledged: 0, resolved: 0 };
  const alerts = data?.alerts || [];
  const cities = Array.from(new Set(locations.map((l) => l.city))).sort();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">Alert Centre</h1>
          <p className="text-xs text-slate-500">
            Early warnings for simulated CPCB AQI thresholds, 6h forecasts, anomalies, and sensor faults
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 font-semibold text-red-700">
            Active: {counts.active}
          </span>
          <span className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 font-semibold text-amber-700">
            Acknowledged: {counts.acknowledged}
          </span>
          <span className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 font-semibold text-emerald-700">
            Resolved: {counts.resolved}
          </span>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Statuses</option>
          <option value="active">Active</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved</option>
        </select>
        <select value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="moderate">Moderate</option>
          <option value="low">Low</option>
        </select>
        <select value={cityFilter} onChange={(e) => setCityFilter(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Cities</option>
          {cities.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>

      {alerts.length === 0 ? (
        <EmptyState title="No alerts match the selected filters" subtitle="Trigger a PM2.5 spike or industrial scenario to test early warning alerts." />
      ) : (
        <div className="space-y-3">
          {alerts.map((al) => (
            <div
              key={al.id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Bell className="h-4 w-4 text-slate-500" />
                  <span className="text-sm font-bold text-slate-900">{al.title}</span>
                  <SeverityBadge severity={al.severity} />
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                    {al.alert_type.replace(/_/g, " ")}
                  </span>
                  <span
                    className={`rounded px-2 py-0.5 text-[11px] font-semibold uppercase ${
                      al.status === "resolved"
                        ? "bg-emerald-50 text-emerald-700"
                        : al.status === "acknowledged"
                        ? "bg-amber-50 text-amber-700"
                        : "bg-red-50 text-red-700"
                    }`}
                  >
                    {al.status}
                  </span>
                </div>
                <p className="text-xs text-slate-600">{al.message}</p>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
                  <span>Station: <strong className="text-slate-600">{al.station_id} ({al.city})</strong></span>
                  <span>Time: <strong className="font-mono text-slate-600">{formatSimTime(al.timestamp)}</strong></span>
                  {al.pollutant && <span>Pollutant: <strong className="text-slate-600">{al.pollutant}</strong></span>}
                </div>
              </div>

              <div className="flex items-center gap-2">
                {al.status === "active" && (
                  <button
                    onClick={() => handleAck(al.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Acknowledge
                  </button>
                )}
                {al.status !== "resolved" && (
                  <button
                    onClick={() => handleResolve(al.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
                  >
                    <CheckCheck className="h-3.5 w-3.5" />
                    Resolve
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
