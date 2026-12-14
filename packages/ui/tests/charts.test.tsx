import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { AnomalyBand, clampCumulativeForecast, ForecastBand, Funnel, HeatMap, heatColumnTicks, Histogram, Sparkline, StackedArea, Timeline, TimeSeries } from "../src/charts";
import { scaleBand } from "@visx/scale";
import { expectNoAxeViolations } from "./axe";
import * as fx from "./fixtures/data";

const charts: Array<[string, () => React.ReactElement, () => React.ReactElement]> = [
  ["AnomalyBand", () => <AnomalyBand ariaLabel="Yanıt süresi, son 24 saat" data={fx.anomalySeries()} now={fx.NOW} unit="ms" width={600} />, () => <AnomalyBand ariaLabel="Boş" data={[]} />],
  ["ForecastBand", () => <ForecastBand ariaLabel="Bekleyen hasta tahmini" {...fx.forecastSeries()} now={fx.NOW} width={600} />, () => <ForecastBand ariaLabel="Boş" actual={[]} forecast={[]} />],
  ["StackedArea", () => <StackedArea ariaLabel="Görüşme kanalı" data={fx.stackData()} series={fx.stackSeries} now={fx.NOW} width={600} />, () => <StackedArea ariaLabel="Boş" data={[]} series={fx.stackSeries} />],
  ["HeatMap", () => <HeatMap ariaLabel="Saatlik yoğunluk" rows={fx.heatRows} columns={fx.heatCols} values={fx.heatValues()} now="14" width={600} />, () => <HeatMap ariaLabel="Boş" rows={[]} columns={[]} values={[]} />],
  ["Histogram", () => <Histogram ariaLabel="Yanıt süresi dağılımı" bins={fx.histogramBins()} percentiles={fx.histogramPercentiles} unit="ms" width={600} />, () => <Histogram ariaLabel="Boş" bins={[]} />],
  ["Timeline", () => <Timeline ariaLabel="Kiosk kullanımı" items={fx.timelineItems()} now={fx.NOW} width={600} />, () => <Timeline ariaLabel="Boş" items={[]} />],
  ["TimeSeries", () => <TimeSeries ariaLabel="API gecikmesi" series={fx.timeSeries()} now={fx.NOW} unit="ms" width={600} />, () => <TimeSeries ariaLabel="Boş" series={[]} />],
  ["Funnel", () => <Funnel ariaLabel="Görüşme hunisi" steps={fx.funnelSteps} width={600} />, () => <Funnel ariaLabel="Boş" steps={[]} />],
];

describe("charts", () => {
  for (const [name, full, empty] of charts) {
    describe(name, () => {
      it("renders an svg with role=img and aria-label; axe clean", async () => {
        const { container } = render(<main>{full()}</main>);
        const svg = container.querySelector("svg[role='img']");
        expect(svg?.getAttribute("aria-label")).toBeTruthy();
        await expectNoAxeViolations(container);
      });
      it("toggles to an accessible data table; axe clean", async () => {
        const { container } = render(<main>{full()}</main>);
        fireEvent.click(screen.getByRole("button", { name: "Tablo olarak göster" }));
        expect(container.querySelector("table")).toBeTruthy();
        expect(container.querySelectorAll("tbody tr").length).toBeGreaterThan(0);
        await expectNoAxeViolations(container);
        fireEvent.click(screen.getByRole("button", { name: "Grafik olarak göster" }));
        expect(container.querySelector("svg[role='img']")).toBeTruthy();
      });
      it("shows EmptyState on empty data", async () => {
        const { container } = render(<main>{empty()}</main>);
        expect(container.querySelector(".ov-empty")).toBeTruthy();
        expect(container.querySelector("svg[role='img']")).toBeNull();
        await expectNoAxeViolations(container);
      });
    });
  }

  it("now markers render where relevant", () => {
    for (const [name, full] of charts) {
      if (name === "Funnel" || name === "Histogram") continue;
      const { container, unmount } = render(full());
      expect(container.textContent, name).toContain("Şimdi");
      unmount();
    }
  });

  it("TimeSeries shows a crosshair tooltip with every series value at the hovered time", () => {
    const { container } = render(<TimeSeries ariaLabel="API gecikmesi" series={fx.timeSeries()} unit="ms" width={600} height={240} />);
    expect(container.querySelector(".ov-chart__tip")).toBeNull();
    const overlay = container.querySelector(".ov-chart__hover")!;
    fireEvent.mouseMove(overlay, { clientX: 590, clientY: 100 });
    const tip = container.querySelector(".ov-chart__tip");
    expect(tip?.textContent).toContain("p50 (ortanca)");
    expect(tip?.textContent).toMatch(/46 ms/);
    expect(tip?.textContent).toMatch(/270 ms/);
    expect(container.querySelector(".ov-chart__crosshair")).toBeTruthy();
    fireEvent.mouseLeave(overlay);
    expect(container.querySelector(".ov-chart__tip")).toBeNull();
  });

  it("TimeSeries breaks the line at gaps, draws areas when asked and formats values", () => {
    const { container } = render(<TimeSeries ariaLabel="x" series={fx.timeSeries()} area width={600} formatValue={(v) => `%${v}`} />);
    expect(container.querySelectorAll(".ov-chart__area")).toHaveLength(2);
    // p95 has a null at index 5: its line is drawn in two segments ("M" twice).
    const p95 = container.querySelectorAll(".ov-chart__line")[1]!.getAttribute("d") ?? "";
    expect(p95.match(/M/g)?.length).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Tablo olarak göster" }));
    expect(container.querySelector("tbody")?.textContent).toContain("%40");
    expect(container.querySelector("tbody")?.textContent).toContain("—");
  });

  it("AnomalyBand marks out-of-band points", () => {
    const { container } = render(<AnomalyBand ariaLabel="x" data={fx.anomalySeries()} width={600} />);
    expect(container.querySelectorAll(".ov-chart__anomaly").length).toBeGreaterThanOrEqual(2);
  });

  it("Histogram draws p50/p95/p99", () => {
    const { container } = render(<Histogram ariaLabel="x" bins={fx.histogramBins()} percentiles={fx.histogramPercentiles} width={600} />);
    expect(container.querySelectorAll(".ov-chart__pct")).toHaveLength(3);
  });

  it("Sparkline is labelled and handles empty data", async () => {
    const { container } = render(<main><Sparkline data={fx.sparkTrend} ariaLabel="Son 7 gün" /><Sparkline data={[]} ariaLabel="Son 7 gün" /></main>);
    expect(screen.getByRole("img", { name: "Son 7 gün" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Son 7 gün: veri yok" })).toBeTruthy();
    await expectNoAxeViolations(container);
  });

  it("HeatMap: the 'Şimdi' label never overlaps an hour tick (1280 and 1920 px layouts)", () => {
    const hours = Array.from({ length: 24 }, (_, h) => String(h).padStart(2, "0"));
    // Card inner widths of the overview heat map at 1280 px and 1920 px viewports, plus narrow cases.
    for (const width of [360, 520, 800, 1180, 1500]) {
      const labelWidth = 56;
      const x = scaleBand<string>({ domain: hours, range: [labelWidth, width - 4], padding: 0.14 });
      const step = Math.max(1, Math.ceil(hours.length / Math.max(1, Math.floor((width - labelWidth) / 36))));
      for (const now of hours) {
        const ticks = heatColumnTicks(hours, now, (c) => (x(c) ?? 0) + x.bandwidth() / 2, step, { left: labelWidth, right: width - 4 });
        const spans = ticks.map((t): [number, number] => {
          const w = t.label.length * 6.6;
          return t.anchor === "start" ? [t.x, t.x + w] : t.anchor === "end" ? [t.x - w, t.x] : [t.x - w / 2, t.x + w / 2];
        });
        expect(ticks.filter((t) => t.now)).toHaveLength(1);
        for (let i = 0; i < spans.length; i++) {
          expect(spans[i]![0]).toBeGreaterThanOrEqual(labelWidth - 30);
          expect(spans[i]![1]).toBeLessThanOrEqual(width);
          for (let j = i + 1; j < spans.length; j++) {
            const overlap = spans[i]![1] > spans[j]![0] && spans[j]![1] > spans[i]![0];
            expect(overlap, `width ${width}, now ${now}: ${ticks[i]!.label} / ${ticks[j]!.label}`).toBe(false);
          }
        }
      }
    }
  });

  it("ForecastBand: a cumulative forecast never drops below today's actual", () => {
    const actual = [{ value: 10 }, { value: 40 }];
    const out = clampCumulativeForecast(actual, [
      { t: 1, value: 30, lower: 20, upper: 45 },
      { t: 2, value: 38, lower: 25, upper: 50 },
      { t: 3, value: 55, lower: 44, upper: 70 },
    ]);
    expect(out.map((p) => p.value)).toEqual([40, 40, 55]);
    for (const p of out) {
      expect(p.lower).toBeGreaterThanOrEqual(40);
      expect(p.lower).toBeLessThanOrEqual(p.value);
      expect(p.upper).toBeGreaterThanOrEqual(p.value);
    }
    const { container } = render(
      <ForecastBand ariaLabel="x" cumulative actual={[{ t: 0, value: 40 }]} forecast={[{ t: 3600_000, value: 12, lower: 5, upper: 20 }]} width={600} defaultView="table" />,
    );
    expect(container.querySelector("tbody")?.textContent).not.toContain("12");
  });

  it("ForecastBand threshold value is not repeated when given pre-formatted", () => {
    const { container } = render(
      <ForecastBand ariaLabel="x" actual={fx.forecastSeries().actual} forecast={[]} thresholds={[{ value: 99.5, label: "Hedef", valueLabel: "%99,5" }]} width={600} />,
    );
    expect(container.textContent).toContain("Hedef %99,5");
    expect(container.textContent).not.toContain("%99,5 99,5");
  });

  it("Timeline has no duplicate time tick labels on short spans", () => {
    const t0 = fx.NOW.getTime();
    const { container } = render(
      <Timeline ariaLabel="x" items={[{ id: "a", lane: "Kardiyoloji", label: "KIRMIZI", start: new Date(t0 - 4 * 60_000), end: new Date(t0 - 4 * 60_000 + 18_000) }]} now={fx.NOW} width={760} />,
    );
    const labels = [...container.querySelectorAll(".ov-chart__axis text, .visx-axis-tick text")].map((n) => n.textContent);
    expect(labels.length).toBeGreaterThan(1);
    expect(new Set(labels).size).toBe(labels.length);
  });
});
