import { Upload } from "lucide-react";
import { fetchBody } from "../api";
import { ChartCard, TrendChart } from "../charts";
import { CardsSkeleton, EmptyWeek, MetricCard, Notice, WeekNav, useWeekData } from "../components";
import { PageBody, PageHeader } from "../layout";
import { SettingsCard, RangePicker, TrendCards, inRange, useChartRange } from "../trends";

export default function Body() {
  const { data, error, loading, setWeek, isCurrent, subtitle } = useWeekData(fetchBody);
  const { range, setRange, days, text: rangeText } = useChartRange();

  return (
    <>
      <PageHeader title="Body" subtitle={subtitle} actions={data && <WeekNav weeks={data.weeks} value={data.week} onChange={setWeek} />} />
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
                hint="Weigh-ins from Apple Health will show up here as they sync."
              />
            )}
            <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-3">
              {data.metrics.map((m) => (
                <MetricCard key={m.id} metric={m} />
              ))}
            </div>

            <section>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className="text-xs font-semibold tracking-wider text-muted uppercase">Trends</h2>
                <RangePicker value={range} onChange={setRange} />
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                <TrendCards series={data.series} week={data.week} days={days} rangeText={rangeText} goals={{ weight_lb: data.target }} />
                <ChartCard title="Weekly average weight" subtitle={`Smooths out day-to-day swings · ${rangeText}`}>
                  <TrendChart id="weekly" data={inRange(data.weeklyWeight, data.week, days)} unit="lb" goal={data.target} />
                </ChartCard>
              </div>
            </section>

            <SettingsCard
              icon={Upload}
              title="Import an Apple Health file"
              text="Uploading a CSV or JSON export is in Settings."
            />
          </div>
        )}
      </PageBody>
    </>
  );
}
