import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  timeout: 25000,
});

export const airsenseApi = {
  getOverview: (params = {}) => api.get("/api/overview", { params }).then((r) => r.data),
  getLocations: (params = {}) => api.get("/api/locations", { params }).then((r) => r.data),
  getCurrentMonitoring: (params = {}) => api.get("/api/monitoring/current", { params }).then((r) => r.data),
  getMonitoringHistory: (params = {}) => api.get("/api/monitoring/history", { params }).then((r) => r.data),
  getForecast: (params = {}) => api.get("/api/forecast", { params }).then((r) => r.data),
  getPollutantForecasts: (params = {}) => api.get("/api/forecast/pollutants", { params }).then((r) => r.data),
  getAqiBreakdown: (params = {}) => api.get("/api/aqi", { params }).then((r) => r.data),
  getAnomalies: (params = {}) => api.get("/api/anomalies", { params }).then((r) => r.data),
  getAlerts: (params = {}) => api.get("/api/alerts", { params }).then((r) => r.data),
  acknowledgeAlert: (id) => api.post(`/api/alerts/${id}/acknowledge`).then((r) => r.data),
  resolveAlert: (id) => api.post(`/api/alerts/${id}/resolve`).then((r) => r.data),
  getAnalyticsTrends: (params = {}) => api.get("/api/analytics/trends", { params }).then((r) => r.data),
  exportCsvUrl: (params = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "")
    ).toString();
    const base = import.meta.env.VITE_API_BASE_URL || "";
    return `${base}/api/analytics/export${qs ? `?${qs}` : ""}`;
  },
  getModelPerformance: (params = {}) => api.get("/api/model/performance", { params }).then((r) => r.data),
  getExplainability: (params = {}) => api.get("/api/model/explainability", { params }).then((r) => r.data),
  getSimulationStatus: () => api.get("/api/simulation/status").then((r) => r.data),
  triggerSimulationScenario: (payload) => api.post("/api/simulation/scenario", payload).then((r) => r.data),
  updateSimulationConfig: (payload) => api.post("/api/simulation/config", payload).then((r) => r.data),
  pauseSimulation: () => api.post("/api/simulation/pause").then((r) => r.data),
  resumeSimulation: () => api.post("/api/simulation/resume").then((r) => r.data),
  resetSimulation: () => api.post("/api/simulation/reset").then((r) => r.data),
};

export default airsenseApi;
