import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ReferenceArea, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import type { Point } from "./api";

const axis = { stroke: "var(--color-muted)", fontSize: 11, tickLine: false, axisLine: false } as const;
// Compact ticks so 4-digit values (calories) fit the axis on a phone: 1800 -> "1.8k".
const compact = (value: number) => (Math.abs(value) >= 1000 ? `${+(value / 1000).toFixed(2)}k` : `${value}`);

function ChartTooltip({ active, payload, label, unit }: { active?: boolean; payload?: { value: number }[]; label?: string; unit: string }) {
  if (!active || !payload?.length || payload[0].value == null) return null;
  return (
    <div className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs shadow-lg">
      <div className="text-muted">{label}</div>
      <div className="tabular font-semibold">
        {payload[0].value.toLocaleString("en-US", { maximumFractionDigits: 1 })} {unit}
      </div>
    </div>
  );
}

export function ChartCard({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-surface p-4 shadow-sm">
      <div className="mb-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
      </div>
      <div className="h-48 sm:h-56">{children}</div>
    </section>
  );
}

function Empty() {
  return <div className="grid h-full place-items-center text-sm text-muted">No data for this period</div>;
}

export function WeightChart({ data, goal }: { data: Point[]; goal: number }) {
  return <TrendChart data={data} unit="lb" goal={goal} />;
}

/** About four evenly spaced round ticks (steps of 1, 2, 2.5 or 5 × 10^n) around [lo, hi]. */
function niceTicks(lo: number, hi: number): { ticks: number[]; decimals: number } {
  // A floor on the span keeps nearly flat lines flat (22.50 → 22.53 is not worth 2-decimal ticks).
  const minSpan = Math.max(Math.abs(hi) * 0.02, 2);
  if (hi - lo < minSpan) {
    const mid = (hi + lo) / 2;
    [lo, hi] = [mid - minSpan / 2, mid + minSpan / 2];
  }
  const span = hi - lo;
  const raw = span / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw)!;
  // Counts (steps, minutes) never go below zero, so neither does their axis.
  const start = Math.max(Math.floor((lo - span * 0.1) / step) * step, lo >= 0 ? 0 : -Infinity);
  const end = Math.ceil((hi + span * 0.1) / step) * step;
  const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9) + (Math.abs(step / power - 2.5) < 1e-6 ? 1 : 0));
  const ticks: number[] = [];
  for (let v = start; v <= end + step / 2; v += step) ticks.push(+v.toFixed(decimals));
  return { ticks, decimals };
}

/** A line over time with a soft fill; `goal` draws a dashed target line and keeps it in view. */
export function TrendChart({ data, unit, goal, band, id = "trend" }: { data: Point[]; unit: string; goal?: number; band?: [number, number]; id?: string }) {
  if (!data.some((p) => p.value !== null)) return <Empty />;
  const values = data.flatMap((p) => (p.value === null ? [] : [p.value]));
  const { ticks, decimals } = niceTicks(
    Math.min(...values, goal ?? Infinity, band?.[0] ?? Infinity),
    Math.max(...values, goal ?? -Infinity, band?.[1] ?? -Infinity),
  );
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
        <defs>
          <linearGradient id={`${id}Fill`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-accent)" stopOpacity={0.28} />
            <stop offset="100%" stopColor="var(--color-accent)" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke="var(--color-line)" />
        <XAxis dataKey="label" {...axis} interval="preserveStartEnd" minTickGap={24} />
        <YAxis
          {...axis}
          width={44}
          ticks={ticks}
          domain={[ticks[0], ticks[ticks.length - 1]]}
          tickFormatter={(v: number) => (Math.abs(v) >= 1000 ? compact(v) : v.toFixed(decimals))}
        />
        <Tooltip content={<ChartTooltip unit={unit} />} cursor={{ stroke: "var(--color-line)" }} />
        {band && <ReferenceArea y1={band[0]} y2={band[1]} fill="var(--color-accent)" fillOpacity={0.12} />}
        {goal !== undefined && (
          <ReferenceLine y={goal} stroke="var(--color-muted)" strokeDasharray="4 4" label={{ value: `Goal ${goal}`, position: "insideBottomRight", fill: "var(--color-muted)", fontSize: 11 }} />
        )}
        <Area type="monotone" dataKey="value" stroke="var(--color-accent)" strokeWidth={2.5} fill={`url(#${id}Fill)`} connectNulls
          // Dots only while they stay readable; a long daily series reads better as a line.
          dot={data.length <= 40 ? { r: 3, fill: "var(--color-accent)", strokeWidth: 0 } : false} activeDot={{ r: 5 }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

/** Bars; `highlightLast` dims all but the last bar (the selected week in a weekly series). */
export function BarsChart({ data, unit, band, highlightLast = false }: { data: Point[]; unit: string; band?: [number, number]; highlightLast?: boolean }) {
  if (!data.some((p) => p.value)) return <Empty />;
  // Keep the target band in view even on days below it.
  const { ticks, decimals } = niceTicks(0, Math.max(...data.map((p) => p.value ?? 0), band ? band[1] : 0));
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--color-line)" />
        <XAxis dataKey="label" {...axis} interval="preserveStartEnd" minTickGap={16} />
        <YAxis
          {...axis}
          width={44}
          ticks={ticks}
          domain={[0, ticks[ticks.length - 1]]}
          tickFormatter={(v: number) => (Math.abs(v) >= 1000 ? compact(v) : v.toFixed(decimals))}
        />
        <Tooltip content={<ChartTooltip unit={unit} />} cursor={{ fill: "var(--color-line)", fillOpacity: 0.5 }} />
        {band && <ReferenceArea y1={band[0]} y2={band[1]} fill="var(--color-accent)" fillOpacity={0.12} />}
        <Bar dataKey="value" fill="var(--color-accent)" radius={[6, 6, 2, 2]} maxBarSize={34}>
          {data.map((point, i) => (
            <Cell key={point.label} fillOpacity={highlightLast && i < data.length - 1 ? 0.4 : 1} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

type XY = { x: number; y: number; label: string };

function ScatterTooltip({ active, payload, xUnit, yUnit }: { active?: boolean; payload?: { payload: XY }[]; xUnit: string; yUnit: string }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs shadow-lg">
      <div className="text-muted">{p.label}</div>
      <div className="tabular font-semibold">
        {p.y.toLocaleString("en-US", { maximumFractionDigits: 1 })} {yUnit} at {p.x.toLocaleString("en-US", { maximumFractionDigits: 1 })} {xUnit}
      </div>
    </div>
  );
}

/** One dot per item (e.g. a ride at the weight of that day), to see whether two values move together. */
export function DotsChart({ data, xUnit, yUnit }: { data: XY[]; xUnit: string; yUnit: string }) {
  if (data.length === 0) return <Empty />;
  const xs = niceTicks(Math.min(...data.map((d) => d.x)), Math.max(...data.map((d) => d.x)));
  const ys = niceTicks(Math.min(...data.map((d) => d.y)), Math.max(...data.map((d) => d.y)));
  const format = (decimals: number) => (v: number) => (Math.abs(v) >= 1000 ? compact(v) : v.toFixed(decimals));
  return (
    <ResponsiveContainer width="100%" height="100%">
      <ScatterChart margin={{ top: 4, right: 8, left: -12, bottom: 0 }}>
        <CartesianGrid stroke="var(--color-line)" />
        <XAxis type="number" dataKey="x" {...axis} ticks={xs.ticks} domain={[xs.ticks[0], xs.ticks[xs.ticks.length - 1]]} tickFormatter={format(xs.decimals)} />
        <YAxis type="number" dataKey="y" {...axis} width={44} ticks={ys.ticks} domain={[ys.ticks[0], ys.ticks[ys.ticks.length - 1]]} tickFormatter={format(ys.decimals)} />
        <Tooltip content={<ScatterTooltip xUnit={xUnit} yUnit={yUnit} />} cursor={{ stroke: "var(--color-line)" }} />
        <Scatter data={data} fill="var(--color-accent)" fillOpacity={0.7} />
      </ScatterChart>
    </ResponsiveContainer>
  );
}
