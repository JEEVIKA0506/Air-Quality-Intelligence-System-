import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { SimulationProvider } from "./hooks/useSimulation";
import DashboardLayout from "./layouts/DashboardLayout";
import AiForecasting from "./pages/AiForecasting";
import AlertCentre from "./pages/AlertCentre";
import AnomalyDetection from "./pages/AnomalyDetection";
import ExecutiveOverview from "./pages/ExecutiveOverview";
import ExplainableAi from "./pages/ExplainableAi";
import GeographicMonitoring from "./pages/GeographicMonitoring";
import HistoricalAnalytics from "./pages/HistoricalAnalytics";
import LiveMonitoring from "./pages/LiveMonitoring";
import ModelPerformance from "./pages/ModelPerformance";

export default function App() {
  return (
    <SimulationProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<DashboardLayout />}>
            <Route path="/" element={<ExecutiveOverview />} />
            <Route path="/map" element={<GeographicMonitoring />} />
            <Route path="/monitoring" element={<LiveMonitoring />} />
            <Route path="/forecasting" element={<AiForecasting />} />
            <Route path="/anomalies" element={<AnomalyDetection />} />
            <Route path="/explainability" element={<ExplainableAi />} />
            <Route path="/alerts" element={<AlertCentre />} />
            <Route path="/performance" element={<ModelPerformance />} />
            <Route path="/analytics" element={<HistoricalAnalytics />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </SimulationProvider>
  );
}
