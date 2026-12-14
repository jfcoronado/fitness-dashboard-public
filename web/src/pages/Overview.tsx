import { Bike, Moon, Scale, Utensils } from "lucide-react";
import { useEffect, useState } from "react";
import { type Overview as OverviewData, type OverviewChart, SignInRequired, fetchOverview, formatNumber } from "../api";
import { BarsChart, ChartCard, TrendChart } from "../charts";
import { CardsSkeleton, Notice } from "../components";
import { PageBody, PageHeader } from "../layout";
import { RangePicker, inRange, useChartRange, withinRange } from "../trends";

const SECTION_ICONS: Record<string, typeof Scale> = { Body: Scale, Nutrition: Utensils, Recovery: Moon, Training: Bike };

export default function Overview() {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { range, setRange, days, text: rangeText } = useChartRange();

  useEffect(() => {
    fetchOverview()
      .then(setData)
      .catch((e) => !(e instanceof SignInRequired) && setError(String(e.message ?? e)));
  }, []);

  const sections = data ? [...new Set(data.charts.map((c) => c.section))] : [];

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle={rangeText[0].toUpperCase() + rangeText.slice(1)}
        actions={<RangePicker value={range} onChange={setRange} />}
      />
      <PageBody>
        {error ? (
          <Notice title="Could not load data">{error}</Notice>
        ) : !data ? (
          <CardsSkeleton count={4} />
        ) : !data.firstWeek ? (
          <Notice title="No data yet">Trends appear once weigh-ins, meals, sleep or workouts start syncing.</Notice>
        ) : (
          <div className="space-y-6">
            {sections.map((section) => {
              const Icon = SECTION_ICONS[section] ?? Scale;
              return (
                <section key={section}>
                  <h2 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold tracking-wider text-muted uppercase">
                    <Icon className="size-3.5" /> {section}
                  </h2>
                  <div className="grid gap-4 md:grid-cols-2">
                    {data.charts
                      .filter((c) => c.section === section)
                      .map((c) => (
                        <OverviewCard key={c.id} chart={c} week={data.currentWeek} days={days} />
                      ))}
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </PageBody>
    </>
  );
}

function OverviewCard({ chart: c, week, days }: { chart: OverviewChart; week: string; days: number | null }) {
  const points = inRange(c.points, week, days);
  return (
    <ChartCard title={c.title} subtitle={summary(c, withinRange(c.points, week, days).map((p) => p.value))}>
      {c.kind === "bars" ? (
        <BarsChart data={points} unit={c.unit} highlightLast />
      ) : (
        <TrendChart id={c.id} data={points} unit={c.unit} goal={c.goal} band={c.band} />
      )}
    </ChartCard>
  );
}

/** One line under the title: the change across the range for averages, the weekly mean for totals. */
function summary(c: OverviewChart, values: (number | null)[]): string {
  const unit = c.unit ? ` ${c.unit}` : "";
  const known = values.filter((v): v is number => v !== null);
  if (c.kind === "bars") {
    if (!known.some((v) => v > 0)) return "Weekly total";
    const average = known.reduce((sum, v) => sum + v, 0) / known.length;
    return `Weekly total · avg ${formatNumber(average, c.decimals)}${unit} a week`;
  }
  if (known.length < 2) return "Weekly average";
  const change = Number((known[known.length - 1] - known[0]).toFixed(c.decimals));
  if (change === 0) return "Weekly average · no change over the range";
  const sign = change > 0 ? "+" : "−";
  return `Weekly average · ${sign}${formatNumber(Math.abs(change), c.decimals)}${unit} over the range`;
}
