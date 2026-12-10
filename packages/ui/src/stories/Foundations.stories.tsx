import type { Meta, StoryObj } from "@storybook/react-vite";
import { colorRoles, roleMeaning } from "../tokens";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

const meta: Meta = { title: "Foundations/Tokens" };
export default meta;

export const Colours: StoryObj = {
  render: () => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 16 }}>
      {colorRoles.map((r) => (
        <Card key={r} padding="sm">
          <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
            <span style={{ width: 40, height: 40, borderRadius: 12, background: `var(--c-${r})` }} />
            <span style={{ width: 40, height: 40, borderRadius: 12, background: `var(--c-${r}-bg)` }} />
          </div>
          <p style={{ margin: 0, font: "var(--t-card)", color: `var(--c-${r}-fg)` }}>--c-{r}</p>
          <p className="ov-meta">{roleMeaning[r]}</p>
          <span style={{ display: "inline-block", marginTop: 8, padding: "4px 10px", borderRadius: 999, background: `var(--c-${r})`, color: `var(--c-${r}-on)`, font: "var(--t-meta)" }}>-on metni</span>
        </Card>
      ))}
    </div>
  ),
};

export const Type: StoryObj = {
  render: () => (
    <div style={{ display: "grid", gap: 12 }}>
      <p style={{ font: "var(--t-title)", letterSpacing: "var(--t-title-tracking)", margin: 0 }}>Başlık 36/800 · 1234567890</p>
      <p style={{ font: "var(--t-card)", margin: 0 }}>Kart başlığı 17/700 · Şçğıİöü</p>
      <p style={{ font: "var(--t-body)", margin: 0 }}>Gövde 16/500: Ön görüşme yaklaşık 6 dakika sürer.</p>
      <p className="ov-meta">Meta 13/600 · Son güncelleme 14:20</p>
      <p style={{ font: "var(--t-figure)", margin: 0 }}>%82 · 1200 · 37,5</p>
      <div style={{ display: "flex", gap: 8 }}>
        <StatusBadge status="ok" label="Tamamlandı" />
        <StatusBadge status="alarm" label="Kırmızı bayrak" solid />
      </div>
    </div>
  ),
};
