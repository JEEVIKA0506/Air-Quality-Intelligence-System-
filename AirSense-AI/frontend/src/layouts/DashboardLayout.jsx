import React, { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  AlertOctagon,
  BarChart3,
  Bell,
  BrainCircuit,
  Gauge,
  LayoutDashboard,
  MapPin,
  Menu,
  TrendingUp,
  Wind,
  X,
} from "lucide-react";
import SimulationControlBar from "../components/SimulationControlBar";

const NAV_ITEMS = [
  { to: "/", label: "Executive Overview", icon: LayoutDashboard },
  { to: "/map", label: "Geographic Monitoring", icon: MapPin },
  { to: "/monitoring", label: "Live Monitoring", icon: Activity },
  { to: "/forecasting", label: "AI Forecasting", icon: TrendingUp },
  { to: "/anomalies", label: "Anomaly Detection", icon: AlertOctagon },
  { to: "/explainability", label: "Explainable AI (SHAP)", icon: BrainCircuit },
  { to: "/alerts", label: "Alert Centre", icon: Bell },
  { to: "/performance", label: "Model Performance", icon: Gauge },
  { to: "/analytics", label: "Historical Analytics", icon: BarChart3 },
];

export default function DashboardLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);

  const SidebarContent = () => (
    <div className="flex h-full flex-col bg-navy-900 text-slate-200">
      {/* Brand */}
      <div className="flex items-center justify-between border-b border-navy-700 px-5 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-500/20 text-sky-400 ring-1 ring-sky-400/30">
            <Wind className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">AirSense AI</div>
            <div className="text-[11px] font-medium text-amber-400">SIMULATION PILOT v1.0</div>
          </div>
        </div>
        <button
          onClick={() => setMobileOpen(false)}
          className="rounded p-1 text-slate-400 hover:bg-navy-800 lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Nav Links */}
      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
        <div className="px-2 pb-2 text-[10px] font-semibold uppercase tracking-widest text-slate-400">
          Platform Modules
        </div>
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2.5 text-xs font-medium transition ${
                isActive
                  ? "bg-sky-500/15 text-sky-300 ring-1 ring-sky-400/25"
                  : "text-slate-300 hover:bg-navy-800 hover:text-white"
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      {/* Pilot Disclaimer Footer */}
      <div className="border-t border-navy-700 bg-navy-950/60 p-4 text-[11px] leading-relaxed text-slate-400">
        <div className="font-semibold text-amber-400">Stage 1: Synthetic Data Only</div>
        <p className="mt-1">
          No external APIs connected. CPCB AQI, XGBoost/LightGBM forecasts, Isolation Forest &amp; SHAP run on synthetic Indian city profiles.
        </p>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">
        <div className="sticky top-0 h-screen">
          <SidebarContent />
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-900/60" onClick={() => setMobileOpen(false)} />
          <div className="relative w-64 max-w-xs">
            <SidebarContent />
          </div>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center border-b border-slate-200 bg-navy-900 px-4 py-2 text-white lg:hidden">
          <button onClick={() => setMobileOpen(true)} className="mr-3 rounded p-1 hover:bg-navy-800">
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-bold">AirSense AI · Simulation Pilot</span>
        </div>

        <SimulationControlBar />

        <main className="flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
