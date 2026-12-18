import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDownRight, ArrowUpRight, BrainCircuit } from "lucide-react";
import { ErrorState, LoadingState } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatSimTime } from "../services/formatters";

export default function ExplainableAi() {
  const { selectedStation, locations, selectStation, refreshTick } = useSimulation();
  const [pollutant, setPollutant] = useState("pm25");
  const [horizon, setHorizon] = useState(6);
  const [model, setModel] = useState("xgboost");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const res = await airsenseApi.getExplainability({
        station_id: selectedStation,
        pollutant,
        horizon,
        model,
      });
      setData(res);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to compute SHAP explanations.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedStation, pollutant, horizon, model, refreshTick]);

  if (loading && !data) return <LoadingState label="Computing SHAP TreeExplainer Values..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return null;

  const { global_importance, local_explanation } = data;
  const unit = pollutant === "co" ? "mg/m³" : "µg/m³";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Explainable AI (SHAP TreeExplainer)
          </h1>
          <p className="text-xs text-slate-500">
            Genuine model-generated SHAP contributions for <strong>{data.station_name}</strong> ({selectedStation}) at {formatSimTime(data.timestamp)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select value={selectedStation} onChange={(e) => selectStation(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            {locations.map((l) => (
              <option key={l.station_id} value={l.station_id}>{l.station_id} — {l.city}</option>
            ))}
          </select>

          <select value={pollutant} onChange={(e) => setPollutant(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            {["pm25", "pm10", "no2", "so2", "co", "o3"].map((p) => (
              <option key={p} value={p}>{p.toUpperCase()}</option>
            ))}
          </select>

          <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            {[1, 6, 12, 24].map((h) => (
              <option key={h} value={h}>+{h}h Horizon</option>
            ))}
          </select>

          <select value={model} onChange={(e) => setModel(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            <option value="xgboost">XGBoost</option>
            <option value="lightgbm">LightGBM</option>
          </select>
        </div>
      </div>

      {/* Prediction Breakdown Header */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium text-slate-500">SHAP Expected Base Value</div>
          <div className="mt-1 font-mono text-2xl font-bold text-slate-800">
            {local_explanation?.base_value} <span className="text-xs font-normal text-slate-500">{unit}</span>
          </div>
          <div className="mt-1 text-[11px] text-slate-400">Training-set prior baseline</div>
        </div>
        <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-4 shadow-sm">
          <div className="text-xs font-medium text-sky-700">Predicted +{horizon}h {pollutant.toUpperCase()}</div>
          <div className="mt-1 font-mono text-2xl font-bold text-sky-950">
            {local_explanation?.predicted_value} <span className="text-xs font-normal text-sky-700">{unit}</span>
          </div>
          <div className="mt-1 text-[11px] text-sky-700">Base value + sum of all SHAP feature impacts</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <BrainCircuit className="h-4 w-4 text-sky-600" />
            Key Drivers Summary
          </div>
          <div className="mt-2 space-y-1 text-xs">
            {(local_explanation?.increasing_factors || []).slice(0, 2).map((f) => (
              <div key={f.feature} className="flex items-center justify-between text-red-700">
                <span className="flex items-center gap-1 truncate"><ArrowUpRight className="h-3.5 w-3.5" /> {f.label}</span>
                <span className="font-mono font-semibold">+{f.shap_value}</span>
              </div>
            ))}
            {(local_explanation?.decreasing_factors || []).slice(0, 2).map((f) => (
              <div key={f.feature} className="flex items-center justify-between text-emerald-700">
                <span className="flex items-center gap-1 truncate"><ArrowDownRight className="h-3.5 w-3.5" /> {f.label}</span>
                <span className="font-mono font-semibold">{f.shap_value}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Charts: Global Importance + Local Prediction Contributions */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">
            Global Feature Importance (Mean |SHAP| on Test Set)
          </h2>
          <p className="mb-4 text-xs text-slate-500">
            Top predictors across all 15 stations for {pollutant.toUpperCase()} +{horizon}h
          </p>
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={[...(global_importance || [])].reverse()} layout="vertical" margin={{ left: 32, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis dataKey="label" type="category" width={145} tick={{ fontSize: 10 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Bar dataKey="mean_abs_shap" name="Mean |SHAP|" fill="#0f172a" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">
            Individual Prediction Explanation ({selectedStation})
          </h2>
          <p className="mb-4 text-xs text-slate-500">
            Positive SHAP (red) pushes forecast higher; negative SHAP (green) pushes lower
          </p>
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={[...(local_explanation?.top_contributions || [])].reverse()} layout="vertical" margin={{ left: 32, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis dataKey="label" type="category" width={145} tick={{ fontSize: 10 }} />
                <ReferenceLine x={0} stroke="#64748b" />
                <Tooltip
                  formatter={(val, name, props) => [`${val} (value: ${props.payload.feature_value})`, "SHAP impact"]}
                  contentStyle={{ fontSize: 12 }}
                />
                <Bar dataKey="shap_value" name="SHAP Contribution" radius={[4, 4, 4, 4]}>
                  {[...(local_explanation?.top_contributions || [])].reverse().map((entry, idx) => (
                    <Cell key={idx} fill={entry.shap_value >= 0 ? "#ef4444" : "#10b981"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
