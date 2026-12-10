import type { Meta, StoryObj } from "@storybook/react-vite";
import { KpiCard } from "../components/KpiCard";
import { FocalCard, Highlight } from "../components/FocalCard";
import { EventFeed } from "../components/EventFeed";
import { CompareTable } from "../components/CompareTable";
import { SourceFooter } from "../components/SourceFooter";
import { Skeleton } from "../components/Skeleton";
import { InlineError } from "../components/InlineError";
import { EmptyState } from "../components/EmptyState";
import { StatusBadge } from "../components/StatusBadge";
import { Delta } from "../components/Delta";
import { Card, CardHeader } from "../components/Card";
import { Button } from "../components/Button";
import { ForecastBand } from "../charts/ForecastBand";
import { NOW, compareRows, feedEvents, forecastSeries, forecastThresholds, sparkTrend } from "../../tests/fixtures/data";

const meta: Meta = { title: "Components/Data" };
export default meta;

export const KpiCardStory: StoryObj = {
  name: "KpiCard",
  render: () => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 16 }}>
      <KpiCard label="Görüşmeler" icon="check" tone="green" meta="Bugün" value="42" unit="görüşme" context={<Delta value={3} meaning="good-up" suffix="düne göre" />} trend={sparkTrend} trendRole="green" trendLabel="7 günde 31'den 42'ye yükseldi" href="#" />
      <KpiCard label="Bekleme" icon="clock" tone="orange" meta="Şimdi" value="6" unit="dk" context={<Delta value={2} meaning="good-down" unit="dk" suffix="düne göre" />} trend={[5, 5, 6, 4, 5, 6, 6]} trendRole="orange" trendLabel="7 günde 5 ile 6 dakika arası" />
      <KpiCard label="Kırmızı bayrak" icon="alert" tone="red" meta="Şimdi" value="1" unit="açık" status={<StatusBadge status="alarm" label="Açık" size="sm" />} context="Personel yanıtladı" />
    </div>
  ),
};

export const FocalCardStory: StoryObj = {
  name: "FocalCard",
  render: () => (
    <FocalCard
      label="Bekleyen hasta"
      icon="clock"
      tone="indigo"
      meta="14:20"
      metaHref="#"
      headline={
        <>
          Bu hızla 17:00'de bekleyen hasta sayısı <Highlight>44</Highlight>'e çıkacak; kapasiteye 4 kişi kalıyor.
        </>
      }
      kpis={[
        { label: "Şimdi", value: "36", unit: "hasta", tone: "accent" },
        { label: "17:00 tahmini", value: "44", unit: "hasta", tone: "indigo", marker: "dash" },
        { label: "Kapasite", value: "48", unit: "hasta", tone: "red", marker: "dash" },
      ]}
      chart={<ForecastBand ariaLabel="Bekleyen hasta sayısı ve 6 saatlik tahmin" {...forecastSeries()} thresholds={forecastThresholds} now={NOW} height={200} />}
      footer={<SourceFooter source="Önvizit olay deposu" updatedAt={new Date(NOW.getTime() - 5_000)} now={NOW} />}
    />
  ),
};

export const EventFeedStory: StoryObj = {
  name: "EventFeed",
  render: () => (
    <Card>
      <CardHeader label="Olay akışı" icon="bell" tone="accent" meta="14:20" metaHref="#" />
      <EventFeed label="Son olaylar" events={feedEvents()} showHeading={false} />
    </Card>
  ),
};

export const CompareTableStory: StoryObj = {
  name: "CompareTable",
  render: () => (
    <Card>
      <CardHeader label="Tamamlama" icon="check" tone="green" meta="Geçen haftaya göre" />
      <CompareTable caption="Bölüme göre tamamlama oranı" hideCaption rows={compareRows} meaning="good-up" columns={{ label: "Bölüm", bar: "Oran", value: "Bu hafta", previous: "Geçen hafta", delta: "Fark" }} />
    </Card>
  ),
};

export const SourceFooterStory: StoryObj = {
  name: "SourceFooter",
  render: () => (
    <>
      <SourceFooter source="Önvizit olay deposu" updatedAt={new Date(NOW.getTime() - 120_000)} now={NOW} />
      <SourceFooter source="Prometheus" updatedAt={new Date(NOW.getTime() - 3_600_000)} now={NOW} staleAfterMs={600_000} />
    </>
  ),
};

export const States: StoryObj = {
  name: "Skeleton · InlineError · EmptyState",
  render: () => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: 16 }}>
      <Card><Skeleton variant="kpi" /></Card>
      <Card><Skeleton lines={4} /></Card>
      <Card><Skeleton variant="chart" /></Card>
      <Card><InlineError reason="Metrik sunucusu 14:12'den beri yanıt vermiyor." onRetry={() => undefined} /></Card>
      <Card><EmptyState title="Bugünkü ön görüşmeler" description="Kioskta bir görüşme tamamlandığında burada en yenisi üstte listelenir." action={<Button variant="secondary">Kiosk durumunu gör</Button>} /></Card>
    </div>
  ),
};

export const StatusBadgeStory: StoryObj = {
  name: "StatusBadge",
  render: () => (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
      <StatusBadge status="ok" label="Tamamlandı" />
      <StatusBadge status="waiting" label="Onay bekliyor" />
      <StatusBadge status="alarm" label="Kırmızı bayrak" />
      <StatusBadge status="alarm" label="Kırmızı bayrak" solid />
      <StatusBadge status="info" label="Bilgi" />
      <StatusBadge status="platform" label="Platform" />
      <StatusBadge status="hospital" label="Hastane" />
      <StatusBadge status="archive" label="Arşiv" />
      <StatusBadge status="action" label="Sürüyor" />
      <StatusBadge status="neutral" label="Bilinmiyor" />
    </div>
  ),
};
