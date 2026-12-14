import { RefreshCw, Thermometer } from "lucide-react";
import { fetchRecovery } from "../api";
import { CardsSkeleton, EmptyWeek, MetricCard, Notice, WeekNav, useWeekData } from "../components";
import { PageBody, PageHeader } from "../layout";
import { SettingsCard, RangePicker, TrendCards, useChartRange } from "../trends";

const SOURCE_NAMES: Record<string, string> = { ultrahuman: "Ultrahuman", garmin: "Garmin" };

export default function Recovery() {
  const { data, error, loading, setWeek, isCurrent, subtitle } = useWeekData(fetchRecovery);
  const { range, setRange, days, text: rangeText } = useChartRange();

  return (
    <>
      <PageHeader title="Recovery" subtitle={subtitle} actions={data && <WeekNav weeks={data.weeks} value={data.week} onChange={setWeek} />} />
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
                hint="Sleep and recovery from Ultrahuman will show up here as they sync."
              />
            )}
            {data.temperatureWarning && (
              <section className="flex items-start gap-3 rounded-2xl border border-danger/30 bg-danger-soft p-4">
                <Thermometer className="mt-0.5 size-5 shrink-0 text-danger" />
                <div>
                  <p className="text-sm font-semibold">
                    Night temperature +{data.temperatureWarning.value.toFixed(1)} °C on{" "}
                    {new Date(`${data.temperatureWarning.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" })}
                  </p>
                  <p className="text-xs text-muted">
                    Well above your usual. It often comes before getting sick, or after hard training, alcohol or a late meal. Consider an easier day.
                  </p>
                </div>
              </section>
            )}
            <section>
              <h2 className="mb-2.5 text-xs font-semibold tracking-wider text-muted uppercase">Week averages</h2>
              <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-3">
                {data.metrics.map((m) => (
                  <MetricCard key={m.id} metric={m} />
                ))}
              </div>
            </section>

            <section>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className="text-xs font-semibold tracking-wider text-muted uppercase">Trends</h2>
                <RangePicker value={range} onChange={setRange} />
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                <TrendCards series={data.series} week={data.week} days={days} rangeText={rangeText} />
              </div>
              {data.sources.length > 0 && (
                <p className="mt-3 text-xs text-muted">
                  Days recorded:{" "}
                  {data.sources.map((s) => `${SOURCE_NAMES[s.name] ?? s.name} ${s.days.toLocaleString("en-US")}`).join(" · ")}
                </p>
              )}
            </section>

            <SettingsCard
              icon={RefreshCw}
              title="Sync Ultrahuman or import from Garmin"
              text="Your Ultrahuman token, Sync now and Garmin or Ultrahuman file imports are in Settings."
            />
          </div>
        )}
      </PageBody>
    </>
  );
}
