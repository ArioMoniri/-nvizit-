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
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { Sparkline } from "../charts/Sparkline";
import { NOW, compareRows, feedEvents, sparkTrend } from "../../tests/fixtures/data";

const meta: Meta = { title: "Components/Data" };
export default meta;

export const KpiCardStory: StoryObj = {
  name: "KpiCard",
  render: () => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 16 }}>
      <KpiCard label="Tamamlanan görüşme" value="42" context={<Delta value={3} meaning="good-up" suffix="düne göre" />} trend={sparkTrend} trendLabel="7 günde 31'den 42'ye yükseldi" href="#" />
      <KpiCard label="Ortalama bekleme" value="6 dk" context={<Delta value={2} meaning="good-down" unit="dk" suffix="düne göre" />} trend={[5, 5, 6, 4, 5, 6, 6]} trendRole="orange" trendLabel="7 günde 5 ile 6 dakika arası" />
      <KpiCard label="Kırmızı bayrak" value="1" status={<StatusBadge status="alarm" label="Açık" size="sm" />} context="Personel yanıtladı" />
    </div>
  ),
};

export const FocalCardStory: StoryObj = {
  name: "FocalCard",
  render: () => (
    <FocalCard
      meta="Bugün · 14:20 itibarıyla"
      headline={
        <>
          Bugün <Highlight>42 ön görüşme</Highlight> tamamlandı; hekimler özetlerin <Highlight tone="green">%94'ünü</Highlight> düzeltmeden onayladı.
        </>
      }
      kpis={[
        { label: "Ortalama süre", value: "6 dk 20 sn", context: <Delta value={-1} meaning="good-down" unit="dk" /> },
        { label: "Özet onayı", value: "%94", context: <Delta value={3} meaning="good-up" /> },
        { label: "Yarıda kalan", value: "%4", context: <Delta value={1} meaning="good-down" /> },
      ]}
      chart={<Sparkline data={sparkTrend} ariaLabel="Son 7 gün tamamlanan görüşmeler" width={320} height={56} />}
    />
  ),
};

export const EventFeedStory: StoryObj = {
  name: "EventFeed",
  render: () => (
    <Card>
      <EventFeed label="Son olaylar" events={feedEvents()} />
    </Card>
  ),
};

export const CompareTableStory: StoryObj = {
  name: "CompareTable",
  render: () => (
    <Card>
      <CompareTable caption="Bölüme göre tamamlama oranı" rows={compareRows} meaning="good-up" />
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
