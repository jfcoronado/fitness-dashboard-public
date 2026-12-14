import { ChevronRight, type LucideIcon } from "lucide-react";
import { useState } from "react";
import type { DatedPoint, Point, Series } from "./api";
import { ChartCard, TrendChart } from "./charts";
import { SETTINGS } from "./nav";
import { Link } from "./router";

// How far back the charts reach from the end of the selected week.
const RANGES = [
  { id: "1m", label: "1M", text: "last month", days: 30 },
  { id: "3m", label: "3M", text: "last 3 months", days: 91 },
  { id: "6m", label: "6M", text: "last 6 months", days: 182 },
  { id: "1y", label: "1Y", text: "last year", days: 365 },
  { id: "all", label: "All", text: "all time", days: null },
] as const;
export type RangeId = (typeof RANGES)[number]["id"];
// One range for every page, remembered in this browser.
const RANGE_KEY = "charts.range";

function savedRange(): RangeId {
  try {
    const saved = localStorage.getItem(RANGE_KEY);
    if (RANGES.some((r) => r.id === saved)) return saved as RangeId;
  } catch {
    // Storage can be blocked (private browsing); the default is fine.
  }
  return "3m";
}

const day = (iso: string) => new Date(`${iso}T12:00:00`);

/** Items dated inside the range that ends on the selected week's Sunday. */
export function withinRange<T extends { date: string }>(items: T[], weekStart: string, days: number | null): T[] {
  if (days === null) return items;
  const end = day(weekStart);
  end.setDate(end.getDate() + 6);
  const start = new Date(end.getTime() - days * 86_400_000);
  return items.filter((item) => day(item.date) > start);
}

/** Points inside the range, labelled for the axis (with the year once it spans many months). */
export function inRange(points: DatedPoint[], weekStart: string, days: number | null): Point[] {
  const long = days === null || days > 182;
  return withinRange(points, weekStart, days).map((p) => ({
    label: day(p.date).toLocaleDateString("en-US", long ? { month: "short", day: "numeric", year: "2-digit" } : { month: "short", day: "numeric" }),
    value: p.value,
  }));
}

/** The chart range chosen on any page, with its description ("last 3 months"). */
export function useChartRange() {
  const [range, setRangeState] = useState<RangeId>(savedRange);
  const setRange = (id: RangeId) => {
    setRangeState(id);
    try {
      localStorage.setItem(RANGE_KEY, id);
    } catch {
      // Not remembered; it still applies now.
    }
  };
  const { days, text } = RANGES.find((r) => r.id === range)!;
  return { range, setRange, days, text };
}

export function RangePicker({ value, onChange }: { value: RangeId; onChange: (id: RangeId) => void }) {
  return (
    <div role="radiogroup" aria-label="Chart range" className="flex rounded-full border border-line bg-surface p-0.5 shadow-sm">
      {RANGES.map((r) => (
        <button
          key={r.id}
          type="button"
          role="radio"
          aria-checked={value === r.id}
          onClick={() => onChange(r.id)}
          className={`tabular rounded-full px-2.5 py-1 text-xs font-semibold transition-colors focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none sm:px-3 ${
            value === r.id ? "bg-accent text-on-accent" : "text-muted hover:text-ink"
          }`}
        >
          {r.label}
        </button>
      ))}
    </div>
  );
}

/** Points to Settings for what a page does not do itself (connecting, syncing, importing). */
export function SettingsCard({ icon: Icon, title, text }: { icon: LucideIcon; title: string; text: string }) {
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4 shadow-sm sm:flex-row sm:items-center">
      <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
        <Icon className="size-5" />
      </div>
      <div className="flex-1">
        <p className="text-sm font-semibold">{title}</p>
        <p className="text-xs text-muted">{text}</p>
      </div>
      <Link to={SETTINGS.path} className="inline-flex shrink-0 items-center gap-1.5 text-sm font-semibold text-accent hover:opacity-90">
        Open Settings <ChevronRight className="size-4" />
      </Link>
    </section>
  );
}

/** One chart card per series, limited to the chosen range; `goals` draws a target line by series id. */
export function TrendCards({ series, week, days, rangeText, goals = {} }: { series: Series[]; week: string; days: number | null; rangeText: string; goals?: Record<string, number> }) {
  return series.map((s) => (
    <ChartCard key={s.id} title={s.title} subtitle={`${goals[s.id] !== undefined ? `Daily, goal ${goals[s.id]}${s.unit ? ` ${s.unit}` : ""}` : "Daily"} · ${rangeText}`}>
      <TrendChart id={s.id} data={inRange(s.points, week, days)} unit={s.unit} goal={goals[s.id]} />
    </ChartCard>
  ));
}
