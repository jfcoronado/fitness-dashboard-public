import { Bike, Flame, HeartPulse, Scale, Sparkles, Target } from "lucide-react";
import { type Coach, type Goal, type Metric, fetchDashboard, formatNumber } from "../api";
import { BarsChart, ChartCard, WeightChart } from "../charts";
import { EmptyWeek, MetricCard, Notice, WeekNav, useWeekData } from "../components";
import { PageBody, PageHeader } from "../layout";

const SECTION_ICONS: Record<string, typeof Scale> = { Body: Scale, Energy: Flame, Recovery: HeartPulse, Training: Bike };

export default function Dashboard() {
  const { data, error, loading, setWeek, isCurrent, subtitle } = useWeekData(fetchDashboard);

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle={subtitle}
        actions={data && <WeekNav weeks={data.weeks} value={data.week} onChange={setWeek} />}
      />
      <PageBody>
        {error ? (
          <Notice title="Could not load data">{error}</Notice>
        ) : !data ? (
          <Skeleton />
        ) : (
          <div className={`space-y-6 transition-opacity ${loading ? "opacity-60" : ""}`}>
            {!data.hasData && (
              <EmptyWeek
                isCurrent={isCurrent}
                latest={data.weeks.find((w) => w.value === data.latestWeekWithData)}
                onJump={setWeek}
              />
            )}
            <div className="grid gap-4 lg:grid-cols-5">
              <GoalCard goal={data.goal} className={data.coach ? "lg:col-span-2" : "lg:col-span-5"} />
              {data.coach && <CoachCard coach={data.coach} className="lg:col-span-3" />}
            </div>
            {data.sections.map((section) => (
              <MetricSection key={section.title} title={section.title} metrics={section.metrics} />
            ))}
            <div className="grid gap-4 lg:grid-cols-3">
              <ChartCard title="Weight trend" subtitle="Weekly average, last 12 weeks">
                <WeightChart data={data.charts.weight} goal={data.goal.target} />
              </ChartCard>
              <ChartCard title="Cycling" subtitle="km per week, last 12 weeks">
                <BarsChart data={data.charts.rideKm} unit="km" highlightLast />
              </ChartCard>
              <ChartCard
                title="Calories by day"
                subtitle={`Band: ${formatNumber(data.charts.calorieTarget[0], 0)}–${formatNumber(data.charts.calorieTarget[1], 0)} kcal target`}
              >
                <BarsChart data={data.charts.calories} unit="kcal" band={data.charts.calorieTarget} />
              </ChartCard>
            </div>
          </div>
        )}
      </PageBody>
    </>
  );
}

function GoalCard({ goal, className = "" }: { goal: Goal; className?: string }) {
  const progress = goal.progress ?? 0;
  const weighedOn = goal.date ? new Date(`${goal.date}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" }) : null;
  return (
    <section className={`rounded-2xl border border-line bg-surface p-4 shadow-sm md:p-5 ${className}`}>
      <div className="mb-3 flex items-center gap-2 text-xs font-semibold tracking-wider text-muted uppercase">
        <Target className="size-4" /> Weight goal
      </div>
      {goal.weight === null ? (
        <p className="text-sm text-muted">No weigh-ins yet.</p>
      ) : (
        <>
          <div className="tabular flex items-baseline gap-1.5">
            <span className="text-4xl font-semibold tracking-tight">{formatNumber(goal.weight, 1)}</span>
            <span className="text-sm font-medium text-muted">lb</span>
            {goal.toGo !== null && goal.toGo > 0 && (
              <span className="ml-auto text-sm font-medium text-muted">{formatNumber(goal.toGo, 1)} lb to go</span>
            )}
            {goal.toGo !== null && goal.toGo <= 0 && <span className="ml-auto text-sm font-semibold text-good">Goal reached</span>}
          </div>
          <div className="mt-4 h-2.5 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuenow={Math.round(progress)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${Math.max(progress, 2)}%` }} />
          </div>
          <div className="tabular mt-2 flex justify-between text-xs text-muted">
            <span>Start {formatNumber(goal.start, 0)}</span>
            <span className="font-medium text-ink">{formatNumber(progress, 0)}%</span>
            <span>Goal {formatNumber(goal.target, 0)}</span>
          </div>
          {weighedOn && <p className="mt-3 text-xs text-muted">Last weigh-in {weighedOn}</p>}
        </>
      )}
    </section>
  );
}

function CoachCard({ coach, className = "" }: { coach: Coach; className?: string }) {
  return (
    <section className={`relative overflow-hidden rounded-2xl border border-accent/25 bg-gradient-to-br from-accent-soft to-surface p-4 md:p-5 ${className}`}>
      <div className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-wider text-accent uppercase">
        <Sparkles className="size-4" /> Coach · {coach.label}
      </div>
      <p className="text-[15px] leading-relaxed">{coach.facts.length ? coach.facts.join(" ") : "Not enough data yet to compare with last week."}</p>
      <ul className="mt-3 space-y-1.5">
        {coach.recommendations.map((tip) => (
          <li key={tip} className="flex gap-2 text-[15px] leading-snug font-medium">
            <span className="mt-2 size-1.5 shrink-0 rounded-full bg-accent" />
            {tip.replace(/\.$/, "")}
          </li>
        ))}
      </ul>
    </section>
  );
}

function MetricSection({ title, metrics }: { title: string; metrics: Metric[] }) {
  const Icon = SECTION_ICONS[title] ?? Scale;
  return (
    <section>
      <h2 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold tracking-wider text-muted uppercase">
        <Icon className="size-3.5" /> {title}
      </h2>
      <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-4">
        {metrics.map((m) => (
          <MetricCard key={m.id} metric={m} />
        ))}
      </div>
    </section>
  );
}

function Skeleton() {
  return (
    <div className="animate-pulse space-y-4">
      <div className="grid gap-4 lg:grid-cols-5">
        <div className="h-40 rounded-2xl bg-line/60 lg:col-span-2" />
        <div className="h-40 rounded-2xl bg-line/60 lg:col-span-3" />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="h-24 rounded-2xl bg-line/60" />
        ))}
      </div>
    </div>
  );
}
