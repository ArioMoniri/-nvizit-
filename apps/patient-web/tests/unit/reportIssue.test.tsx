import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { DICTS } from "@/i18n";
import { APP_VERSION, bindLineTiming, lineShown, lineStarted, NOTE_MAX, recentLines, reportLine, resetLineTiming, setLineItem } from "@/lib/lineTiming";
import { ReportIssueButton } from "@/stage/ReportIssueButton";
import { ReportLine, SENT_MS } from "@/stage/ReportLine";

/** RB-57: the booth's "Sorun bildir": the entry, the sheet, and what a report sends. */
const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c";
const SHA = "b".repeat(64);
let posts: Array<{ url: string; body: Record<string, unknown> }> = [];
let status = 201;

beforeEach(() => {
  posts = [];
  status = 201;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      posts.push({ url, body: JSON.parse(String(init.body ?? "{}")) as Record<string, unknown> });
      const ok = status < 300;
      return new Response(JSON.stringify(ok ? { reported: true } : { error: { code: "unavailable", message: "x" } }), { status, headers: { "Content-Type": "application/json" } });
    }),
  );
  resetLineTiming();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const reports = () => posts.filter((p) => p.url.endsWith("/line-reports"));

describe("the lines a report can be about", () => {
  it("keeps the line on screen first, even when an older line is said after it, and the one before", () => {
    bindLineTiming(SID);
    setLineItem("onset");
    lineShown("Merhaba.", null);
    lineShown("Ne zamandır var?", `/api/v1/clips/${SHA}.mp3`);
    // The voice catches up with the first line late: it does not move ahead of the one on screen.
    lineStarted("Merhaba.", null)("viva");
    expect(recentLines().map((l) => l.text)).toEqual(["Ne zamandır var?", "Merhaba."]);
    expect(recentLines()[0]).toMatchObject({ clip: SHA, clipUrl: `/api/v1/clips/${SHA}.mp3`, live: false, item_id: "onset" });
    expect(recentLines()[1]).toMatchObject({ live: true, speaker: "viva" });
    // A third line pushes the oldest out; only two are kept.
    lineShown("Ateşiniz var mı?", null);
    expect(recentLines().map((l) => l.text)).toEqual(["Ateşiniz var mı?", "Ne zamandır var?"]);
    bindLineTiming(null);
    expect(recentLines()).toEqual([]);
  });

  it("sends the chosen line's ids, the screen and the build, a note of at most 200 characters; never the words", async () => {
    bindLineTiming(SID);
    setLineItem("fever_present");
    lineShown("Ateşiniz var mı?", `/api/v1/clips/${SHA}.mp3`);
    const [line] = recentLines();
    expect(await reportLine("media", "x".repeat(260), { line, screen: "question", speaker: "vela" })).toBe(true);
    const sent = reports()[0]!.body;
    expect(sent).toMatchObject({ category: "media", item_id: "fever_present", clip_id: SHA, live: false, speaker: "vela", screen: "question", app_version: APP_VERSION });
    expect((sent.note as string).length).toBe(NOTE_MAX);
    expect(sent.wording_id).toMatch(/^[a-f0-9]{16}$/);
    expect(JSON.stringify(sent)).not.toContain("Ateş");
    // A screen name the api would refuse is left out; with no line, the question on screen is named.
    expect(await reportLine("other", "", { line: null, screen: "Bad Screen", itemId: "onset" })).toBe(true);
    expect(reports()[1]!.body).toMatchObject({ item_id: "onset", wording_id: null, clip_id: null });
    expect(reports()[1]!.body).not.toHaveProperty("screen");
  });
});

function Sheet(props: Partial<Parameters<typeof ReportLine>[0]> & { lang?: "tr" | "ar" | "en" | "ru" }) {
  const { lang = "tr", ...rest } = props;
  return (
    <I18nProvider lang={lang}>
      <ReportLine open onClose={() => undefined} speaker="viva" screen="question" itemId="fever_present" {...rest} />
    </I18nProvider>
  );
}

describe("the Sorun bildir sheet", () => {
  // Owner decision 121's signed wording only (tr/en/ar/ru); #328's newer labels wait on the owner's sign-off
  // (orchestrator, 2026-12-24): no quoted line, no previous switch, no replay, no note hint or counter.
  it("is a modal dialog in decision 121's signed words, with nothing unsigned around the reasons", async () => {
    bindLineTiming(SID);
    lineShown("Önceki satır.", null);
    lineShown("Ateşiniz var mı?", `/api/v1/clips/${SHA}.mp3`);
    render(<Sheet onReplay={vi.fn()} />);
    const dialog = screen.getByRole("dialog", { name: "Bir sorun mu var?" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(within(dialog).getByText(DICTS.tr.stage.report.body)).toBeInTheDocument();
    expect(dialog.querySelector(".rp-quote")).toBeNull();
    expect(within(dialog).queryByRole("switch")).toBeNull();
    expect(within(dialog).queryByRole("button", { name: /dinle/i })).toBeNull();
    expect(dialog.textContent).not.toContain("Ateşiniz var mı?");
  });

  it("lists the four signed reasons in full as one radio group; Gönder waits for one; the note is limited", async () => {
    bindLineTiming(SID);
    lineShown("Ateşiniz var mı?", null);
    render(<Sheet />);
    const group = screen.getByRole("radiogroup", { name: DICTS.tr.stage.report.body });
    const radios = within(group).getAllByRole("radio");
    expect(radios.map((r) => r.textContent)).toEqual(["Yanlış telaffuz", "Soru yanlış ya da kafa karıştırıcı", "Ses ya da görüntü sorunu", "Başka bir şey"]);
    // One stop in the tab order (the radio group's roving focus).
    expect(radios.filter((r) => r.tabIndex === 0)).toHaveLength(1);
    const send = screen.getByRole("button", { name: "Gönder" });
    expect(send).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(send);
    expect(reports()).toHaveLength(0);
    // Arrow keys choose.
    radios[0]!.focus();
    fireEvent.keyDown(radios[0]!, { key: "ArrowDown" });
    expect(radios[1]).toHaveAttribute("aria-checked", "true");
    fireEvent.keyDown(radios[1]!, { key: "End" });
    expect(radios[3]).toHaveAttribute("aria-checked", "true");
    expect(send).toHaveAttribute("aria-disabled", "false");
    const note = screen.getByRole("textbox", { name: "Kısa bir not (isteğe bağlı)" });
    expect(note).toHaveAttribute("maxLength", String(NOTE_MAX));
  });

  it("says thank you in place, then closes as sent; a failure stays in the sheet", async () => {
    bindLineTiming(SID);
    lineShown("Ateşiniz var mı?", null);
    const onClose = vi.fn();
    status = 503;
    render(<Sheet onClose={onClose} />);
    await userEvent.click(screen.getByRole("radio", { name: "Ses ya da görüntü sorunu" }));
    await userEvent.click(screen.getByRole("button", { name: "Gönder" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(DICTS.tr.stage.report.failed);
    expect(onClose).not.toHaveBeenCalled();
    status = 201;
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    fireEvent.click(screen.getByRole("button", { name: "Gönder" }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(screen.getByRole("status")).toHaveTextContent("Teşekkürler, ilettik.");
    expect(onClose).not.toHaveBeenCalled();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SENT_MS);
    });
    expect(onClose).toHaveBeenCalledWith("sent");
    expect(reports().map((r) => r.body.category)).toEqual(["media", "media"]);
  });

  it.each(["tr", "en", "ar", "ru"] as const)("renders only the signed report lines in %s (decision 121)", async (lang) => {
    bindLineTiming(SID);
    lineShown("Ateşiniz var mı?", null);
    render(<Sheet lang={lang} onReplay={vi.fn()} />);
    const signed = new Set(Object.values(DICTS[lang].stage.report));
    const dialog = screen.getByRole("dialog");
    const walker = document.createTreeWalker(dialog, NodeFilter.SHOW_TEXT);
    const shown: string[] = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) if (n.textContent?.trim()) shown.push(n.textContent.trim());
    expect(shown.length).toBeGreaterThan(5);
    expect(shown.filter((t) => !signed.has(t))).toEqual([]);
  });

  it("Escape (the dialog's cancel) and Vazgeç close it as cancelled, sending nothing", async () => {
    const onClose = vi.fn();
    render(<Sheet onClose={onClose} />);
    const dialog = screen.getByRole("dialog");
    fireEvent(dialog, new Event("cancel", { cancelable: true }));
    expect(onClose).toHaveBeenLastCalledWith("cancel");
    await userEvent.click(screen.getByRole("button", { name: "Vazgeç" }));
    expect(onClose).toHaveBeenCalledTimes(2);
    expect(reports()).toHaveLength(0);
    // No quoted line (its words are not signed, decision 121 only): nothing about the line on screen.
    expect(dialog.querySelector(".rp-quote")).toBeNull();
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it("Tab and Shift+Tab stay inside the sheet", async () => {
    bindLineTiming(SID);
    lineShown("Bir.", null);
    lineShown("İki.", null);
    render(
      <>
        <button type="button">outside</button>
        <Sheet onReplay={() => undefined} />
      </>,
    );
    const dialog = screen.getByRole("dialog");
    const inside = [...dialog.querySelectorAll<HTMLElement>("button, textarea")].filter((el) => el.tabIndex >= 0);
    inside.at(-1)!.focus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    // jsdom has no layout: the trap moves focus itself on the wrap.
    expect(dialog.contains(document.activeElement)).toBe(true);
    inside[0]!.focus();
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it.each(["en", "ar", "ru"] as const)("has every signed text in %s", (lang) => {
    const r = DICTS[lang].stage.report;
    for (const k of ["open", "title", "body", "pronunciation", "question", "media", "other", "noteLabel", "send", "cancel", "thanks", "failed"] as const) expect(r[k].length).toBeGreaterThan(2);
  });
});

describe("the Sorun bildir entry", () => {
  it("is a labelled button that opens a dialog, and is not there when hidden", async () => {
    const onOpen = vi.fn();
    const { rerender } = render(
      <I18nProvider lang="tr">
        <ReportIssueButton onOpen={onOpen} />
      </I18nProvider>,
    );
    const button = screen.getByRole("button", { name: "Bu satırla ilgili sorun bildir" });
    expect(button).toHaveAttribute("aria-haspopup", "dialog");
    await userEvent.click(button);
    expect(onOpen).toHaveBeenCalledOnce();
    rerender(
      <I18nProvider lang="tr">
        <ReportIssueButton onOpen={onOpen} hidden />
      </I18nProvider>,
    );
    expect(screen.queryByRole("button", { name: "Bu satırla ilgili sorun bildir" })).toBeNull();
  });
});
