"use client";

import { useTheme } from "next-themes";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { TimeseriesPoint } from "@/lib/api";
import { formatNumber } from "@/lib/format";

// Validated categorical palette (light / dark steps). SVG attributes can't read CSS vars reliably.
const PALETTE = {
  light: {
    s1: "#2a78d6", s2: "#eb6834", s3: "#1baf7a", denied: "#e34948", would: "#eda100", error: "#6250d6",
    grid: "#e5e5e5", axis: "#737373", text: "#171717", surface: "#ffffff",
  },
  dark: {
    s1: "#3987e5", s2: "#d95926", s3: "#199e70", denied: "#e66767", would: "#c98500", error: "#9085e9",
    grid: "#2e2e2e", axis: "#a3a3a3", text: "#fafafa", surface: "#1c1c1c",
  },
};

export function usePalette() {
  const { resolvedTheme } = useTheme();
  return resolvedTheme === "dark" ? PALETTE.dark : PALETTE.light;
}

export interface SeriesDef {
  key: keyof Omit<TimeseriesPoint, "bucket">;
  label: string;
  color: "s1" | "s2" | "s3" | "denied" | "would" | "error";
}

function bucketLabel(v: string, bucket: "hour" | "day"): string {
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return v;
  return bucket === "hour"
    ? d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function TimeseriesChart({
  data,
  series,
  bucket,
  title,
  height = 200,
}: {
  data: TimeseriesPoint[];
  series: SeriesDef[];
  bucket: "hour" | "day";
  title: string;
  height?: number;
}) {
  const c = usePalette();
  return (
    <figure className="w-full">
      <figcaption className="sr-only">{title}</figcaption>
      <div style={{ height }} className="w-full" role="img" aria-label={`${title} chart; switch to the table view for values`}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -16 }}>
            <CartesianGrid stroke={c.grid} vertical={false} />
            <XAxis
              dataKey="bucket"
              tickFormatter={(v: string) => bucketLabel(v, bucket)}
              stroke={c.axis}
              tick={{ fontSize: 11, fill: c.axis }}
              tickLine={false}
              minTickGap={24}
            />
            <YAxis allowDecimals={false} stroke={c.axis} tick={{ fontSize: 11, fill: c.axis }} tickLine={false} axisLine={false} />
            <Tooltip
              contentStyle={{ background: c.surface, border: `1px solid ${c.grid}`, borderRadius: 8, fontSize: 12, color: c.text }}
              labelStyle={{ color: c.text }}
              labelFormatter={(v) => {
                const d = new Date(String(v));
                return Number.isNaN(d.getTime()) ? String(v) : d.toLocaleString();
              }}
              formatter={(v) => formatNumber(Number(v))}
            />
            <Legend iconType="plainline" wrapperStyle={{ fontSize: 12, color: c.text }} />
            {series.map((s) => (
              <Line
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.label}
                stroke={c[s.color]}
                strokeWidth={2}
                dot={data.length === 1 ? { r: 4 } : false}
                activeDot={{ r: 4, stroke: c.surface, strokeWidth: 2 }}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

/** Tiny inline sparkline (no axes); decorative, values are in the tile text. */
export function Sparkline({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2) return null;
  const w = 80;
  const h = 24;
  const max = Math.max(...values, 1);
  const step = w / (values.length - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(h - 2 - (v / max) * (h - 4)).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h} className={className} aria-hidden>
      <polyline points={pts} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}
