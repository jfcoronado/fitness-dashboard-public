import { Bike, RefreshCw } from "lucide-react";
import { type NutritionDay, fetchNutrition, formatNumber } from "../api";
import { BarsChart, ChartCard } from "../charts";
import { CardsSkeleton, EmptyWeek, MetricCard, Notice, WeekNav, useWeekData } from "../components";
import { PageBody, PageHeader } from "../layout";
import { SettingsCard, RangePicker, TrendCards, inRange, useChartRange } from "../trends";

const sectionTitle = "text-xs font-semibold tracking-wider text-muted uppercase";
const band = ([low, high]: [number, number]) => `${formatNumber(low, 0)}–${formatNumber(high, 0)}`;

export default function Nutrition() {
  const { data, error, loading, setWeek, isCurrent, subtitle } = useWeekData(fetchNutrition);
  const { range, setRange, days, text: rangeText } = useChartRange();
  const calories = data?.series.find((s) => s.id === "calories_consumed");

  return (
    <>
      <PageHeader title="Nutrition" subtitle={subtitle} actions={data && <WeekNav weeks={data.weeks} value={data.week} onChange={setWeek} />} />
      <PageBody>
        {error ? (
          <Notice title="Could not load data">{error}</Notice>
        ) : !data ? (
          <CardsSkeleton />
        ) : (
          <div className={`space-y-6 transition-opacity ${loading ? "opacity-60" : ""}`}>
            {!data.hasData && (
              <EmptyWeek
                isCurrent={isCurrent}
                latest={data.weeks.find((w) => w.value === data.latestWeekWithData)}
                onJump={setWeek}
                hint="Meals logged in FatSecret will show up here as they sync."
              />
            )}
            <section>
              <h2 className={`mb-2.5 ${sectionTitle}`}>Per logged day</h2>
              <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-3">
                {data.metrics.map((m) => (
                  <MetricCard key={m.id} metric={m} />
                ))}
              </div>
            </section>

            <section className="rounded-2xl border border-line bg-surface p-4 shadow-sm">
              <h2 className={`mb-1 ${sectionTitle}`}>Day by day</h2>
              <p className="mb-3 text-xs text-muted">
                Targets: {band(data.targets.calories)} kcal and {data.targets.protein} g protein; {band(data.targets.longRideCalories)} kcal and more carbs
                on days with a ride over {data.targets.longRideMinutes} min.
              </p>
              <ul className="divide-y divide-line">
                {data.days.map((day) => (
                  <DayRow key={day.date} day={day} protein={data.targets.protein} />
                ))}
              </ul>
            </section>

            <section>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className={sectionTitle}>Trends</h2>
                <RangePicker value={range} onChange={setRange} />
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {calories && (
                  <ChartCard title="Calories" subtitle={`Daily, band ${band(data.targets.calories)} kcal · ${rangeText}`}>
                    <BarsChart data={inRange(calories.points, data.week, days)} unit="kcal" band={data.targets.calories} />
                  </ChartCard>
                )}
                <TrendCards
                  series={data.series.filter((s) => s.id !== "calories_consumed")}
                  week={data.week}
                  days={days}
                  rangeText={rangeText}
                  goals={{ protein_g: data.targets.protein }}
                />
              </div>
            </section>

            <SettingsCard
              icon={RefreshCw}
              title="Connect or sync FatSecret"
              text="Connecting FatSecret and Sync now are in Settings."
            />
          </div>
        )}
      </PageBody>
    </>
  );
}

function DayRow({ day, protein: proteinTarget }: { day: NutritionDay; protein: number }) {
  const name = new Date(`${day.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  const [low, high] = day.target;
  const tone = day.calories === null ? "" : day.calories > high ? "text-danger" : day.calories >= low ? "text-good" : "text-ink";
  // The bar fills to the top of the band; past it, it is full and red.
  const fill = day.calories === null ? 0 : Math.min(day.calories / high, 1) * 100;
  return (
    <li className="py-2.5 first:pt-0 last:pb-0">
      <div className="flex items-baseline gap-2">
        <span className="w-24 shrink-0 text-sm font-medium">{name}</span>
        {day.longRide && (
          <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-semibold text-accent">
            <Bike className="size-3" /> Long ride
          </span>
        )}
        <span className={`tabular ml-auto text-sm font-semibold ${tone}`}>
          {day.calories === null ? <span className="font-normal text-muted">Not logged</span> : `${formatNumber(day.calories, 0)} kcal`}
        </span>
      </div>
      {day.calories !== null && (
        <>
          <div className="relative mt-1.5 h-1.5 overflow-hidden rounded-full bg-line" title={`Target ${band(day.target)} kcal`}>
            <div
              className={`h-full rounded-full ${day.calories > high ? "bg-danger" : "bg-accent"}`}
              style={{ width: `${Math.max(fill, 2)}%` }}
            />
          </div>
          <p className="tabular mt-1 text-xs text-muted">
            <span className={day.protein !== null && day.protein >= proteinTarget ? "font-semibold text-good" : ""}>
              {day.protein === null ? "—" : formatNumber(day.protein, 0)} g protein
            </span>
            {" · "}
            {day.carbs === null ? "—" : formatNumber(day.carbs, 0)} g carbs · {day.fat === null ? "—" : formatNumber(day.fat, 0)} g fat
            {day.fiber !== null && ` · ${formatNumber(day.fiber, 0)} g fiber`}
          </p>
        </>
      )}
    </li>
  );
}
