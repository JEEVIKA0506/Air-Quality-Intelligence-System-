import React from "react";
import { AlertTriangle, Inbox, Loader2 } from "lucide-react";
import { getAqiMeta, getSeverityStyle } from "../services/formatters";

export function LoadingState({ label = "Loading synthetic environmental data..." }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-slate-200 bg-white p-12 text-slate-500 shadow-sm">
      <Loader2 className="mb-3 h-7 w-7 animate-spin text-sky-600" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function ErrorState({ message = "Failed to load data from backend.", onRetry }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-red-200 bg-red-50/70 p-8 text-center">
      <AlertTriangle className="mb-2 h-7 w-7 text-red-600" />
      <p className="text-sm font-semibold text-red-800">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-3 rounded-lg bg-red-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-red-700"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title = "No records available", subtitle = "Try adjusting filters or advancing the simulation." }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
      <Inbox className="mb-2 h-7 w-7 text-slate-400" />
      <p className="text-sm font-semibold text-slate-700">{title}</p>
      <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
    </div>
  );
}

export function AqiBadge({ category, value }) {
  const meta = getAqiMeta(category);
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${meta.bg} ${meta.text} ${meta.border}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      {value !== undefined && value !== null ? `${Math.round(value)} · ` : ""}
      {category || "Insufficient Data"}
    </span>
  );
}

export function SeverityBadge({ severity }) {
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${getSeverityStyle(severity)}`}>
      {severity || "low"}
    </span>
  );
}

export function KpiCard({ title, value, unit, subtitle, badge, icon: Icon, accent = "slate" }) {
  const accents = {
    slate: "border-slate-200",
    sky: "border-sky-200",
    emerald: "border-emerald-200",
    amber: "border-amber-200",
    red: "border-red-200",
  };

  return (
    <div className={`rounded-xl border ${accents[accent] || accents.slate} bg-white p-4 shadow-sm`}>
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-500">{title}</span>
        {Icon && (
          <div className="rounded-lg bg-slate-100 p-1.5 text-slate-600">
            <Icon className="h-4 w-4" />
          </div>
        )}
      </div>
      <div className="mt-2 flex items-baseline gap-1.5">
        <span className="font-mono text-2xl font-bold tracking-tight text-slate-900">
          {value !== null && value !== undefined ? value : "—"}
        </span>
        {unit && <span className="text-xs font-medium text-slate-500">{unit}</span>}
      </div>
      <div className="mt-2 flex items-center justify-between gap-2">
        {subtitle && <span className="text-xs text-slate-500 truncate">{subtitle}</span>}
        {badge}
      </div>
    </div>
  );
}
