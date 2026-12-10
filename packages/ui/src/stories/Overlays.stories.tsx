import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { Drawer } from "../components/Drawer";
import { CommandPalette } from "../components/CommandPalette";
import { Toast, ToastProvider, useToast } from "../components/Toast";
import { Button } from "../components/Button";

const meta: Meta = { title: "Components/Overlays", parameters: { layout: "fullscreen" } };
export default meta;

export const DrawerStory: StoryObj = {
  name: "Drawer",
  render: function Render() {
    const [open, setOpen] = useState(true);
    return (
      <div style={{ padding: 24, minHeight: 480 }}>
        <Button onClick={() => setOpen(true)}>Ayrıntıyı aç</Button>
        <Drawer open={open} onClose={() => setOpen(false)} title="Görüşme 9C1D" description="Dahiliye · 14:02" footer={<Button onClick={() => setOpen(false)}>Kapat</Button>}>
          <p>Görüşme özeti hekime iletildi. Hekim onayı bekleniyor.</p>
        </Drawer>
      </div>
    );
  },
};

export const CommandPaletteStory: StoryObj = {
  name: "CommandPalette",
  render: function Render() {
    const [open, setOpen] = useState(true);
    return (
      <div style={{ padding: 24, minHeight: 480 }}>
        <Button variant="secondary" onClick={() => setOpen(true)}>⌘K</Button>
        <CommandPalette
          open={open}
          onClose={() => setOpen(false)}
          items={[
            { id: "p1", label: "Genel bakış", group: "Sayfalar", hint: "G", onSelect: () => undefined },
            { id: "p2", label: "Kiosklar", group: "Sayfalar", onSelect: () => undefined },
            { id: "p3", label: "Kalite ve geri bildirim", group: "Sayfalar", onSelect: () => undefined },
            { id: "c1", label: "Kioskları yeniden başlat", group: "Komutlar", onSelect: () => undefined },
            { id: "c2", label: "Tema: koyu", group: "Komutlar", onSelect: () => undefined },
          ]}
        />
      </div>
    );
  },
};

function ToastButtons() {
  const t = useToast();
  return (
    <div style={{ display: "flex", gap: 8 }}>
      <Button onClick={() => t.show({ tone: "ok", title: "Özet onaylandı", description: "Hekim ekranına gönderildi." })}>Başarılı</Button>
      <Button variant="danger" onClick={() => t.show({ tone: "alarm", title: "Kırmızı bayrak", description: "Kiosk 2" })}>Alarm</Button>
    </div>
  );
}

export const ToastStory: StoryObj = {
  name: "Toast",
  render: () => (
    <div style={{ padding: 24, display: "grid", gap: 12, maxWidth: 440 }}>
      <Toast tone="ok" title="Özet onaylandı" description="Hekim ekranına gönderildi." onDismiss={() => undefined} />
      <Toast tone="info" title="Yeni sürüm hazır" action={{ label: "Yenile", onClick: () => undefined }} />
      <Toast tone="waiting" title="Bağlantı yavaş" description="Yanıtlar kaydediliyor." />
      <Toast tone="alarm" title="Kırmızı bayrak" description="Kiosk 2 · personel çağrıldı" onDismiss={() => undefined} />
      <ToastProvider>
        <ToastButtons />
      </ToastProvider>
    </div>
  ),
};
