import React from "react";
import type { MeasurementPoint } from "../lib/analyticsLocal";

interface Props {
  title: string;
  unit: string;
  points: MeasurementPoint[];
}

export const TrendChart: React.FC<Props> = ({ title, unit, points }) => {
  const ordered = [...points].sort(
    (a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime()
  );

  if (ordered.length === 0) {
    return (
      <div className="lf-card p-5 text-sm text-[var(--lf-text-muted)]">
        No recorded measurements for {title}.
      </div>
    );
  }

  const vals = ordered.map((p) => p.value);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const pad = max === min ? 5 : (max - min) * 0.2;
  const lo = min - pad;
  const hi = max + pad;
  const w = 360;
  const h = 120;

  const coords = ordered.map((pt, i) => {
    const x = ordered.length === 1 ? w / 2 : 20 + (i / (ordered.length - 1)) * (w - 40);
    const y = h - 18 - ((pt.value - lo) / (hi - lo || 1)) * (h - 36);
    return { x, y, pt };
  });

  const canDrawTrendLine = ordered.length >= 3;
  const poly = coords.map((c) => `${c.x},${c.y}`).join(" ");

  return (
    <div className="lf-card p-5 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-[var(--lf-text)]">{title}</h3>
        <span className="text-xs text-[var(--lf-text-muted)]">
          {ordered.length} point{ordered.length === 1 ? "" : "s"} ({unit})
        </span>
      </div>

      <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-32 overflow-visible" role="img" aria-label={`${title} longitudinal chart`}>
        <line x1="16" y1={h - 18} x2={w - 16} y2={h - 18} stroke="currentColor" strokeOpacity="0.12" />
        {canDrawTrendLine && (
          <polyline
            fill="none"
            stroke="#0070C0"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={poly}
          />
        )}
        {coords.map((c) => (
          <g key={c.pt.id}>
            <circle
              cx={c.x}
              cy={c.y}
              r="4.5"
              fill={c.pt.verification_status === "unverified_ocr" ? "#B45309" : "#0070C0"}
              stroke="#FFFFFF"
              strokeWidth="1.5"
            />
            <title>
              {`${c.pt.value} ${c.pt.unit} on ${new Date(c.pt.recorded_at).toLocaleDateString()} (${c.pt.source})`}
            </title>
          </g>
        ))}
      </svg>

      {!canDrawTrendLine && (
        <p className="text-xs text-amber-700 dark:text-amber-300">
          Trend line hidden: at least 3 dated points are required to avoid misleading trend lines.
        </p>
      )}
    </div>
  );
};
