import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { Card, CardHeader } from "../components/Card";
import { Button } from "../components/Button";
import { PageHeader } from "../components/PageHeader";
import { GlassNav } from "../components/GlassNav";
import { SegmentedControl } from "../components/SegmentedControl";
import { Icon } from "../internal/icons";

const meta: Meta = { title: "Components/Layout", parameters: { layout: "fullscreen" } };
export default meta;

const ranges = [
  { value: "1g", label: "Bugün" },
  { value: "7g", label: "7 gün" },
  { value: "30g", label: "30 gün" },
];

export const CardStory: StoryObj = {
  name: "Card",
  render: () => (
    <div style={{ padding: 24, display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: 16 }}>
      <Card>
        <CardHeader label="Özetler" icon="inbox" tone="accent" meta="Dahiliye" metaHref="#" title="Hekim onayı bekleyen 4 özet var." />
        <p style={{ margin: 0, color: "var(--c-text-2)" }}>En eskisi 38 dakikadır bekliyor.</p>
      </Card>
      <Card variant="focal">
        <CardHeader label="Odak" icon="spark" tone="indigo" meta="14:20" title="Sayfanın tek kahraman kartı." />
        <p style={{ margin: 0 }}>Sayfanın tek kahraman kartı.</p>
      </Card>
      <Card variant="inset">İç yüzey</Card>
    </div>
  ),
};

export const ButtonStory: StoryObj = {
  name: "Button",
  render: () => (
    <div style={{ padding: 24, display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
      <Button>Rapor al</Button>
      <Button variant="accent">Özeti onayla</Button>
      <Button variant="secondary">Düzenle</Button>
      <Button variant="ghost" iconAfter={<Icon name="arrow-right" size={18} />}>Ayrıntı</Button>
      <Button variant="danger">Personel çağır</Button>
      <Button loading>Kaydediliyor</Button>
      <Button disabled>Devre dışı</Button>
      <Button size="booth">Başlayalım</Button>
    </div>
  ),
};

export const SegmentedControlStory: StoryObj = {
  name: "SegmentedControl",
  render: function Render() {
    const [v, setV] = useState("7g");
    return (
      <div style={{ padding: 24 }}>
        <SegmentedControl label="Zaman aralığı" options={ranges} value={v} onChange={setV} />
      </div>
    );
  },
};

export const PageHeaderStory: StoryObj = {
  name: "PageHeader",
  render: function Render() {
    const [v, setV] = useState("1g");
    return (
      <div style={{ padding: "0 32px 96px" }}>
        <PageHeader
          meta="Çarşamba, 9 Aralık 2026 · Tüm kiosklar"
          title="İzleme merkezi"
          subtitle="Kiosk sağlığı, görüşme akışı ve hekim onayları tek ekranda."
          range={<SegmentedControl label="Zaman aralığı" options={ranges} value={v} onChange={setV} />}
          primaryAction={<Button>Rapor al</Button>}
        />
      </div>
    );
  },
};

export const GlassNavStory: StoryObj = {
  name: "GlassNav",
  render: function Render() {
    const [tab, setTab] = useState("genel");
    return (
      <div style={{ padding: 16, minHeight: 200, background: "linear-gradient(160deg, var(--c-blue-bg), var(--c-canvas) 60%)" }}>
        <GlassNav
          brand={{ icon: "hospital", label: "Önvizit ana sayfa", href: "#" }}
          context={{ label: "Birim", current: "Dahiliye Polikliniği", onOpen: () => undefined }}
          tabs={[
            { id: "genel", label: "Genel bakış" },
            { id: "kiosk", label: "Kiosklar" },
            { id: "kalite", label: "Kalite" },
          ]}
          activeTab={tab}
          onTabChange={setTab}
          search={{ onOpen: () => undefined }}
          notifications={{ count: 3, onOpen: () => undefined }}
          avatar={{ initials: "EK", name: "E. K.", onOpen: () => undefined }}
        />
      </div>
    );
  },
};
