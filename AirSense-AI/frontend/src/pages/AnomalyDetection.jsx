import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertOctagon, CheckCircle2, Cpu, ShieldAlert } from "lucide-react";
import { EmptyState, ErrorState, KpiCard, LoadingState, SeverityBadge } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatShortHour } from "../services/formatters";

export default function AnomalyDetection() {
  const { locations, refreshTick } = useSimulation();
  const [city, setCity] = useState("");
  const [stationId, setStationId] = useState("");
  const [pollutant, setPollutant] = useState("");
  const [eventType, setEventType] = useState("");
  const [faultFilter, setFaultFilter] = useState("all");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const params = { limit: 150 };
      if (city) params.city = city;
      if (stationId) params.station_id = stationId;
      if (pollutant) params.pollutant = pollutant;
      if (eventType) params.event_type = eventType;
      if (faultFilter === "faults") params.only_faults = true;
      if (faultFilter === "environmental") params.only_faults = false;

      const res = await airsenseApi.getAnomalies(params);
      setData(res);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load anomalies.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [city, stationId, pollutant, eventType, faultFilter, refreshTick]);

  if (loading && !data) return <LoadingState label="Running Isolation Forest & Fault Diagnostics..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  const summary = data?.summary || {};
  const gt = summary.ground_truth_evaluation || {};
  const anomalies = data?.anomalies || [];

  const cities = Array.from(new Set(locations.map((l) => l.city))).sort();
  const timelineData = [...anomalies]
    .slice(0, 40)
    .reverse()
    .map((a) => ({
      time: a.timestamp.slice(5, 16).replace("T", " "),
      score: a.anomaly_score,
      station: a.station_id,
      category: a.anomaly_category,
    }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Anomaly Detection &amp; Data-Quality Diagnostics
          </h1>
          <p className="text-xs text-slate-500">
            Isolation Forest multivariate detector paired with transparent sensor-fault &amp; telemetry diagnostics
          </p>
        </div>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          title="Total Detected Anomalies"
          value={summary.total_detected_anomalies}
          unit="hours flagged"
          subtitle={`Event Recall (Ground Truth): ${gt.event_recall ? `${(gt.event_recall * 100).toFixed(1)}%` : "—"}`}
          icon={AlertOctagon}
          accent="amber"
        />
        <KpiCard
          title="Normal Observations"
          value={summary.normal_observations?.toLocaleString()}
          unit="records"
          subtitle={`Of ${summary.total_observations_stored?.toLocaleString()} total`}
          icon={CheckCircle2}
          accent="emerald"
        />
        <KpiCard
          title="Potential Sensor Faults"
          value={summary.potential_sensor_faults}
          unit="fault flags"
          subtitle={`Fault Sep. Acc: ${gt.sensor_fault_classification_accuracy ? `${(gt.sensor_fault_classification_accuracy * 100).toFixed(0)}%` : "—"}`}
          icon={Cpu}
          accent="red"
        />
        <KpiCard
          title="Environmental Events"
          value={summary.environmental_pollution_events}
          unit="spikes / plumes"
          subtitle={`Env Sep. Acc: ${gt.environmental_event_classification_accuracy ? `${(gt.environmental_event_classification_accuracy * 100).toFixed(0)}%` : "—"}`}
          icon={ShieldAlert}
          accent="sky"
        />
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
        <select value={city} onChange={(e) => { setCity(e.target.value); setStationId(""); }} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Cities</option>
          {cities.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>

        <select value={stationId} onChange={(e) => setStationId(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Stations</option>
          {locations.filter((l) => !city || l.city === city).map((l) => (
            <option key={l.station_id} value={l.station_id}>{l.station_id} — {l.station_name}</option>
          ))}
        </select>

        <select value={pollutant} onChange={(e) => setPollutant(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Pollutants</option>
          {["PM2.5", "PM10", "NO2", "SO2", "CO", "O3", "ALL"].map((p) => (
            <option key={p} value={p}>{p}</option>
          ))}
        </select>

        <select value={eventType} onChange={(e) => setEventType(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="">All Categories</option>
          {[
            "sudden_pm25_spike",
            "sudden_pm10_spike",
            "industrial_multi_pollutant",
            "unusual_no2_increase",
            "low_wind_accumulation",
            "heavy_rainfall_washout",
            "sensor_malfunction",
            "missing_data",
            "communication_interruption",
            "gradual_sensor_drift",
          ].map((et) => (
            <option key={et} value={et}>{et.replace(/_/g, " ")}</option>
          ))}
        </select>

        <select value={faultFilter} onChange={(e) => setFaultFilter(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="all">Both Events &amp; Faults</option>
          <option value="environmental">Environmental Events Only</option>
          <option value="faults">Sensor / Data Faults Only</option>
        </select>
      </div>

      {/* Anomaly Score Timeline */}
      {timelineData.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Recent Anomaly Score Timeline (0.0 – 1.0)
          </h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={timelineData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="time" tick={{ fontSize: 10 }} />
                <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Bar dataKey="score" name="Anomaly Score" fill="#f59e0b" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Anomaly Details Table */}
      {anomalies.length === 0 ? (
        <EmptyState title="No anomalies match your current filters" />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Timestamp</th>
                  <th className="px-4 py-2.5">Station</th>
                  <th className="px-4 py-2.5">Pollutant</th>
                  <th className="px-4 py-2.5">Category</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Severity</th>
                  <th className="px-4 py-2.5">Score</th>
                  <th className="px-4 py-2.5">Detection Explanation</th>
                  <th className="px-4 py-2.5">Ground Truth</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {anomalies.map((a) => (
                  <tr key={a.id} className="hover:bg-slate-50">
                    <td className="whitespace-nowrap px-4 py-2.5 font-mono text-slate-600">{formatShortHour(a.timestamp)}</td>
                    <td className="whitespace-nowrap px-4 py-2.5 font-semibold text-slate-800">{a.station_id} · {a.city}</td>
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-700">{a.pollutant_involved}</td>
                    <td className="px-4 py-2.5 capitalize text-slate-800">{a.anomaly_category.replace(/_/g, " ")}</td>
                    <td className="px-4 py-2.5">
                      <span className={`rounded px-2 py-0.5 text-[11px] font-semibold ${a.is_sensor_fault ? "bg-purple-50 text-purple-700" : "bg-sky-50 text-sky-700"}`}>
                        {a.is_sensor_fault ? "Sensor/Data Fault" : "Environmental"}
                      </span>
                    </td>
                    <td className="px-4 py-2.5"><SeverityBadge severity={a.severity} /></td>
                    <td className="px-4 py-2.5 font-mono font-bold text-slate-900">{a.anomaly_score.toFixed(2)}</td>
                    <td className="max-w-xs px-4 py-2.5 text-slate-600">{a.explanation}</td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">{a.ground_truth_label || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
