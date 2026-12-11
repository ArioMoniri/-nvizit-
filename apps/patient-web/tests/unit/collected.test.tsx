import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { CollectedPanel, ANNOUNCE_DEBOUNCE_MS, WIDE_QUERY, newlyDone } from "@/chat/CollectedPanel";
import { I18nProvider } from "@/i18n/context";
import type { Lang } from "@/i18n";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { SessionState, type Collected } from "@/lib/schemas";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * "Topladığımız bilgiler": the live panel of what the booth has written down (display only). Statuses and
 * glyphs, chips, "Düzelt" through the conversation's own fixes, the calm check draw-in (none under reduced
 * motion), RTL, the narrow pill + sheet and the polite, debounced announcement that never steals focus.
 */

const base = (): Collected => ({
  language: "tr",
  progress: { done: 1, total: 4 },
  sections: [
    {
      section_id: "complaint",
      title_tr: "Şikâyetiniz",
      progress: { done: 1, total: 2 },
      items: [
        { item_id: "chief_complaint", label_tr: "Ana şikâyet", value_tr: "Göğsümde baskı var, merdiven çıkınca artıyor ve sol koluma vuruyor", status: "done", chips: [] },
        { item_id: "onset", label_tr: "Başlangıç zamanı", value_tr: null, status: "asking", chips: [] },
      ],
    },
    {
      section_id: "medications",
      title_tr: "İlaçlarınız ve alerjileriniz",
      progress: { done: 0, total: 2 },
      items: [
        { item_id: "current_medicines", label_tr: "Düzenli kullanılan ilaç", value_tr: "Evet", status: "to_check", chips: [] },
        { item_id: "medicine_list", label_tr: "Kullanılan ilaçlar", value_tr: null, status: "upcoming", chips: [] },
        { item_id: "allergy_list", label_tr: "Alerjiler", value_tr: null, status: "skipped", chips: [] },
      ],
    },
  ],
});

/** The same panel after `current_medicines` was confirmed. */
const later = (): Collected => {
  const c = base();
  c.progress = { done: 2, total: 4 };
  c.sections[1]!.progress = { done: 1, total: 2 };
  c.sections[1]!.items[0] = { ...c.sections[1]!.items[0]!, status: "done" };
  return c;
};

function media({ wide = false, reduced = false } = {}) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: (query === WIDE_QUERY && wide) || (query.includes("prefers-reduced-motion") && reduced),
        media: query,
        onchange: null,
        addEventListener() {},
        removeEventListener() {},
        addListener() {},
        removeListener() {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  );
}

function panel(collected: Collected, opts: { lang?: Lang; fixFor?: Parameters<typeof CollectedPanel>[0]["fixFor"]; quiet?: boolean } = {}) {
  const el = (c: Collected, quiet = opts.quiet) => (
    <I18nProvider lang={opts.lang ?? "tr"}>
      <input aria-label="composer" />
      <CollectedPanel collected={c} fixFor={opts.fixFor} quiet={quiet} />
    </I18nProvider>
  );
  const r = render(el(collected));
  return { ...r, update: (c: Collected, quiet?: boolean) => r.rerender(el(c, quiet)) };
}

const row = (label: string) => screen.getByText(label).closest("li")!;

afterEach(() => {
  vi.useRealTimers();
});

describe("collected panel: wide kiosk side panel", () => {
  it("shows the title, the overall count and sections in order with their own counts", () => {
    media({ wide: true });
    panel(base());
    const aside = screen.getByRole("complementary", { name: tr.collected.title });
    expect(within(aside).getByText("1/4 tamamlandı")).toBeInTheDocument();
    const toggles = within(aside).getAllByRole("button", { expanded: true });
    expect(toggles.map((b) => b.textContent)).toEqual(expect.arrayContaining([expect.stringContaining("Şikâyetiniz1/2")]));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("marks every status with its glyph and words (never colour alone)", () => {
    media({ wide: true });
    panel(base());
    expect(row("Ana şikâyet")).toHaveAttribute("data-status", "done");
    expect(row("Ana şikâyet").querySelector(".cp-glyph--done")).not.toBeNull();
    expect(within(row("Ana şikâyet")).getByText(tr.collected.status.done)).toHaveClass("pw-sr-only");
    expect(row("Başlangıç zamanı").querySelector(".cp-glyph--asking")).not.toBeNull();
    expect(within(row("Başlangıç zamanı")).getByText("Şimdi soruluyor")).toBeInTheDocument();
    expect(row("Düzenli kullanılan ilaç").querySelector(".cp-glyph--to_check")).not.toBeNull();
    expect(within(row("Düzenli kullanılan ilaç")).getByText("Kontrol edilecek")).toBeInTheDocument();
    expect(within(row("Düzenli kullanılan ilaç")).getByText("Evet")).toBeInTheDocument();
    expect(within(row("Kullanılan ilaçlar")).getByText("Sırada")).toBeInTheDocument();
    expect(row("Kullanılan ilaçlar").querySelector(".cp-glyph--upcoming")).not.toBeNull();
    expect(within(row("Alerjiler")).getByText("Atlandı")).toBeInTheDocument();
  });

  it("truncates a long value and shows it in full on tap; collapses a section", () => {
    media({ wide: true });
    panel(base());
    const value = screen.getByText(/Göğsümde baskı var/);
    expect(value).toHaveAttribute("data-clamp");
    fireEvent.click(within(row("Ana şikâyet")).getByRole("button", { expanded: false }));
    expect(value).not.toHaveAttribute("data-clamp");
    const section = screen.getByRole("button", { name: /Şikâyetiniz/ });
    fireEvent.click(section);
    expect(section).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("Ana şikâyet").closest("ul")).not.toBeVisible();
  });

  it("renders multi-choice values and structured medicines as chips", () => {
    media({ wide: true });
    const c = base();
    c.sections[1]!.items[1] = {
      item_id: "medicine_list",
      label_tr: "Kullanılan ilaçlar",
      value_tr: "aspirin, metformin",
      status: "done",
      chips: [],
      entries: [{ name: "Aspirin", dose: "100 mg" }, { name: "Metformin", dose: null, frequency: "günde 2" }],
    };
    c.sections[0]!.items[1] = { item_id: "symptoms", label_tr: "Belirtiler", value_tr: "Öksürük, Ateş", status: "done", chips: ["Öksürük", "Ateş"] };
    panel(c);
    const meds = row("Kullanılan ilaçlar");
    expect([...meds.querySelectorAll(".cp-chip")].map((e) => e.textContent)).toEqual(["Aspirin · 100 mg", "Metformin · günde 2"]);
    expect([...row("Belirtiler").querySelectorAll(".cp-chip")].map((e) => e.textContent)).toEqual(["Öksürük", "Ateş"]);
  });

  it("offers Düzelt only where the conversation can reopen the item, else shows it read-only", () => {
    media({ wide: true });
    const fix = vi.fn();
    panel(base(), { fixFor: (item) => (item.item_id === "chief_complaint" ? fix : null) });
    fireEvent.click(within(row("Ana şikâyet")).getByRole("button", { expanded: false }));
    fireEvent.click(screen.getByRole("button", { name: tr.collected.fixLabel("Ana şikâyet") }));
    expect(fix).toHaveBeenCalledTimes(1);
    fireEvent.click(within(row("Düzenli kullanılan ilaç")).getByRole("button", { expanded: false }));
    expect(within(row("Düzenli kullanılan ilaç")).queryByRole("button", { name: /düzelt/i })).toBeNull();
    // Upcoming and asking rows are not buttons at all.
    expect(within(row("Kullanılan ilaçlar")).queryByRole("button")).toBeNull();
  });

  it("shows the read-only note for a done item that cannot be reopened here", () => {
    media({ wide: true });
    panel(base(), { fixFor: () => null });
    fireEvent.click(within(row("Ana şikâyet")).getByRole("button", { expanded: false }));
    expect(within(row("Ana şikâyet")).getByText(tr.collected.readOnly)).toBeVisible();
  });
});

describe("collected panel: done animation and reduced motion", () => {
  it("draws the check in once when an item becomes done, then settles", () => {
    vi.useFakeTimers();
    media({ wide: true });
    const { update } = panel(base());
    expect(row("Düzenli kullanılan ilaç")).not.toHaveClass("cp-row--fresh");
    update(later());
    expect(row("Düzenli kullanılan ilaç")).toHaveClass("cp-row--fresh");
    expect(row("Ana şikâyet")).not.toHaveClass("cp-row--fresh"); // already done before
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(row("Düzenli kullanılan ilaç")).not.toHaveClass("cp-row--fresh");
  });

  it("does not animate under prefers-reduced-motion", async () => {
    media({ wide: true, reduced: true });
    const { update } = panel(base());
    await act(async () => undefined); // reduced motion is read after mount
    update(later());
    expect(row("Düzenli kullanılan ilaç")).toHaveAttribute("data-status", "done");
    expect(row("Düzenli kullanılan ilaç")).not.toHaveClass("cp-row--fresh");
  });

  it("newlyDone finds only items that changed to done", () => {
    expect(newlyDone(null, later())).toEqual([]);
    expect(newlyDone(base(), later()).map((i) => i.item_id)).toEqual(["current_medicines"]);
    expect(newlyDone(later(), later())).toEqual([]);
  });
});

describe("collected panel: accessibility", () => {
  it("announces new completions politely, debounced, and never moves focus", () => {
    vi.useFakeTimers();
    media({ wide: true });
    const { update } = panel(base());
    const input = screen.getByRole("textbox", { name: "composer" });
    input.focus();
    const live = screen.getByRole("status");
    expect(live).toHaveAttribute("aria-live", "polite");
    expect(live).toHaveTextContent("");
    update(later());
    expect(live).toHaveTextContent(""); // debounced
    act(() => {
      vi.advanceTimersByTime(ANNOUNCE_DEBOUNCE_MS + 10);
    });
    expect(live).toHaveTextContent("Tamamlandı: Düzenli kullanılan ilaç");
    expect(document.activeElement).toBe(input);
  });

  it("holds the announcement while the booth is speaking", () => {
    vi.useFakeTimers();
    media({ wide: true });
    const { update } = panel(base(), { quiet: true });
    update(later(), true);
    act(() => {
      vi.advanceTimersByTime(ANNOUNCE_DEBOUNCE_MS * 3);
    });
    expect(screen.getByRole("status")).toHaveTextContent("");
    update(later(), false);
    act(() => {
      vi.advanceTimersByTime(ANNOUNCE_DEBOUNCE_MS + 10);
    });
    expect(screen.getByRole("status")).toHaveTextContent("Tamamlandı: Düzenli kullanılan ilaç");
  });

  it("mirrors for Arabic (rtl) with the Arabic catalogue words", () => {
    media({ wide: true });
    const c = base();
    c.language = "ar";
    panel(c, { lang: "ar" });
    expect(document.documentElement.dir).toBe("rtl");
    expect(screen.getByRole("complementary", { name: ar.collected.title })).toBeInTheDocument();
    expect(screen.getByText(ar.collected.progress(1, 4))).toBeInTheDocument();
    expect(screen.getByText(ar.collected.status.to_check)).toBeInTheDocument();
  });

  it("has every catalogue string in all four languages", () => {
    for (const d of [tr, en, ar, ru]) {
      expect(d.collected.title).toBeTruthy();
      expect(d.collected.fix).toBeTruthy();
      expect(d.collected.progress(5, 12)).toContain("5/12");
      for (const k of ["done", "to_check", "asking", "upcoming", "skipped"] as const) expect(d.collected.status[k]).toBeTruthy();
    }
    expect(tr.collected.title).toBe("Topladığımız bilgiler");
    expect(tr.collected.progress(5, 12)).toBe("5/12 tamamlandı");
    expect(tr.collected.status.to_check).toBe("Kontrol edilecek");
    expect(tr.collected.status.asking).toBe("Şimdi soruluyor");
    expect(tr.collected.status.upcoming).toBe("Sırada");
    expect(tr.collected.fix).toBe("Düzelt");
  });
});

describe("collected panel: narrow screens", () => {
  it("shows a summary pill that opens the list in a bottom sheet", () => {
    media({ wide: false });
    panel(base());
    expect(screen.queryByRole("complementary")).toBeNull();
    const pill = screen.getByRole("button", { name: `${tr.collected.open}, 1/4 tamamlandı` });
    expect(pill).toHaveTextContent("1/4 tamamlandı");
    fireEvent.click(pill);
    const sheet = screen.getByRole("dialog", { name: tr.collected.title });
    expect(within(sheet).getByText("Ana şikâyet")).toBeInTheDocument();
    expect(within(sheet).getByText("Kontrol edilecek")).toBeInTheDocument();
  });

  it("closes the sheet before reopening an item from it", () => {
    media({ wide: false });
    const fix = vi.fn();
    panel(base(), { fixFor: (item) => (item.item_id === "chief_complaint" ? fix : null) });
    fireEvent.click(screen.getByRole("button", { name: /1\/4 tamamlandı/ }));
    const sheet = screen.getByRole("dialog");
    fireEvent.click(within(sheet).getAllByRole("button", { expanded: false }).find((b) => b.textContent?.includes("Ana şikâyet"))!);
    fireEvent.click(within(sheet).getByRole("button", { name: tr.collected.fixLabel("Ana şikâyet") }));
    expect(fix).toHaveBeenCalledTimes(1);
  });
});

describe("collected panel: schema and the conversation", () => {
  it("parses the api block, drops unreadable medicine entries and hides an unreadable panel", () => {
    const state = (collected: unknown) =>
      SessionState.parse({ session_id: "s", screen: "question", progress: { answered: 0, estimated_total: 1, fraction: 0 }, mode: "typed", collected });
    const c = base();
    c.sections[1]!.items[1] = { ...c.sections[1]!.items[1]!, entries: [{ name: "Aspirin" }, { nope: 1 }] as never };
    expect(state(c).collected?.sections[1]?.items[1]?.entries).toEqual([{ name: "Aspirin" }]);
    expect(state(null).collected).toBeNull();
    expect(state({ sections: "x" }).collected).toBeNull();
    expect(state(undefined).collected).toBeUndefined();
  });

  it("sits beside the conversation on a question screen", async () => {
    media({ wide: true });
    const fixture = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
    fixture.collected = base();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/interpret") || url.includes("/booth/phrases") || url.endsWith("/tts"))
        return new Response(JSON.stringify({ error: { code: "not_found", message_tr: "Yok", retryable: false } }), { status: 404, headers: { "content-type": "application/json" } });
      return new Response(JSON.stringify(fixture), { status: 200, headers: { "content-type": "application/json" } });
    });
    const booth = { ...(ctx as BoothContext), features: { research_enabled: false } };
    render(<SessionRunner booth={booth} sessionId={booth.session_id ?? ""} />);
    const aside = await screen.findByRole("complementary", { name: tr.collected.title });
    expect(aside.closest(".cp-layout")).toHaveAttribute("data-panel", "side");
    expect(within(aside).getByText("Ana şikâyet")).toBeInTheDocument();
  });

  it("is not shown without a panel from the api (older api, before a department, RED)", async () => {
    media({ wide: true });
    const fixture = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
    fixture.collected = null;
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(fixture), { status: 200, headers: { "content-type": "application/json" } }));
    const booth = { ...(ctx as BoothContext), features: { research_enabled: false } };
    render(<SessionRunner booth={booth} sessionId={booth.session_id ?? ""} />);
    await screen.findByRole("textbox", { name: "Mesajınız" });
    expect(screen.queryByRole("complementary", { name: tr.collected.title })).toBeNull();
  });
});
