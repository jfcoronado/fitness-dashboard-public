import { Bike, CalendarPlus, Footprints, LoaderCircle, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import {
  type Activity,
  ApiError,
  type PlannedRides as PlannedRidesData,
  SignInRequired,
  deletePlannedRide,
  fetchCardio,
  fetchPlannedRides,
  formatNumber,
  savePlannedRide,
} from "../api";
import { BarsChart, ChartCard, DotsChart } from "../charts";
import { CardsSkeleton, EmptyWeek, MetricCard, Notice, WeekNav, localDay, useWeekData } from "../components";
import { PageBody, PageHeader } from "../layout";
import { SettingsCard, RangePicker, inRange, useChartRange, withinRange } from "../trends";

const sectionTitle = "text-xs font-semibold tracking-wider text-muted uppercase";

export default function Cardio() {
  const { data, error, loading, setWeek, isCurrent, subtitle } = useWeekData(fetchCardio);
  const { range, setRange, days, text: rangeText } = useChartRange();
  const rides = data ? withinRange(data.weightVsRides, data.week, days) : [];

  return (
    <>
      <PageHeader title="Cardio" subtitle={subtitle} actions={data && <WeekNav weeks={data.weeks} value={data.week} onChange={setWeek} />} />
      <PageBody>
        {error ? (
          <Notice title="Could not load data">{error}</Notice>
        ) : !data ? (
          <CardsSkeleton count={8} />
        ) : (
          <div className={`space-y-6 transition-opacity ${loading ? "opacity-60" : ""}`}>
            {!data.hasData && (
              <EmptyWeek
                isCurrent={isCurrent}
                latest={data.weeks.find((w) => w.value === data.latestWeekWithData)}
                onJump={setWeek}
                hint="Rides and runs from Strava will show up here as they sync."
              />
            )}
            <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-4">
              {data.metrics.map((m) => (
                <MetricCard key={m.id} metric={m} />
              ))}
            </div>

            <div className="grid gap-4 lg:grid-cols-5">
              <Activities activities={data.activities} className="lg:col-span-3" />
              <PlannedRides className="lg:col-span-2" />
            </div>

            <section>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className={sectionTitle}>Weekly totals</h2>
                <RangePicker value={range} onChange={setRange} />
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {data.weekly.map((chart) => {
                  const points = inRange(chart.points, data.week, days);
                  if (chart.hideWhenEmpty && !points.some((p) => p.value)) return null;
                  return (
                    <ChartCard key={chart.id} title={chart.title} subtitle={`${chart.unit} per week · ${rangeText}`}>
                      <BarsChart data={points} unit={chart.unit} highlightLast />
                    </ChartCard>
                  );
                })}
                <ChartCard title="Weight vs ride speed" subtitle={`Each ride at that day's weight · ${rangeText}`}>
                  <DotsChart
                    data={rides.flatMap((r) => (r.speed === null ? [] : [{ x: r.weight, y: r.speed, label: r.date }]))}
                    xUnit="lb"
                    yUnit="km/h"
                  />
                </ChartCard>
                <ChartCard title="Weight vs ride power" subtitle={`Each ride at that day's weight · ${rangeText}`}>
                  <DotsChart
                    data={rides.flatMap((r) => (r.watts === null ? [] : [{ x: r.weight, y: r.watts, label: r.date }]))}
                    xUnit="lb"
                    yUnit="W"
                  />
                </ChartCard>
              </div>
            </section>

            <SettingsCard
              icon={RefreshCw}
              title="Connect or sync Strava"
              text="Connecting Strava and Sync now are in Settings."
            />
          </div>
        )}
      </PageBody>
    </>
  );
}

function Activities({ activities, className = "" }: { activities: Activity[]; className?: string }) {
  return (
    <section className={`rounded-2xl border border-line bg-surface p-4 shadow-sm ${className}`}>
      <h2 className={`mb-3 ${sectionTitle}`}>Activities this week</h2>
      {activities.length === 0 ? (
        <p className="text-sm text-muted">No rides or runs this week.</p>
      ) : (
        <ul className="divide-y divide-line">
          {activities.map((a) => (
            <ActivityRow key={a.id} activity={a} />
          ))}
        </ul>
      )}
    </section>
  );
}

function ActivityRow({ activity: a }: { activity: Activity }) {
  const Icon = a.type.includes("Run") ? Footprints : Bike;
  const when = new Date(a.start).toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const main = [
    a.distanceKm !== null && `${formatNumber(a.distanceKm, 1)} km`,
    a.movingMin !== null && duration(a.movingMin),
    a.elevationM && `${formatNumber(a.elevationM, 0)} m up`,
  ].filter(Boolean);
  const details = [
    a.speedKmh !== null && `${formatNumber(a.speedKmh, 1)} km/h`,
    a.watts !== null && `${formatNumber(a.watts, 0)} W`,
    a.heartrate !== null && `${formatNumber(a.heartrate, 0)} bpm`,
    a.calories !== null && `${formatNumber(a.calories, 0)} kcal`,
    a.sufferScore !== null && `Suffer ${formatNumber(a.sufferScore, 0)}`,
  ].filter(Boolean);
  return (
    <li className="flex gap-3 py-3 first:pt-0 last:pb-0">
      <div className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
        <Icon className="size-4.5" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <p className="truncate text-sm font-semibold">{a.name ?? a.type}</p>
          <p className="shrink-0 text-xs text-muted">{when}</p>
        </div>
        <p className="tabular text-sm">{main.join(" · ")}</p>
        {details.length > 0 && <p className="tabular text-xs text-muted">{details.join(" · ")}</p>}
      </div>
    </li>
  );
}

function duration(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m} min`;
}

function PlannedRides({ className = "" }: { className?: string }) {
  const [data, setData] = useState<PlannedRidesData | null>(null);
  const [date, setDate] = useState(() => localDay(1));
  const [minutes, setMinutes] = useState("120");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchPlannedRides()
      .then(setData)
      .catch((e) => !(e instanceof SignInRequired) && setError(String(e.message ?? e)));
  }, []);

  const run = async (action: () => Promise<PlannedRidesData>) => {
    setBusy(true);
    setError(null);
    try {
      setData(await action());
      return true;
    } catch (e) {
      if (!(e instanceof SignInRequired)) setError(e instanceof ApiError ? e.message : "Could not save. Try again.");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (await run(() => savePlannedRide(date, Number(minutes), notes))) setNotes("");
  };

  const field = "w-full rounded-xl border border-line bg-bg px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent";
  return (
    <section className={`rounded-2xl border border-line bg-surface p-4 shadow-sm ${className}`}>
      <h2 className={`mb-1 ${sectionTitle}`}>Planned rides</h2>
      <p className="mb-3 text-xs text-muted">
        The coach suggests extra carbs the night before a ride longer than {data?.longRideMinutes ?? 90} min. One ride per day: saving a day again
        replaces it.
      </p>

      {data && data.rides.length > 0 && (
        <ul className="mb-4 divide-y divide-line">
          {data.rides.map((ride) => (
            <li key={ride.date} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">
                  {new Date(`${ride.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}
                  <span className="tabular ml-2 font-normal text-muted">{duration(ride.durationMin)}</span>
                </p>
                {ride.notes && <p className="truncate text-xs text-muted">{ride.notes}</p>}
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => run(() => deletePlannedRide(ride.date))}
                className="grid size-9 shrink-0 place-items-center rounded-full text-muted hover:bg-danger-soft hover:text-danger disabled:opacity-40"
                title="Remove"
              >
                <Trash2 className="size-4" />
                <span className="sr-only">Remove ride on {ride.date}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {data && data.rides.length === 0 && <p className="mb-4 text-sm text-muted">No upcoming rides planned.</p>}

      <form onSubmit={submit} className="grid grid-cols-2 gap-2">
        <label className="text-xs font-medium text-muted">
          Date
          <input type="date" required min={localDay()} value={date} onChange={(e) => setDate(e.target.value)} className={`mt-1 ${field}`} />
        </label>
        <label className="text-xs font-medium text-muted">
          Minutes
          <input
            type="number"
            required
            inputMode="numeric"
            min={10}
            max={900}
            step={5}
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
            className={`tabular mt-1 ${field}`}
          />
        </label>
        <label className="col-span-2 text-xs font-medium text-muted">
          Notes
          <input
            type="text"
            maxLength={200}
            placeholder="Route, group ride, goal"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className={`mt-1 ${field}`}
          />
        </label>
        {error && <p className="col-span-2 text-sm text-danger">{error}</p>}
        <button
          type="submit"
          disabled={busy}
          className="col-span-2 inline-flex items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-on-accent hover:opacity-90 disabled:opacity-60"
        >
          {busy ? <LoaderCircle className="size-4 animate-spin" /> : <CalendarPlus className="size-4" />}
          Save planned ride
        </button>
      </form>
    </section>
  );
}
