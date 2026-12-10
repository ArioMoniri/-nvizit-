import type { Meta, StoryObj } from "@storybook/react-vite";
import { AnomalyBand, ForecastBand, Funnel, HeatMap, Histogram, Sparkline, StackedArea, Timeline } from "../charts";
import { Card } from "../components/Card";
import * as fx from "../../tests/fixtures/data";

const meta: Meta = {
  title: "Charts",
  decorators: [(Story) => <Card padding="lg" style={{ maxWidth: 760 }}><Story /></Card>],
};
export default meta;

export const AnomalyBandStory: StoryObj = { name: "AnomalyBand", render: () => <AnomalyBand title="Yanıt süresi" ariaLabel="Son 24 saatte yanıt süresi ve beklenen aralık" data={fx.anomalySeries()} events={fx.anomalyEvents()} now={fx.NOW} unit="ms" /> };
export const ForecastBandStory: StoryObj = { name: "ForecastBand", render: () => <ForecastBand title="Bekleyen hasta" ariaLabel="Bekleyen hasta sayısı ve 6 saatlik tahmin" {...fx.forecastSeries()} thresholds={fx.forecastThresholds} now={fx.NOW} /> };
export const StackedAreaStory: StoryObj = { name: "StackedArea", render: () => <StackedArea title="Görüşme kanalı" ariaLabel="Saatlik görüşmelerin kanala göre dağılımı" data={fx.stackData()} series={fx.stackSeries} now={fx.NOW} /> };
export const HeatMapStory: StoryObj = { name: "HeatMap", render: () => <HeatMap title="Saatlik yoğunluk" ariaLabel="Gün ve saate göre kiosk yoğunluğu" rows={fx.heatRows} columns={fx.heatCols} values={fx.heatValues()} now="14" rowHeader="Gün" /> };
export const HistogramStory: StoryObj = { name: "Histogram", render: () => <Histogram title="Yanıt süresi dağılımı" ariaLabel="Yanıt sürelerinin dağılımı, p50 p95 p99" bins={fx.histogramBins()} percentiles={fx.histogramPercentiles} unit="ms" /> };
export const TimelineStory: StoryObj = { name: "Timeline", render: () => <Timeline title="Kiosk kullanımı" ariaLabel="Son iki saatte kiosk kullanım zaman çizelgesi" items={fx.timelineItems()} now={fx.NOW} /> };
export const SparklineStory: StoryObj = { name: "Sparkline", render: () => <div style={{ display: "flex", gap: 24 }}><Sparkline data={fx.sparkTrend} ariaLabel="Son 7 gün" /><Sparkline data={fx.sparkTrend} ariaLabel="Son 7 gün" role="green" area={false} /><Sparkline data={[]} ariaLabel="Son 7 gün" /></div> };
export const FunnelStory: StoryObj = { name: "Funnel", render: () => <Funnel title="Görüşme hunisi" ariaLabel="Kioska gelişten hekim okumasına huni" steps={fx.funnelSteps} /> };
export const TableView: StoryObj = { name: "Tablo görünümü", render: () => <Histogram ariaLabel="Yanıt sürelerinin dağılımı" bins={fx.histogramBins()} percentiles={fx.histogramPercentiles} unit="ms" defaultView="table" /> };
export const Empty: StoryObj = { name: "Boş veri", render: () => <AnomalyBand ariaLabel="Yanıt süresi" data={[]} /> };
