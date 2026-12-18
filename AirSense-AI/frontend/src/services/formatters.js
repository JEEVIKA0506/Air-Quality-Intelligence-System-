export const AQI_META = {
  Good: {
    bg: "bg-emerald-50",
    text: "text-emerald-700",
    border: "border-emerald-200",
    dot: "bg-emerald-500",
    hex: "#10b981",
  },
  Satisfactory: {
    bg: "bg-lime-50",
    text: "text-lime-700",
    border: "border-lime-200",
    dot: "bg-lime-500",
    hex: "#84cc16",
  },
  Moderate: {
    bg: "bg-amber-50",
    text: "text-amber-700",
    border: "border-amber-200",
    dot: "bg-amber-500",
    hex: "#f59e0b",
  },
  Poor: {
    bg: "bg-orange-50",
    text: "text-orange-700",
    border: "border-orange-200",
    dot: "bg-orange-500",
    hex: "#f97316",
  },
  "Very Poor": {
    bg: "bg-red-50",
    text: "text-red-700",
    border: "border-red-200",
    dot: "bg-red-500",
    hex: "#ef4444",
  },
  Severe: {
    bg: "bg-rose-100",
    text: "text-rose-800",
    border: "border-rose-300",
    dot: "bg-rose-600",
    hex: "#be123c",
  },
  "Insufficient Data": {
    bg: "bg-slate-100",
    text: "text-slate-600",
    border: "border-slate-200",
    dot: "bg-slate-400",
    hex: "#94a3b8",
  },
};

export function getAqiMeta(category) {
  return AQI_META[category] || AQI_META["Insufficient Data"];
}

export function getSeverityStyle(severity) {
  switch ((severity || "").toLowerCase()) {
    case "critical":
      return "bg-rose-50 text-rose-700 border-rose-200";
    case "high":
      return "bg-red-50 text-red-700 border-red-200";
    case "moderate":
      return "bg-amber-50 text-amber-700 border-amber-200";
    default:
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
}

export function formatSimTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function formatShortHour(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
