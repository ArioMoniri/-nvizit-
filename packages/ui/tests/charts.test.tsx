import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { AnomalyBand, ForecastBand, Funnel, HeatMap, Histogram, Sparkline, StackedArea, Timeline } from "../src/charts";
import { expectNoAxeViolations } from "./axe";
import * as fx from "./fixtures/data";

const charts: Array<[string, () => React.ReactElement, () => React.ReactElement]> = [
  ["AnomalyBand", () => <AnomalyBand ariaLabel="Yanıt süresi, son 24 saat" data={fx.anomalySeries()} now={fx.NOW} unit="ms" width={600} />, () => <AnomalyBand ariaLabel="Boş" data={[]} />],
  ["ForecastBand", () => <ForecastBand ariaLabel="Bekleyen hasta tahmini" {...fx.forecastSeries()} now={fx.NOW} width={600} />, () => <ForecastBand ariaLabel="Boş" actual={[]} forecast={[]} />],
  ["StackedArea", () => <StackedArea ariaLabel="Görüşme kanalı" data={fx.stackData()} series={fx.stackSeries} now={fx.NOW} width={600} />, () => <StackedArea ariaLabel="Boş" data={[]} series={fx.stackSeries} />],
  ["HeatMap", () => <HeatMap ariaLabel="Saatlik yoğunluk" rows={fx.heatRows} columns={fx.heatCols} values={fx.heatValues()} now="14" width={600} />, () => <HeatMap ariaLabel="Boş" rows={[]} columns={[]} values={[]} />],
  ["Histogram", () => <Histogram ariaLabel="Yanıt süresi dağılımı" bins={fx.histogramBins()} percentiles={fx.histogramPercentiles} unit="ms" width={600} />, () => <Histogram ariaLabel="Boş" bins={[]} />],
  ["Timeline", () => <Timeline ariaLabel="Kiosk kullanımı" items={fx.timelineItems()} now={fx.NOW} width={600} />, () => <Timeline ariaLabel="Boş" items={[]} />],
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
});
