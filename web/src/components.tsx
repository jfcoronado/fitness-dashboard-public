import { ArrowDownRight, ArrowUpRight, CalendarClock, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { type Metric, SignInRequired, type WeekFields, formatNumber } from "./api";

export type WeekOption = WeekFields["weeks"][number];

/** Loads a page's data for a week; keeps showing the last data while the next week loads. */
export function useWeekData<T extends WeekFields>(fetcher: (week?: string) => Promise<T>) {
  const [week, setWeek] = useState<string | undefined>();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // Bumped to load the same week again after a change (an entry added or deleted).
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    fetcher(week)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        setError(null);
      })
      .catch((e) => {
        // 401 is handled globally (back to the sign-in screen).
        if (!cancelled && !(e instanceof SignInRequired)) setError(String(e.message ?? e));
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [week, fetcher, version]);

  const weekLabel = data?.weeks.find((w) => w.value === data.week)?.label;
  const isCurrent = !!data && data.week === data.currentWeek;
  const subtitle = data ? (isCurrent ? `This week · ${weekLabel}` : weekLabel) : undefined;
  const reload = () => setVersion((v) => v + 1);
  return { data, error, loading, setWeek, isCurrent, subtitle, reload };
}

/** Previous / next week buttons around a native <select> (the iOS wheel picker on iPhone). */
export function WeekNav({ weeks, value, onChange }: { weeks: WeekOption[]; value: string; onChange: (w: string) => void }) {
  const index = weeks.findIndex((w) => w.value === value); // newest first
  const older = weeks[index + 1];
  const newer = index > 0 ? weeks[index - 1] : undefined;
  const button =
    "grid size-9 place-items-center rounded-full border border-line bg-surface text-muted shadow-sm hover:text-ink disabled:opacity-35 disabled:hover:text-muted focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none";
  return (
    <div className="flex items-center gap-1.5">
      <button type="button" className={button} disabled={!older} onClick={() => older && onChange(older.value)} title="Previous week">
        <ChevronLeft className="size-4" />
        <span className="sr-only">Previous week</span>
      </button>
      <label className="relative hidden items-center sm:flex">
        <span className="sr-only">Week</span>
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="tabular appearance-none rounded-full border border-line bg-surface py-2 pr-8 pl-3.5 text-[13px] font-medium shadow-sm outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {weeks.map((w) => (
            <option key={w.value} value={w.value}>
              {w.label}
            </option>
          ))}
        </select>
        <ChevronDown className="pointer-events-none absolute right-2.5 size-4 text-muted" />
      </label>
      {/* On phones the subtitle already shows the week; the calendar button opens the same picker. */}
      <label className={`${button} relative sm:hidden`} title="Choose week">
        <CalendarClock className="size-4" />
        <span className="sr-only">Choose week</span>
        <select value={value} onChange={(e) => onChange(e.target.value)} className="absolute inset-0 opacity-0">
          {weeks.map((w) => (
            <option key={w.value} value={w.value}>
              {w.label}
            </option>
          ))}
        </select>
      </label>
      <button type="button" className={button} disabled={!newer} onClick={() => newer && onChange(newer.value)} title="Next week">
        <ChevronRight className="size-4" />
        <span className="sr-only">Next week</span>
      </button>
    </div>
  );
}

export function EmptyWeek({
  isCurrent,
  latest,
  onJump,
  hint = "New weigh-ins, rides and meals will show up here as they sync.",
}: {
  isCurrent: boolean;
  latest?: WeekOption;
  onJump: (w: string) => void;
  hint?: string;
}) {
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-dashed border-line bg-surface/60 p-4 sm:flex-row sm:items-center">
      <div className="flex-1">
        <p className="font-semibold">{isCurrent ? "No data yet this week" : "No data for this week"}</p>
        <p className="text-sm text-muted">
          {isCurrent ? hint : "Nothing was recorded these seven days."}
        </p>
      </div>
      {latest && (
        <button
          type="button"
          onClick={() => onJump(latest.value)}
          className="shrink-0 rounded-xl bg-accent-soft px-3.5 py-2 text-sm font-semibold text-accent hover:opacity-90"
        >
          See latest week with data · {latest.label}
        </button>
      )}
    </div>
  );
}

export function MetricCard({ metric }: { metric: Metric }) {
  return (
    <div className="flex flex-col rounded-2xl border border-line bg-surface p-3.5 shadow-sm md:p-4">
      <div className="text-xs font-medium text-muted">{metric.label}</div>
      <div className="tabular mt-1.5 flex items-baseline gap-1">
        {metric.value === null ? (
          <span className="text-2xl font-semibold text-muted/50">—</span>
        ) : (
          <>
            <span className="text-2xl font-semibold tracking-tight md:text-[28px]">{formatNumber(metric.value, metric.decimals)}</span>
            {metric.unit && <span className="text-sm font-medium text-muted">{metric.unit}</span>}
          </>
        )}
      </div>
      <Change metric={metric} />
    </div>
  );
}

/** Change against the previous week, green when it moves the good way. */
function Change({ metric }: { metric: Metric }) {
  const { value, previous, decimals, goodWhen, unit } = metric;
  if (value === null || previous === null) {
    return <div className="mt-1 text-xs text-muted/70">{previous === null ? " " : `Last week ${formatNumber(previous, decimals)}`}</div>;
  }
  const diff = value - previous;
  const step = 10 ** -decimals;
  if (Math.abs(diff) < step / 2) return <div className="mt-1 text-xs text-muted">Same as last week</div>;
  const up = diff > 0;
  const tone = goodWhen === null ? "text-muted" : (goodWhen === "up") === up ? "text-good" : "text-danger";
  const Arrow = up ? ArrowUpRight : ArrowDownRight;
  return (
    // No unit here (the value above has it) so it stays on one line in a phone's half-width card.
    <div className={`tabular mt-1 flex items-center gap-0.5 text-xs font-medium whitespace-nowrap ${tone}`} title={`${formatNumber(diff, decimals)} ${unit} vs last week`}>
      <Arrow className="size-3.5 shrink-0" />
      {formatNumber(Math.abs(diff), decimals)}
      {unit === "%" && "%"}
      <span className="ml-1 font-normal text-muted">vs last wk</span>
    </div>
  );
}

export function Notice({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto mt-12 max-w-md rounded-2xl border border-line bg-surface p-6 text-center shadow-sm">
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 text-sm text-muted">{children}</p>
    </div>
  );
}


/** Placeholder cards while a page loads. */
export function CardsSkeleton({ count = 6 }: { count?: number }) {
  return (
    <div className="grid animate-pulse grid-cols-2 gap-3 lg:grid-cols-3">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="h-24 rounded-2xl bg-line/60" />
      ))}
    </div>
  );
}

/** YYYY-MM-DD of a local date, `offset` days from today. */
export function localDay(offset = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
