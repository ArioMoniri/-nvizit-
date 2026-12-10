import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { GlassNav } from "../components/GlassNav";
import { PageHeader } from "../components/PageHeader";
import { SegmentedControl } from "../components/SegmentedControl";
import { Button } from "../components/Button";
import { FocalCard, Highlight } from "../components/FocalCard";
import { KpiCard } from "../components/KpiCard";
import { Card, CardHeader } from "../components/Card";
import { EventFeed } from "../components/EventFeed";
import { CompareTable } from "../components/CompareTable";
import { SourceFooter } from "../components/SourceFooter";
import { Delta } from "../components/Delta";
import { AnomalyBand } from "../charts/AnomalyBand";
import { Timeline } from "../charts/Timeline";
import * as fx from "../../tests/fixtures/data";

const meta: Meta = { title: "Patterns/Dashboard", parameters: { layout: "fullscreen" } };
export default meta;

const ranges = [
  { value: "1g", label: "Bugün" },
  { value: "7g", label: "7 gün" },
  { value: "30g", label: "30 gün" },
];

export const Operations: StoryObj = {
  name: "Operasyon paneli",
  render: function Render() {
    const [tab, setTab] = useState("genel");
    const [range, setRange] = useState("1g");
    return (
      <div data-module="ops" style={{ minHeight: "100vh", background: "var(--c-canvas)", padding: "12px 24px 48px" }}>
        <GlassNav
          brand={{ icon: "platform", label: "Önvizit ana sayfa", href: "#" }}
          context={{ label: "Birim", current: "Tüm kiosklar", onOpen: () => undefined }}
          tabs={[
            { id: "genel", label: "Genel bakış" },
            { id: "kiosk", label: "Kiosklar" },
            { id: "kalite", label: "Kalite" },
          ]}
          activeTab={tab}
          onTabChange={setTab}
          notifications={{ count: 2, onOpen: () => undefined }}
          avatar={{ initials: "EK", name: "E. K.", onOpen: () => undefined }}
        />
        <PageHeader
          module="ops"
          meta="Çarşamba, 9 Aralık 2026 · 7 kiosk"
          title="İzleme merkezi"
          range={<SegmentedControl label="Zaman aralığı" options={ranges} value={range} onChange={setRange} />}
          primaryAction={<Button>Rapor al</Button>}
        />
        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 16 }}>
          <FocalCard
            label="Yanıt süresi"
            icon="spark"
            tone="accent"
            meta="14:20"
            metaHref="#"
            headline={<>Son 24 saatte <Highlight tone="red">2 anomali</Highlight> var; şu an yanıt süresi beklenen bantta.</>}
            kpis={[
              { label: "Şimdi", value: "38", unit: "ms", tone: "orange" },
              { label: "p95", value: "82", unit: "ms", tone: "ink" },
              { label: "Anomali", value: "2", unit: "olay", tone: "red" },
            ]}
            chart={<AnomalyBand ariaLabel="Son 24 saatte yanıt süresi ve beklenen aralık" data={fx.anomalySeries()} events={fx.anomalyEvents()} now={fx.NOW} unit="ms" height={190} />}
          />
          <div style={{ display: "grid", gap: 16 }}>
            <KpiCard label="Görüşmeler" icon="check" tone="green" meta="Bugün" value="42" unit="görüşme" context={<Delta value={3} meaning="good-up" suffix="düne göre" />} trend={fx.sparkTrend} trendRole="green" trendLabel="7 günde 31'den 42'ye yükseldi" />
            <KpiCard label="Bekleme" icon="clock" tone="orange" meta="Şimdi" value="6" unit="dk" context={<Delta value={2} meaning="good-down" unit="dk" suffix="düne göre" />} trend={[5, 5, 6, 4, 5, 6, 6]} trendRole="orange" trendLabel="7 günde 5 ile 6 dakika arası" />
          </div>
          <Card>
            <CardHeader label="Kiosk kullanımı" icon="platform" tone="accent" meta="Son 2 saat" />
            <Timeline ariaLabel="Son iki saatte kiosk kullanım zaman çizelgesi" items={fx.timelineItems()} now={fx.NOW} />
          </Card>
          <Card>
            <CardHeader label="Olay akışı" icon="bell" tone="accent" meta="14:20" metaHref="#" />
            <EventFeed label="Son olaylar" events={fx.feedEvents()} showHeading={false} />
          </Card>
          <Card style={{ gridColumn: "1 / -1" }}>
            <CardHeader label="Tamamlama" icon="check" tone="green" meta="Geçen haftaya göre" />
            <CompareTable caption="Bölüme göre tamamlama oranı" hideCaption rows={fx.compareRows} meaning="good-up" columns={{ label: "Bölüm", bar: "Oran", value: "Bu hafta", previous: "Geçen hafta", delta: "Fark" }} />
          </Card>
        </div>
        <SourceFooter source="Önvizit olay deposu" updatedAt={new Date(fx.NOW.getTime() - 5_000)} now={fx.NOW} />
      </div>
    );
  },
};
