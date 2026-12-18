import React, { useEffect, useState } from "react";
import { CircleMarker, MapContainer, Popup, TileLayer } from "react-leaflet";
import { MapPin, Radio, ShieldCheck } from "lucide-react";
import { AqiBadge, ErrorState, LoadingState } from "../components/UiStates";
import { useSimulation } from "../hooks/useSimulation";
import airsenseApi from "../services/api";
import { formatSimTime, getAqiMeta } from "../services/formatters";

export default function GeographicMonitoring() {
  const { selectedStation, selectStation, refreshTick } = useSimulation();
  const [observations, setObservations] = useState([]);
  const [cityFilter, setCityFilter] = useState("ALL");
  const [stationFilter, setStationFilter] = useState("ALL");
  const [focused, setFocused] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    try {
      setError(null);
      const res = await airsenseApi.getCurrentMonitoring();
      const list = res.observations || [];
      setObservations(list);
      const currentMatch =
        list.find((s) => s.station_id === (focused?.station_id || selectedStation)) || list[0];
      if (currentMatch) setFocused(currentMatch);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to fetch station map data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [refreshTick]);

  if (loading && observations.length === 0) {
    return <LoadingState label="Loading India Monitoring Network..." />;
  }
  if (error) return <ErrorState message={error} onRetry={load} />;

  const cities = ["ALL", ...Array.from(new Set(observations.map((o) => o.city))).sort()];
  const filtered = observations.filter((o) => {
    if (cityFilter !== "ALL" && o.city !== cityFilter) return false;
    if (stationFilter !== "ALL" && o.station_id !== stationFilter) return false;
    return true;
  });

  const active = focused || filtered[0] || observations[0];

  return (
    <div className="space-y-6">
      {/* Header & Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">
            Geographic Monitoring — India Network
          </h1>
          <p className="text-xs text-slate-500">
            15 simulated monitoring stations across 5 Indian cities · Click any marker to inspect telemetry &amp; 6h prediction status
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={cityFilter}
            onChange={(e) => {
              setCityFilter(e.target.value);
              setStationFilter("ALL");
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            {cities.map((c) => (
              <option key={c} value={c}>
                {c === "ALL" ? "All Cities (5)" : c}
              </option>
            ))}
          </select>

          <select
            value={stationFilter}
            onChange={(e) => {
              setStationFilter(e.target.value);
              const found = observations.find((o) => o.station_id === e.target.value);
              if (found) {
                setFocused(found);
                selectStation(found.station_id);
              }
            }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700"
          >
            <option value="ALL">All Stations ({filtered.length})</option>
            {observations
              .filter((o) => cityFilter === "ALL" || o.city === cityFilter)
              .map((o) => (
                <option key={o.station_id} value={o.station_id}>
                  {o.station_id} — {o.station_name}
                </option>
              ))}
          </select>
        </div>
      </div>

      {/* Map + Selected Station Detail Card */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5 text-xs">
            <span className="font-semibold text-slate-700">Interactive Simulated Station Map</span>
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
              <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Good/Sat</span>
              <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Moderate</span>
              <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-orange-500" /> Poor</span>
              <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-red-500" /> Very Poor/Severe</span>
            </div>
          </div>

          <div className="h-[460px] w-full">
            <MapContainer center={[20.2, 78.5]} zoom={5} className="h-full w-full">
              <TileLayer
                attribution='&copy; OpenStreetMap contributors'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              {filtered.map((st) => {
                const meta = getAqiMeta(st.aqi_category);
                const isSelected = active?.station_id === st.station_id;
                return (
                  <CircleMarker
                    key={st.station_id}
                    center={[st.latitude, st.longitude]}
                    radius={isSelected ? 12 : 9}
                    pathOptions={{
                      color: isSelected ? "#0f172a" : "#ffffff",
                      weight: isSelected ? 3 : 2,
                      fillColor: meta.hex,
                      fillOpacity: 0.88,
                    }}
                    eventHandlers={{
                      click: () => {
                        setFocused(st);
                        selectStation(st.station_id);
                      },
                    }}
                  >
                    <Popup>
                      <div className="min-w-[190px] text-xs">
                        <div className="font-bold text-slate-900">{st.station_name}</div>
                        <div className="text-slate-500">{st.station_id} · {st.city}</div>
                        <div className="mt-1.5 space-y-0.5">
                          <div>Simulated AQI: <strong>{st.aqi_value !== null ? Math.round(st.aqi_value) : "Invalid"}</strong> ({st.aqi_category})</div>
                          <div>PM2.5: <strong>{st.pm25 ?? "—"}</strong> µg/m³ · PM10: <strong>{st.pm10 ?? "—"}</strong> µg/m³</div>
                          <div>6h Forecast: <strong>{st.predicted_aqi_6h !== null ? Math.round(st.predicted_aqi_6h) : "—"}</strong> ({st.predicted_aqi_6h_category})</div>
                        </div>
                      </div>
                    </Popup>
                  </CircleMarker>
                );
              })}
            </MapContainer>
          </div>
        </div>

        {/* Station Detail Panel */}
        <div className="space-y-4">
          {active && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-800">
                    <Radio className="h-3 w-3" /> Simulated Station
                  </span>
                  <h2 className="mt-2 text-base font-bold text-slate-900">{active.station_name}</h2>
                  <p className="text-xs text-slate-500">
                    {active.station_id} · {active.city} ({active.zone_type?.replace("_", " ")})
                  </p>
                </div>
                <MapPin className="h-5 w-5 text-sky-600" />
              </div>

              <div className="mt-4 flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 p-3">
                <div>
                  <div className="text-[11px] font-medium text-slate-500">Current Simulated AQI</div>
                  <div className="font-mono text-2xl font-bold text-slate-900">
                    {active.aqi_value !== null ? Math.round(active.aqi_value) : "Invalid"}
                  </div>
                </div>
                <AqiBadge category={active.aqi_category} />
              </div>

              <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg border border-slate-100 p-2.5">
                  <div className="text-slate-500">PM2.5</div>
                  <div className="mt-0.5 font-mono text-base font-bold text-slate-900">
                    {active.pm25 !== null ? `${active.pm25} µg/m³` : "Missing"}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-100 p-2.5">
                  <div className="text-slate-500">PM10</div>
                  <div className="mt-0.5 font-mono text-base font-bold text-slate-900">
                    {active.pm10 !== null ? `${active.pm10} µg/m³` : "Missing"}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-100 p-2.5">
                  <div className="text-slate-500">Last Observation</div>
                  <div className="mt-0.5 font-mono text-xs font-semibold text-slate-800">
                    {formatSimTime(active.timestamp)}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-100 p-2.5">
                  <div className="text-slate-500">6h Prediction Status</div>
                  <div className="mt-0.5 text-xs font-semibold text-sky-700">
                    {active.predicted_aqi_6h !== null
                      ? `${Math.round(active.predicted_aqi_6h)} (${active.predicted_aqi_6h_category})`
                      : active.predicted_aqi_6h_category}
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs">
                <span className="flex items-center gap-1 text-slate-500">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  Quality Flag:
                </span>
                <span className="font-mono font-semibold text-slate-800">{active.data_quality_flag}</span>
              </div>
            </div>
          )}

          {/* Station Directory List */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Station Directory ({filtered.length})
            </h3>
            <div className="max-h-52 space-y-1.5 overflow-y-auto pr-1">
              {filtered.map((st) => (
                <button
                  key={st.station_id}
                  onClick={() => {
                    setFocused(st);
                    selectStation(st.station_id);
                  }}
                  className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition ${
                    active?.station_id === st.station_id
                      ? "bg-sky-50 ring-1 ring-sky-300"
                      : "hover:bg-slate-50"
                  }`}
                >
                  <div>
                    <div className="font-semibold text-slate-800">{st.station_id} · {st.city}</div>
                    <div className="text-[11px] text-slate-500">{st.station_name}</div>
                  </div>
                  <AqiBadge category={st.aqi_category} value={st.aqi_value} />
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
