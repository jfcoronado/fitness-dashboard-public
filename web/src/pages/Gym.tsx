import { ChevronDown, Dumbbell, LoaderCircle, Plus, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { ApiError, type Gym as GymData, type GymSession, SignInRequired, addGymEntry, deleteGymEntry, fetchGym, formatNumber } from "../api";
import { BarsChart, ChartCard, TrendChart } from "../charts";
import { CardsSkeleton, EmptyWeek, MetricCard, Notice, WeekNav, localDay, useWeekData } from "../components";
import { PageBody, PageHeader } from "../layout";
import { SettingsCard, RangePicker, inRange, useChartRange } from "../trends";

const sectionTitle = "text-xs font-semibold tracking-wider text-muted uppercase";
const card = "rounded-2xl border border-line bg-surface p-4 shadow-sm";

export default function Gym() {
  const { data, error, loading, setWeek, isCurrent, subtitle, reload } = useWeekData(fetchGym);
  const { range, setRange, days, text: rangeText } = useChartRange();
  const [actionError, setActionError] = useState<string | null>(null);

  const remove = async (ids: number[], name: string) => {
    if (!window.confirm(`Delete ${name}? This cannot be undone.`)) return;
    setActionError(null);
    try {
      for (const id of ids) await deleteGymEntry(id);
    } catch (e) {
      if (!(e instanceof SignInRequired)) setActionError(e instanceof ApiError ? e.message : "Could not delete. Try again.");
    }
    reload();
  };

  const added = (week: string) => {
    setWeek(week);
    reload();
  };

  return (
    <>
      <PageHeader title="Gym" subtitle={subtitle} actions={data && <WeekNav weeks={data.weeks} value={data.week} onChange={setWeek} />} />
      <PageBody>
        {error ? (
          <Notice title="Could not load data">{error}</Notice>
        ) : !data ? (
          <CardsSkeleton count={5} />
        ) : (
          <div className={`space-y-6 transition-opacity ${loading ? "opacity-60" : ""}`}>
            {!data.hasData && (
              <EmptyWeek
                isCurrent={isCurrent}
                latest={data.weeks.find((w) => w.value === data.latestWeekWithData)}
                onJump={setWeek}
                hint="Workouts from Hevy, or exercises you add below, will show up here."
              />
            )}
            <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-5">
              {data.metrics.map((m) => (
                <MetricCard key={m.id} metric={m} />
              ))}
            </div>

            <div className="grid gap-4 lg:grid-cols-5">
              <section className="space-y-3 lg:col-span-3">
                <h2 className={sectionTitle}>Workouts this week</h2>
                {actionError && <p className="text-sm text-danger">{actionError}</p>}
                {data.sessions.length === 0 ? (
                  <p className={`${card} text-sm text-muted`}>No workouts this week.</p>
                ) : (
                  data.sessions.map((s) => <SessionCard key={s.key} session={s} onDelete={remove} />)
                )}
              </section>
              <div className="space-y-4 lg:col-span-2">
                <MuscleGroups groups={data.muscleGroups} />
                <AddEntry options={data.options} onAdded={added} />
              </div>
            </div>

            <section>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className={sectionTitle}>Trends</h2>
                <RangePicker value={range} onChange={setRange} />
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {data.weekly.map((chart) => (
                  <ChartCard key={chart.id} title={chart.title} subtitle={`${chart.unit} per week · ${rangeText}`}>
                    <BarsChart data={inRange(chart.points, data.week, days)} unit={chart.unit} highlightLast />
                  </ChartCard>
                ))}
                <Progress progress={data.progress} week={data.week} days={days} rangeText={rangeText} />
              </div>
            </section>

            <SettingsCard
              icon={RefreshCw}
              title="Connect or sync Hevy"
              text="Your Hevy API key, Sync now and gym log imports are in Settings."
            />
          </div>
        )}
      </PageBody>
    </>
  );
}

function SessionCard({ session: s, onDelete }: { session: GymSession; onDelete: (ids: number[], name: string) => void }) {
  const when = new Date(`${s.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  const stats = [
    s.workingSets !== null && `${formatNumber(s.workingSets, 0)} sets`,
    s.volume ? `${formatNumber(s.volume, 0)} lb` : null,
    s.calories !== null && `${formatNumber(s.calories, 0)} kcal`,
  ].filter(Boolean);
  return (
    <article className={card}>
      <header className="mb-3 flex items-baseline justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate font-semibold">{s.title}</h3>
          <p className="tabular text-xs text-muted">{stats.join(" · ")}</p>
        </div>
        <p className="shrink-0 text-xs text-muted">
          {when} · {s.source === "hevy" ? "Hevy" : "Manual"}
        </p>
      </header>
      <ul className="space-y-2.5">
        {s.exercises.map((e) => (
          <li key={e.name} className="flex gap-2">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">
                {e.name}
                {e.muscleGroup && <span className="ml-1.5 text-xs font-normal text-muted">{e.muscleGroup}</span>}
              </p>
              <div className="mt-1 flex flex-wrap gap-1">
                {e.sets.map((set, i) => (
                  <span
                    key={i}
                    className={`tabular rounded-md px-1.5 py-0.5 text-[11px] ${set.endsWith("(warm-up)") ? "bg-line/50 text-muted" : "bg-accent-soft text-ink"}`}
                  >
                    {set.replace(" (warm-up)", " W")}
                  </span>
                ))}
              </div>
            </div>
            {e.ids.length > 0 && (
              <button
                type="button"
                onClick={() => onDelete(e.ids, e.name)}
                className="grid size-9 shrink-0 place-items-center rounded-full text-muted hover:bg-danger-soft hover:text-danger"
                title="Delete"
              >
                <Trash2 className="size-4" />
                <span className="sr-only">Delete {e.name}</span>
              </button>
            )}
          </li>
        ))}
      </ul>
    </article>
  );
}

function MuscleGroups({ groups }: { groups: { name: string; volume: number }[] }) {
  const max = Math.max(...groups.map((g) => g.volume), 1);
  return (
    <section className={card}>
      <h2 className={`mb-3 ${sectionTitle}`}>Volume by muscle group</h2>
      {groups.length === 0 ? (
        <p className="text-sm text-muted">No sets this week.</p>
      ) : (
        <ul className="space-y-2">
          {groups.map((g) => (
            <li key={g.name}>
              <div className="flex justify-between text-sm">
                <span>{g.name}</span>
                <span className="tabular text-muted">{formatNumber(g.volume, 0)} lb</span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-line">
                <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max((g.volume / max) * 100, 2)}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Progress({ progress, week, days, rangeText }: { progress: GymData["progress"]; week: string; days: number | null; rangeText: string }) {
  const [exercise, setExercise] = useState<string>("");
  const selected = progress.find((p) => p.exercise === exercise) ?? progress[0];
  return (
    <ChartCard title="Exercise progress" subtitle={`Heaviest working set per day · ${rangeText}`}>
      <div className="flex h-full flex-col gap-2">
        {progress.length > 0 && (
          <label className="relative block">
            <span className="sr-only">Exercise</span>
            <select
              value={selected?.exercise}
              onChange={(e) => setExercise(e.target.value)}
              className="w-full appearance-none truncate rounded-xl border border-line bg-bg py-1.5 pr-8 pl-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {progress.map((p) => (
                <option key={p.exercise} value={p.exercise}>
                  {p.exercise}
                </option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute top-1/2 right-2.5 size-4 -translate-y-1/2 text-muted" />
          </label>
        )}
        <div className="min-h-0 flex-1">
          <TrendChart id="progress" data={selected ? inRange(selected.points, week, days) : []} unit="lb" />
        </div>
      </div>
    </ChartCard>
  );
}

function AddEntry({ options, onAdded }: { options: GymData["options"]; onAdded: (week: string) => void }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    date: localDay(),
    workoutType: options.workoutTypes[0],
    muscleGroup: options.muscleGroups[0],
    exercise: "",
    sets: "3",
    reps: "10",
    weightLb: "",
    calories: "",
    notes: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { week } = await addGymEntry({
        ...form,
        exercise: form.exercise.trim(),
        sets: Number(form.sets),
        reps: Number(form.reps),
        weightLb: Number(form.weightLb || 0),
        calories: form.calories ? Number(form.calories) : null,
      });
      // Keep the date and type for the next exercise of the same workout.
      setForm((f) => ({ ...f, exercise: "", weightLb: "", calories: "", notes: "" }));
      onAdded(week);
    } catch (e) {
      if (!(e instanceof SignInRequired)) setError(e instanceof ApiError ? e.message : "Could not save. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const field = "mt-1 w-full rounded-xl border border-line bg-bg px-3 py-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-accent";
  const label = "text-xs font-medium text-muted";
  return (
    <section className={card}>
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex w-full items-center gap-2 text-left" aria-expanded={open}>
        <span className="grid size-8 place-items-center rounded-xl bg-accent-soft text-accent">
          <Plus className="size-4" />
        </span>
        <span className="flex-1 text-sm font-semibold">Add an exercise by hand</span>
        <ChevronDown className={`size-4 text-muted transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <form onSubmit={submit} className="mt-4 grid grid-cols-2 gap-2">
          <label className={label}>
            Date
            <input type="date" required max={localDay()} value={form.date} onChange={set("date")} className={field} />
          </label>
          <label className={label}>
            Type
            <select value={form.workoutType} onChange={set("workoutType")} className={field}>
              {options.workoutTypes.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <label className={`col-span-2 ${label}`}>
            Exercise
            <input required maxLength={100} placeholder="Bench Press, Squat, Lat Pulldown" value={form.exercise} onChange={set("exercise")} className={field} />
          </label>
          <label className={`col-span-2 ${label}`}>
            Muscle group
            <select value={form.muscleGroup} onChange={set("muscleGroup")} className={field}>
              {options.muscleGroups.map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </label>
          <label className={label}>
            Sets
            <input type="number" inputMode="numeric" required min={1} max={20} value={form.sets} onChange={set("sets")} className={`tabular ${field}`} />
          </label>
          <label className={label}>
            Reps
            <input type="number" inputMode="numeric" required min={1} max={100} value={form.reps} onChange={set("reps")} className={`tabular ${field}`} />
          </label>
          <label className={label}>
            Weight (lb)
            <input type="number" inputMode="decimal" min={0} max={1000} step="any" placeholder="0" value={form.weightLb} onChange={set("weightLb")} className={`tabular ${field}`} />
          </label>
          <label className={label}>
            Calories
            <input type="number" inputMode="numeric" min={0} max={3000} placeholder="Optional" value={form.calories} onChange={set("calories")} className={`tabular ${field}`} />
          </label>
          <label className={`col-span-2 ${label}`}>
            Notes
            <input maxLength={500} placeholder="RPE, variation, soreness" value={form.notes} onChange={set("notes")} className={field} />
          </label>
          {error && <p className="col-span-2 text-sm text-danger">{error}</p>}
          <button
            type="submit"
            disabled={busy}
            className="col-span-2 inline-flex items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-on-accent hover:opacity-90 disabled:opacity-60"
          >
            {busy ? <LoaderCircle className="size-4 animate-spin" /> : <Dumbbell className="size-4" />}
            Save exercise
          </button>
        </form>
      )}
    </section>
  );
}
