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
import { AlertCircle } from "lucide-react";
import { ErrorState, LoadingState } from "../components/UiStates";
import airsenseApi from "../services/api";

export default function ModelPerformance() {
  const [pollutant, setPollutant] = useState("pm25");
  const [horizon, setHorizon] = useState("ALL");
  const [plotKey, setPlotKey] = useState("pm25_6h");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const res = await airsenseApi.getModelPerformance();
      setData(res);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load model evaluation metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading && !data) return <LoadingState label="Loading Held-Out Test Metrics..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return null;

  const allMetrics = data.metrics || [];
  const filteredMetrics = allMetrics.filter((m) => {
    if (pollutant !== "ALL" && m.pollutant !== pollutant) return false;
    if (horizon !== "ALL" && m.horizon !== Number(horizon)) return false;
    return true;
  });

  // Build comparison chart grouped by horizon for the selected pollutant
  const activePol = pollutant === "ALL" ? "pm25" : pollutant;
  const byHorizon = [1, 6, 12, 24].map((h) => {
    const xgb = allMetrics.find((m) => m.pollutant === activePol && m.horizon === h && m.model === "xgboost");
    const lgb = allMetrics.find((m) => m.pollutant === activePol && m.horizon === h && m.model === "lightgbm");
    const per = allMetrics.find((m) => m.pollutant === activePol && m.horizon === h && m.model === "persistence");
    return {
      horizon: `+${h}h`,
      xgb_rmse: xgb?.rmse ?? 0,
      lgb_rmse: lgb?.rmse ?? 0,
      per_rmse: per?.rmse ?? 0,
      xgb_r2: xgb?.r2 ?? 0,
      lgb_r2: lgb?.r2 ?? 0,
      per_r2: per?.r2 ?? 0,
    };
  });

  const sampleKeys = Object.keys(data.sample_test_series || {});
  const plotSeries = data.sample_test_series?.[plotKey] || data.sample_test_series?.[sampleKeys[0]] || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Model Performance &amp; Held-Out Test Evaluation
          </h1>
          <p className="text-xs text-slate-500">
            {data.split_protocol} · {data.feature_count} causal features
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select value={pollutant} onChange={(e) => setPollutant(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            <option value="ALL">All Pollutants</option>
            {["pm25", "pm10", "no2", "so2", "co", "o3"].map((p) => (
              <option key={p} value={p}>{p.toUpperCase()}</option>
            ))}
          </select>
          <select value={horizon} onChange={(e) => setHorizon(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium">
            <option value="ALL">All Horizons</option>
            {[1, 6, 12, 24].map((h) => <option key={h} value={h}>+{h}h</option>)}
          </select>
        </div>
      </div>

      {/* Synthetic Disclaimer */}
      <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
        <div>
          <strong>Synthetic Test-Set Notice:</strong> {data.disclaimer} (Train cutoff: {data.train_cutoff?.slice(0, 10)}, Validation cutoff: {data.val_cutoff?.slice(0, 10)})
        </div>
      </div>

      {/* Comparison Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Test RMSE by Horizon — {activePol.toUpperCase()} (Lower is Better)
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={byHorizon}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="horizon" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="xgb_rmse" name="XGBoost RMSE" fill="#0284c7" radius={[3, 3, 0, 0]} />
                <Bar dataKey="lgb_rmse" name="LightGBM RMSE" fill="#10b981" radius={[3, 3, 0, 0]} />
                <Bar dataKey="per_rmse" name="Persistence RMSE" fill="#94a3b8" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">
              Actual vs Predicted on Held-Out Test Split (DEL-01)
            </h2>
            <select value={plotKey} onChange={(e) => setPlotKey(e.target.value)} className="rounded border border-slate-300 px-2 py-1 text-xs">
              {sampleKeys.map((k) => <option key={k} value={k}>{k.toUpperCase()}</option>)}
            </select>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={plotSeries}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="timestamp" tickFormatter={(v) => v?.slice(11, 16)} tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="actual" name="Actual (Test)" stroke="#0f172a" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="xgboost" name="XGBoost" stroke="#0284c7" strokeWidth={1.8} dot={false} />
                <Line type="monotone" dataKey="lightgbm" name="LightGBM" stroke="#10b981" strokeWidth={1.6} strokeDasharray="4 4" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Full Test Metrics Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-900">
            Held-Out Test Metrics ({filteredMetrics.length} rows)
          </h2>
        </div>
        <div className="max-h-96 overflow-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="sticky top-0 bg-slate-50 text-left font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Pollutant</th>
                <th className="px-4 py-2.5">Horizon</th>
                <th className="px-4 py-2.5">Model</th>
                <th className="px-4 py-2.5">MAE</th>
                <th className="px-4 py-2.5">RMSE</th>
                <th className="px-4 py-2.5">R²</th>
                <th className="px-4 py-2.5">Test Samples</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-mono">
              {filteredMetrics.map((m, i) => (
                <tr key={i} className="hover:bg-slate-50">
                  <td className="px-4 py-2 font-sans font-semibold uppercase text-slate-800">{m.pollutant}</td>
                  <td className="px-4 py-2 text-slate-700">+{m.horizon}h</td>
                  <td className="px-4 py-2 font-sans font-medium capitalize text-slate-800">{m.model}</td>
                  <td className="px-4 py-2 text-slate-900">{m.mae.toFixed(3)}</td>
                  <td className="px-4 py-2 text-slate-900">{m.rmse.toFixed(3)}</td>
                  <td className={`px-4 py-2 font-bold ${m.r2 >= 0.7 ? "text-emerald-700" : m.r2 >= 0.4 ? "text-amber-700" : "text-slate-600"}`}>
                    {m.r2.toFixed(3)}
                  </td>
                  <td className="px-4 py-2 text-slate-500">{m.n_test?.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
