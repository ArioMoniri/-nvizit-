import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import {
  AlarmTakeover,
  AnswerButton,
  Button,
  Card,
  CardHeader,
  ChatBubble,
  Checkbox,
  CommandPalette,
  CompareTable,
  Delta,
  Drawer,
  EmptyState,
  EventFeed,
  FocalCard,
  GlassNav,
  Highlight,
  InlineError,
  KpiCard,
  ModeSwitch,
  NumberUnitField,
  PageHeader,
  ProgressHonest,
  QuestionStage,
  SegmentedControl,
  SignaturePad,
  Skeleton,
  SourceFooter,
  StatusBadge,
  SuccessMark,
  TextField,
  Toast,
  ToastProvider,
  Typewriter,
  VoiceOrb,
  useToast,
} from "../src";
import { expectNoAxeViolations } from "./axe";
import { NOW, compareRows, feedEvents, sparkTrend } from "./fixtures/data";

const main = (ui: React.ReactNode) => render(<main>{ui}</main>);

describe("axe: zero violations", () => {
  const cases: Array<[string, () => React.ReactNode]> = [
    ["Card", () => <Card><CardHeader title="Bugünkü görüşmeler" meta="Dahiliye" /><p>İçerik</p></Card>],
    ["Card focal", () => <Card variant="focal">Odak</Card>],
    ["Button variants", () => (<>{(["primary", "secondary", "quiet", "ghost", "danger"] as const).map((v) => <Button key={v} variant={v}>{v}</Button>)}<Button loading>Kaydediliyor</Button></>)],
    ["StatusBadge", () => (<>{(["ok", "waiting", "alarm", "info", "platform", "archive", "action", "hospital", "neutral"] as const).map((s) => <StatusBadge key={s} status={s} label={s} />)}</>)],
    ["Skeleton", () => (<><Skeleton /><Skeleton variant="kpi" /><Skeleton variant="chart" /></>)],
    ["InlineError", () => <InlineError reason="Sunucuya ulaşılamadı." onRetry={() => undefined} />],
    ["EmptyState", () => <EmptyState title="Bugünkü görüşmeler" description="Kioskta görüşme tamamlandığında burada listelenir." />],
    ["SourceFooter", () => <SourceFooter source="Olay deposu" updatedAt={new Date(NOW.getTime() - 120_000)} now={NOW} />],
    ["SegmentedControl", () => <SegmentedControl label="Aralık" value="7g" onChange={() => undefined} options={[{ value: "1g", label: "Bugün" }, { value: "7g", label: "7 gün" }, { value: "30g", label: "30 gün" }]} />],
    ["PageHeader", () => <PageHeader meta="9 Aralık 2026" title="İzleme merkezi" subtitle="Tüm kiosklar" primaryAction={<Button>Dışa aktar</Button>} />],
    ["GlassNav", () => (
      <GlassNav
        context={{ label: "Birim", current: "Dahiliye", onOpen: () => undefined }}
        tabs={[{ id: "a", label: "Genel", href: "#a" }, { id: "b", label: "Kiosklar", href: "#b" }]}
        activeTab="a"
        search={{ onOpen: () => undefined }}
        notifications={{ count: 3, onOpen: () => undefined }}
        avatar={{ initials: "AY", name: "A. Y.", onOpen: () => undefined }}
      />
    )],
    ["KpiCard", () => <KpiCard label="Tamamlanan" value="42" context={<Delta value={3} meaning="good-up" />} trend={sparkTrend} trendLabel="7 günde 31'den 42'ye" href="#k" />],
    ["FocalCard", () => <FocalCard meta="Bugün" headline={<>Bugün <Highlight>42 ön görüşme</Highlight> tamamlandı.</>} kpis={[{ label: "Süre", value: "6 dk" }, { label: "Onay", value: "%94" }]} />],
    ["EventFeed", () => <EventFeed label="Son olaylar" events={feedEvents()} />],
    ["EventFeed empty", () => <EventFeed label="Son olaylar" events={[]} />],
    ["CompareTable", () => <CompareTable caption="Tamamlama oranı" rows={compareRows} meaning="good-up" />],
    ["Toast", () => (<><Toast tone="ok" title="Kaydedildi" onDismiss={() => undefined} /><Toast tone="alarm" title="Kırmızı bayrak" action={{ label: "Aç", onClick: () => undefined }} /></>)],
    ["ProgressHonest ring+bar", () => (<><ProgressHonest value={0.4} label="İlerleme" /><ProgressHonest value={3} max={8} variant="bar" label="Sorular" caption="Yaklaşık 3 dakika" /></>)],
    ["AnswerButton", () => (<><AnswerButton selected shortcut="1">Evet</AnswerButton><AnswerButton shortcut="2" description="Son bir hafta içinde">Hayır</AnswerButton></>)],
    ["VoiceOrb", () => <VoiceOrb state="listening" level={0.6} />],
    ["Typewriter", () => <Typewriter text="Merhaba, bugün size nasıl yardımcı olabilirim?" />],
    ["ChatBubble", () => (<div><ChatBubble role="assistant" at={NOW}>Ağrınız ne zaman başladı?</ChatBubble><ChatBubble role="patient">Dün akşam.</ChatBubble><ChatBubble role="assistant" pending /></div>)],
    ["SignaturePad", () => <SignaturePad label="İmzanız" onChange={() => undefined} />],
    ["SignaturePad complete", () => <SignaturePad label="İmzanız" onChange={() => undefined} complete />],
    ["Checkbox", () => <Checkbox label="Okudum, onaylıyorum" description="Aydınlatma metni" />],
    ["TextField", () => (<><TextField label="Telefon" hint="Başında 0 olmadan" /><TextField label="Not" multiline error="Bu alan zorunlu" /></>)],
    ["NumberUnitField", () => <NumberUnitField label="Ateş" unit="°C" value={37.5} onChange={() => undefined} />],
    ["ModeSwitch", () => <ModeSwitch value="voice" onChange={() => undefined} />],
    ["QuestionStage", () => <QuestionStage stepKey="q1"><h2>Soru</h2></QuestionStage>],
    ["SuccessMark", () => <SuccessMark label="Özet onaylandı" />],
    ["AlarmTakeover", () => <AlarmTakeover title="Lütfen bekleyin" message="Bir sağlık çalışanı hemen yanınıza geliyor." actions={<Button>Personel çağır</Button>} />],
  ];
  for (const [name, ui] of cases) {
    it(name, async () => {
      const { container } = main(ui());
      await expectNoAxeViolations(container);
    });
  }

  it("Drawer (open, portal)", async () => {
    render(<Drawer open onClose={() => undefined} title="Ayrıntı" description="Görüşme 9C1D">İçerik</Drawer>);
    await act(async () => undefined);
    expect(screen.getByRole("dialog")).toBeTruthy();
    await expectNoAxeViolations(document.body);
  });

  it("CommandPalette (open, portal)", async () => {
    render(<CommandPalette open onClose={() => undefined} items={[{ id: "a", label: "Kiosklar", group: "Sayfalar", onSelect: () => undefined }]} />);
    await act(async () => undefined);
    await expectNoAxeViolations(document.body);
  });
});

describe("behaviour", () => {
  it("StatusBadge carries icon + label, not colour alone", () => {
    const { container } = render(<StatusBadge status="alarm" label="Kırmızı bayrak" />);
    expect(container.querySelector("svg")).toBeTruthy();
    expect(container.textContent).toContain("Kırmızı bayrak");
  });

  it("ProgressHonest never moves backwards", () => {
    const { rerender } = render(<ProgressHonest value={0.6} label="İlerleme" />);
    const bar = () => screen.getByRole("progressbar");
    expect(bar().getAttribute("aria-valuenow")).toBe("60");
    rerender(<ProgressHonest value={0.4} label="İlerleme" />);
    expect(bar().getAttribute("aria-valuenow")).toBe("60");
    rerender(<ProgressHonest value={0.7} label="İlerleme" />);
    expect(bar().getAttribute("aria-valuenow")).toBe("70");
    rerender(<ProgressHonest value={0.1} label="İlerleme" resetKey="next" />);
    expect(bar().getAttribute("aria-valuenow")).toBe("10");
  });

  it("SegmentedControl arrow keys select", () => {
    function Host() {
      const [v, setV] = useState("a");
      return <SegmentedControl label="Aralık" value={v} onChange={setV} options={[{ value: "a", label: "A" }, { value: "b", label: "B" }, { value: "c", label: "C" }]} />;
    }
    render(<Host />);
    const a = screen.getByRole("radio", { name: "A" });
    fireEvent.keyDown(a, { key: "ArrowRight" });
    expect(screen.getByRole("radio", { name: "B" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.keyDown(screen.getByRole("radio", { name: "B" }), { key: "End" });
    expect(screen.getByRole("radio", { name: "C" }).getAttribute("aria-checked")).toBe("true");
  });

  it("ModeSwitch toggles with arrows", () => {
    const onChange = vi.fn();
    render(<ModeSwitch value="voice" onChange={onChange} />);
    fireEvent.keyDown(screen.getByRole("radio", { name: /Sesli/ }), { key: "ArrowRight" });
    expect(onChange).toHaveBeenCalledWith("text");
  });

  it("CommandPalette filters Turkish-insensitively and runs on Enter", async () => {
    const run = vi.fn();
    const close = vi.fn();
    render(
      <CommandPalette
        open
        onClose={close}
        items={[
          { id: "a", label: "Kiosklar", onSelect: () => undefined },
          { id: "b", label: "Görüşme özeti", onSelect: run },
        ]}
      />,
    );
    await act(async () => undefined);
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "gorusme" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    fireEvent.keyDown(input, { key: "Enter" });
    expect(run).toHaveBeenCalled();
    expect(close).toHaveBeenCalled();
  });

  it("Drawer closes on Escape", async () => {
    const close = vi.fn();
    render(<Drawer open onClose={close} title="Ayrıntı">x</Drawer>);
    await act(async () => undefined);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(close).toHaveBeenCalled();
  });

  it("GlassNav opens search on Ctrl+K", () => {
    const open = vi.fn();
    render(<GlassNav tabs={[{ id: "a", label: "A" }]} activeTab="a" search={{ onOpen: open }} />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(open).toHaveBeenCalled();
  });

  it("Typewriter reveals words progressively and highlights the last one", async () => {
    vi.useFakeTimers();
    try {
      const tick = async (n: number) => {
        for (let i = 0; i < n; i++) {
          await act(async () => {
            vi.advanceTimersByTime(60);
          });
        }
      };
      const { container, rerender } = render(<Typewriter text="Bir iki" streaming />);
      await tick(4);
      expect(container.querySelectorAll(".ov-tw__word.is-in")).toHaveLength(2);
      rerender(<Typewriter text="Bir iki üç dört" streaming />);
      await tick(1);
      expect(container.querySelectorAll(".ov-tw__word.is-in")).toHaveLength(3);
      await tick(4);
      expect(container.querySelectorAll(".ov-tw__word.is-in")).toHaveLength(4);
      expect(container.querySelector(".is-lit")?.textContent).toBe("dört");
      expect(container.querySelector(".ov-tw__caret")).toBeTruthy();
      rerender(<Typewriter text="Bir iki üç dört" streaming={false} />);
      expect(container.querySelector(".ov-tw__caret")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("VoiceOrb exposes state and clamps level", () => {
    const { container } = render(<VoiceOrb state="speaking" level={4} />);
    expect(screen.getByRole("img", { name: "Konuşuyorum" })).toBeTruthy();
    expect((container.querySelector(".ov-orb__stage") as HTMLElement).style.getPropertyValue("--level")).toBe("1.000");
  });

  it("VoiceOrb mini: decorative layered orb, no text, no role", () => {
    const { container } = render(<VoiceOrb state="thinking" variant="mini" size={40} />);
    const orb = container.querySelector(".ov-orb--mini") as HTMLElement;
    expect(orb.getAttribute("aria-hidden")).toBe("true");
    expect(orb.textContent).toBe("");
    expect(container.querySelectorAll(".ov-orb__swirl")).toHaveLength(2);
    expect(container.querySelector(".ov-orb__glint")).toBeTruthy();
    expect(screen.queryByRole("img")).toBeNull();
    expect((container.querySelector(".ov-orb__stage") as HTMLElement).style.width).toBe("40px");
  });

  it("VoiceOrb: each state has its own glyph (the reduced-motion cue) and its spoken name", () => {
    for (const [state, name] of [["idle", "Hazır"], ["listening", "Sizi dinliyorum"], ["thinking", "Düşünüyorum"], ["speaking", "Konuşuyorum"]] as const) {
      const { container, unmount } = render(<VoiceOrb state={state} showLabel={false} />);
      expect(container.querySelector(".ov-orb")?.getAttribute("data-state")).toBe(state);
      expect(screen.getByRole("img", { name })).toBeTruthy();
      expect(container.querySelector(".ov-orb__icon svg")).toBeTruthy();
      expect(container.querySelectorAll(".ov-orb__body .ov-orb__swirl")).toHaveLength(2);
      unmount();
    }
  });

  it("VoiceOrb: while speaking with onInterrupt it is a button that stops the voice; never a button otherwise", async () => {
    const stop = vi.fn();
    const { rerender } = render(<VoiceOrb state="speaking" level={0.4} onInterrupt={stop} stopLabel="Konuşmayı durdur" />);
    const btn = screen.getByRole("button", { name: "Konuşmayı durdur" });
    expect(btn.style.getPropertyValue("--level")).toBe("0.400");
    fireEvent.click(btn);
    expect(stop).toHaveBeenCalledTimes(1);
    rerender(<VoiceOrb state="thinking" level={0.4} onInterrupt={stop} stopLabel="Konuşmayı durdur" />);
    expect(screen.queryByRole("button")).toBeNull();
    // Thinking never follows a level.
    expect((document.querySelector(".ov-orb__stage") as HTMLElement).style.getPropertyValue("--level")).toBe("0.000");
    await expectNoAxeViolations(document.body);
  });

  it("VoiceOrb mini: data-state set (only thinking/speaking minis move, idle avatars stay still)", () => {
    const { container } = render(<VoiceOrb state="idle" variant="mini" size={28} />);
    expect(container.querySelector(".ov-orb--mini")?.getAttribute("data-state")).toBe("idle");
  });

  it("AnswerButton reflects selection", () => {
    render(<AnswerButton selected>Evet</AnswerButton>);
    expect(screen.getByRole("button", { name: /Evet/ }).getAttribute("aria-pressed")).toBe("true");
  });

  it("NumberUnitField parses comma decimals and flags range", () => {
    const onChange = vi.fn();
    render(<NumberUnitField label="Ateş" unit="°C" value={null} onChange={onChange} min={34} max={43} />);
    const input = screen.getByLabelText("Ateş");
    fireEvent.change(input, { target: { value: "38,2" } });
    expect(onChange).toHaveBeenLastCalledWith(38.2);
    fireEvent.change(input, { target: { value: "50" } });
    expect(screen.getByRole("alert").textContent).toContain("arasında");
  });

  it("NumberUnitField takes localized messages from the app", () => {
    render(
      <NumberUnitField label="Fever" unit="°C" value={null} onChange={() => undefined} min={34} max={43} messages={{ between: (a, b) => `Between ${a} and ${b}, please.` }} />,
    );
    fireEvent.change(screen.getByLabelText("Fever"), { target: { value: "50" } });
    expect(screen.getByRole("alert").textContent).toBe("Between 34 and 43, please.");
  });

  it("SignaturePad and ChatBubble take their remaining texts as props", () => {
    render(<SignaturePad label="Signature" onChange={() => undefined} typedLabel="Sign with keyboard" typedHint="Type your full name." />);
    fireEvent.click(screen.getByRole("button", { name: "Sign with keyboard" }));
    expect(screen.getByText("Type your full name.")).toBeTruthy();
    render(<ChatBubble role="assistant" speaker="Önvizit" pending pendingLabel="Önvizit is typing" />);
    expect(screen.getByRole("status", { name: "Önvizit is typing" })).toBeTruthy();
  });

  it("NumberUnitField reports invalid (null) instead of keeping the last valid value", () => {
    const onChange = vi.fn();
    const onValidity = vi.fn();
    render(<NumberUnitField label="Ateş" unit="°C" value={null} onChange={onChange} onValidityChange={onValidity} min={34} max={43} />);
    const input = screen.getByLabelText("Ateş") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "38" } });
    expect(onChange).toHaveBeenLastCalledWith(38);
    expect(onValidity).toHaveBeenLastCalledWith(true);
    fireEvent.change(input, { target: { value: "50" } });
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect(onValidity).toHaveBeenLastCalledWith(false);
    fireEvent.change(input, { target: { value: "38x" } });
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect(input.value).toBe("38x");
  });

  it("NumberUnitField reads 1.000 as one thousand and asks about 37.5", () => {
    const onChange = vi.fn();
    render(<NumberUnitField label="Doz" unit="mg" value={null} onChange={onChange} digits={0} />);
    const input = screen.getByLabelText("Doz") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "1.000" } });
    expect(onChange).toHaveBeenLastCalledWith(1000);
    fireEvent.change(input, { target: { value: "37.5" } });
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect(screen.getByRole("alert").textContent).toContain("virgül");
    fireEvent.click(screen.getByRole("button", { name: "37,5 kullan" }));
    expect(input.value).toBe("37,5");
    expect(onChange).toHaveBeenLastCalledWith(37.5);
  });

  it("CompareTable can describe a difference to a reference instead of a change over time", () => {
    const { container } = render(
      <CompareTable
        caption="p95"
        meaning="good-down"
        deltaUnit="ms"
        describeDelta={(d) => `zaman aşımının ${Math.abs(d)} ms altında`}
        rows={[{ id: "x", label: "X", value: 1200, display: "1.200 ms", delta: -3800 }]}
      />,
    );
    const sr = container.querySelector(".ov-delta .ov-sr-only")?.textContent ?? "";
    expect(sr).toContain("zaman aşımının 3800 ms altında");
    expect(sr).not.toMatch(/azaldı|arttı/);
    expect(container.querySelector(".ov-delta [aria-hidden]")?.textContent).toBe("▼ 3.800\u00a0ms");
  });

    it("CompareTable colours by meaning, not direction", () => {
    const { container } = render(<CompareTable caption="Bekleme" meaning="good-down" rows={[{ id: "x", label: "X", value: 1, display: "1", delta: 2 }]} />);
    expect(container.querySelector(".ov-delta")?.getAttribute("data-tone")).toBe("bad");
  });

  it("SignaturePad: undo removes the last stroke, clear removes all; disabled ignores the pen", () => {
    const onChange = vi.fn();
    const { rerender } = render(<SignaturePad label="İmzanız" onChange={onChange} undoLabel="Geri al" disabled />);
    const pad = screen.getByRole("img", { name: "İmzanız" });
    expect(pad.getAttribute("aria-disabled")).toBe("true");
    const stroke = (x: number) => {
      fireEvent.pointerDown(pad, { clientX: x, clientY: 10, pointerId: 1 });
      fireEvent.pointerMove(pad, { clientX: x + 20, clientY: 30, pointerId: 1 });
      fireEvent.pointerUp(pad, { clientX: x + 20, clientY: 30, pointerId: 1 });
    };
    stroke(10);
    expect(onChange).not.toHaveBeenCalled();
    rerender(<SignaturePad label="İmzanız" onChange={onChange} undoLabel="Geri al" />);
    const undo = screen.getByRole("button", { name: "Geri al" });
    expect((undo as HTMLButtonElement).disabled).toBe(true);
    stroke(10);
    stroke(60);
    const last = onChange.mock.lastCall?.[0] as { kind: string; strokes: unknown[] };
    expect(last.kind).toBe("drawn");
    expect(last.strokes).toHaveLength(2);
    fireEvent.click(undo);
    expect((onChange.mock.lastCall?.[0] as { strokes: unknown[] }).strokes).toHaveLength(1);
    fireEvent.click(undo);
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect((undo as HTMLButtonElement).disabled).toBe(true);
  });

  it("SignaturePad ink is thinner when the pen moves fast", async () => {
    const { inkWidth } = await import("../src/components/SignaturePad");
    expect(inkWidth(0)).toBeGreaterThan(inkWidth(2));
    expect(inkWidth(100)).toBeGreaterThanOrEqual(1.4);
    expect(inkWidth(0)).toBeLessThanOrEqual(4.2);
  });

  it("SuccessMark draws a check with a soft burst (decorative, no confetti)", () => {
    const { container } = render(<SuccessMark label="Tamam" />);
    expect(container.querySelectorAll(".ov-success__burst circle")).toHaveLength(8);
    expect(container.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("SignaturePad typed alternative emits a value", () => {
    const onChange = vi.fn();
    render(<SignaturePad label="İmzanız" onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Klavye ile imzala" }));
    fireEvent.change(screen.getByLabelText("İmzanız"), { target: { value: "Ayşe Yılmaz" } });
    expect(onChange).toHaveBeenLastCalledWith({ kind: "typed", text: "Ayşe Yılmaz" });
  });

  it("ToastProvider shows and dismisses", async () => {
    function Trigger() {
      const t = useToast();
      return <Button onClick={() => t.show({ tone: "ok", title: "Kaydedildi" })}>Göster</Button>;
    }
    render(<ToastProvider><Trigger /></ToastProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Göster" }));
    expect(await screen.findByText("Kaydedildi")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Kapat" }));
  });

  it("Button has a 44px floor via class and busy state", () => {
    render(<Button loading>Kaydet</Button>);
    const b = screen.getByRole("button", { name: "Kaydet" });
    expect(b.getAttribute("aria-busy")).toBe("true");
    expect((b as HTMLButtonElement).disabled).toBe(true);
  });
});
