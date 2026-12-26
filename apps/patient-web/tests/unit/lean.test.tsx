import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { I18nProvider } from "@/i18n/context";
import { EntryChips } from "@/chat/EntryChips";
import { recognised, type EntryDraft, type ListKind } from "@/chat/entries";
import { BoothContext, ClarifyStep, ListEntry, type ClarifyTap } from "@/lib/schemas";
import { DICTS, LANGS } from "@/i18n";
import { tr } from "@/i18n/tr";
import ctx from "../fixtures/context_session.json";
import summary from "../fixtures/summary.json";

/**
 * Fewer confirmation taps (ONVIZIT_LEAN_CONFIRM, default off): exact lexicon hits in a list answer come
 * pre-accepted (shown, still correctable, sent with the one "Tamam, devam"); an exact medicine goes straight to
 * "Ne için kullanıyorsunuz?"; the read-back is confirmed and signed with one "Onaylıyorum ve imzalıyorum" under
 * the full text and the statements it makes. Off, nothing changes. The receipts' "Düzelt" is quiet (all builds).
 */

const { SessionRunner } = await import("@/booth/BoothApp");

const entry = (e: Partial<ListEntry> & { said: string }): ListEntry => ListEntry.parse({ name: null, match: "unknown", score: 0, status: "unknown", ...e });

const penicillin = entry({ said: "penisilin", heard: "penisilin", name: "penisilin", match: "exact", score: 1, status: "ok" });
const nickel = entry({ said: "nikel", heard: "nikel", name: "Nikel", match: "exact", score: 1, status: "ok" });
const tomato = entry({ said: "pamador", heard: "pamador", name: "Domates", display: "Domates (pamador)", match: "exact", score: 1, status: "ok" });
const fuzzy = entry({ said: "penisilim", heard: "penisilim", name: "penisilin", match: "fuzzy", score: 0.8, status: "check", suggestions: ["penisilin"] });
const diabetes = entry({ said: "şeker", heard: "şeker", name: "Diyabet", match: "exact", score: 1, status: "ok" });
const beloc = entry({ said: "Beloc", heard: "Beloc", name: "Beloc", ingredient: "metoprolol", match: "exact", score: 1, status: "ok", clarify: "verify" });

function chips(entries: ListEntry[], kind: ListKind, lean: boolean, clarify?: (e: ListEntry, m: "dig" | "verify", h: readonly ClarifyTap[]) => Promise<ClarifyStep>) {
  const onDone = vi.fn<(d: EntryDraft[]) => void>();
  render(
    <I18nProvider lang="tr">
      <EntryChips entries={entries} kind={kind} voice={false} onDone={onDone} lean={lean} clarify={clarify ? vi.fn(clarify) : undefined} />
    </I18nProvider>,
  );
  return onDone;
}

afterEach(() => vi.restoreAllMocks());

describe("recognised entries", () => {
  it("only an exact, sure lexicon hit of a medicine or an allergy, heard as its own name, is recognised", () => {
    expect(recognised(penicillin, "allergies")).toBe(true);
    expect(recognised(nickel, "allergies")).toBe(true);
    expect(recognised(fuzzy, "allergies")).toBe(false);
    // A dialect word ("pamador") is shown with the lexicon name: still checked by a tap.
    expect(recognised(tomato, "allergies")).toBe(false);
    // Conditions are never pre-accepted (sim r5 R5-C2: "şeker babam var" read as the patient's diabetes).
    expect(recognised(diabetes, "conditions")).toBe(false);
    // A medicine the clarification verifies is asked "Ne için kullanıyorsunuz?" instead.
    expect(recognised(beloc, "medicines")).toBe(false);
  });

  it("lean: exact hits are shown settled, 'Tamam, devam' is one tap, and each is still correctable", async () => {
    const onDone = chips([penicillin, nickel], "allergies", true);
    expect(screen.queryByRole("button", { name: tr.meds.yes })).toBeNull();
    const done = screen.getByRole("button", { name: tr.meds.done });
    expect(done).toBeEnabled();
    expect(screen.getAllByRole("button", { name: tr.meds.fix })).toHaveLength(2);
    await userEvent.click(done);
    expect(onDone.mock.calls[0]![0].map((d) => [d.decision, d.name])).toEqual([
      ["confirmed", "penisilin"],
      ["confirmed", "Nikel"],
    ]);
  });

  it("lean: 'Düzelt' on a pre-accepted entry opens it again; the list waits until it is settled", async () => {
    const onDone = chips([penicillin], "allergies", true);
    await userEvent.click(screen.getByRole("button", { name: tr.meds.fix }));
    const done = screen.getByRole("button", { name: tr.meds.done });
    expect(done).toBeDisabled();
    const field = screen.getByRole("textbox", { name: tr.meds.medicineName });
    await userEvent.clear(field);
    await userEvent.type(field, "amoksisilin{Enter}");
    expect(done).toBeEnabled();
    await userEvent.click(done);
    expect(onDone.mock.calls[0]![0].map((d) => [d.decision, d.name])).toEqual([["corrected", "amoksisilin"]]);
  });

  it("lean: an unsure name and a condition still get their own 'Evet'", () => {
    chips([fuzzy], "allergies", true);
    expect(screen.getByRole("button", { name: tr.meds.yes })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.meds.done })).toBeDisabled();
  });

  it("lean: a condition is never pre-accepted", () => {
    chips([diabetes], "conditions", true);
    expect(screen.getByRole("button", { name: tr.meds.yes })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.meds.done })).toBeDisabled();
  });

  it("off: every entry waits for its own tap, as before", () => {
    chips([penicillin], "allergies", false);
    expect(screen.getByRole("button", { name: tr.meds.yes })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.meds.done })).toBeDisabled();
  });

  it("lean: an exact medicine goes straight to 'Ne için kullanıyorsunuz?' (no 'Evet' first); 'Düzelt' stays", async () => {
    const indication = ClarifyStep.parse({ kind: "question", question: "indication", choices: { answer: ["blood_pressure", "other"] }, max_turns: 5 });
    const done = ClarifyStep.parse({ kind: "done", outcome: "picked", max_turns: 5, result: { outcome: "picked", name: "Beloc", ingredient: "metoprolol" } });
    const onDone = chips([beloc], "medicines", true, async (_e, mode, h) => {
      expect(mode).toBe("verify");
      return h.length ? done : indication;
    });
    expect(await screen.findByText(tr.medClarify.questions.indication)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: tr.meds.yes })).toBeNull();
    expect(screen.getByRole("button", { name: tr.meds.fix })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.medClarify.indication.blood_pressure }));
    const go = screen.getByRole("button", { name: tr.meds.done });
    await waitFor(() => expect(go).toBeEnabled());
    await userEvent.click(go);
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "confirmed", name: "Beloc" });
  });
});

// --- read-back and signing --------------------------------------------------------------------

type Call = { url: string; body: unknown };

async function readbackState() {
  return structuredClone((await import("../fixtures/states/readback.json")).default) as Record<string, unknown>;
}

function mockApi(state: Record<string, unknown>) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null });
    const body = url.endsWith("/summary") ? summary : url.endsWith("/signature") ? { signed_document_id: "d1", document_hash: summary.document_hash, signed_at: "2026-12-12T10:00:00Z" } : state;
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

/** A PNG data URL long enough to pass the signature export's "real PNG" check. */
const PNG_URL = `data:image/png;base64,${"iVBORw0KGgo".padEnd(160, "A")}`;

function stubCanvas(dataUrl = PNG_URL) {
  // Any drawing call is a no-op; property writes are accepted.
  const g = new Proxy({}, { get: () => () => undefined, set: () => true }) as unknown as CanvasRenderingContext2D;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => g) as unknown as HTMLCanvasElement["getContext"]);
  vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue(dataUrl);
}

const leanBooth = BoothContext.parse({ ...ctx, features: { ...ctx.features, lean_confirm: true } });
const plainBooth = BoothContext.parse(ctx);

describe("lean read-back: one 'Onaylıyorum ve imzalıyorum' under the full text", () => {
  it("the flag defaults off in the booth context", () => {
    expect(plainBooth.features.lean_confirm ?? false).toBe(false);
    expect(leanBooth.features.lean_confirm).toBe(true);
  });

  it("shows the full text and the statements; no separate 'Evet, doğru' and no checkboxes", async () => {
    mockApi(await readbackState());
    render(<SessionRunner booth={leanBooth} sessionId={leanBooth.session_id ?? ""} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    expect(document.querySelector(".pw-readback-text")).toHaveTextContent(summary.readback_text_tr);
    expect(screen.queryByRole("button", { name: tr.finish.confirmYes })).toBeNull();
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    const statements = screen.getByRole("list", { name: tr.readback.leanAttestIntro });
    expect(within(statements).getByText(tr.readback.attestReadTyped)).toBeInTheDocument();
    expect(within(statements).getByText(tr.readback.attestContent)).toBeInTheDocument();
    expect(within(statements).getByText(tr.readback.attestKvkk)).toBeInTheDocument();
    // "Düzeltmek istiyorum" is still there.
    expect(screen.getByRole("button", { name: tr.finish.confirmFix })).toBeInTheDocument();
    // The pad is open at once; the button waits for a signature.
    expect(screen.getByRole("img", { name: tr.readback.signLabel })).not.toHaveAttribute("aria-disabled");
    expect(screen.getByRole("button", { name: tr.readback.leanSign })).toBeDisabled();
  });

  it("one tap after the signature sends every statement with it", async () => {
    stubCanvas();
    const calls = mockApi(await readbackState());
    render(<SessionRunner booth={leanBooth} sessionId={leanBooth.session_id ?? ""} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    await userEvent.click(screen.getByRole("button", { name: tr.readback.typedSignature }));
    fireEvent.change(screen.getByRole("textbox", { name: tr.readback.signLabel }), { target: { value: "Ayşe Yılmaz" } });
    const go = screen.getByRole("button", { name: tr.readback.leanSign });
    await waitFor(() => expect(go).toBeEnabled());
    await userEvent.click(go);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/signature"))).toBe(true));
    const body = calls.find((c) => c.url.endsWith("/signature"))!.body as { attestations: string[] };
    expect([...body.attestations].sort()).toEqual(["content_correct", "kvkk_ack", "read_aloud"]);
  });

  it("a signature no canvas can read keeps the button off and says so under the pad (Safari 'data:,')", async () => {
    stubCanvas("data:,");
    const calls = mockApi(await readbackState());
    render(<SessionRunner booth={leanBooth} sessionId={leanBooth.session_id ?? ""} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    expect(screen.queryByText(tr.readback.signatureUnreadable)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: tr.readback.typedSignature }));
    fireEvent.change(screen.getByRole("textbox", { name: tr.readback.signLabel }), { target: { value: "Ayşe Yılmaz" } });
    expect(await screen.findByText(tr.readback.signatureUnreadable)).toBeInTheDocument();
    const go = screen.getByRole("button", { name: tr.readback.leanSign });
    expect(go).toBeDisabled();
    await userEvent.click(go);
    expect(calls.some((c) => c.url.endsWith("/signature"))).toBe(false);
  });

  it("'Düzeltmek istiyorum' closes the signing until the patient goes back", async () => {
    mockApi(await readbackState());
    render(<SessionRunner booth={leanBooth} sessionId={leanBooth.session_id ?? ""} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    await userEvent.click(screen.getByRole("button", { name: tr.finish.confirmFix }));
    expect(screen.getByText(tr.finish.fixBody)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: tr.readback.signLabel })).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(screen.getByRole("button", { name: tr.finish.fixBack }));
    expect(screen.getByRole("img", { name: tr.readback.signLabel })).not.toHaveAttribute("aria-disabled");
  });

  it("off: the read-back keeps 'Evet, doğru' and the three checkboxes", async () => {
    mockApi(await readbackState());
    render(<SessionRunner booth={plainBooth} sessionId={plainBooth.session_id ?? ""} />);
    await screen.findByRole("heading", { level: 1, name: "Lütfen bu metni okuyup kontrol edin" });
    expect(screen.getByRole("button", { name: tr.finish.confirmYes })).toBeInTheDocument();
    expect(screen.getAllByRole("checkbox")).toHaveLength(3);
    expect(screen.queryByRole("button", { name: tr.readback.leanSign })).toBeNull();
  });

  it("the new (draft) strings exist in every patient language", () => {
    for (const lang of LANGS) {
      expect(DICTS[lang].readback.leanSign.trim(), lang).not.toBe("");
      expect(DICTS[lang].readback.leanAttestIntro.trim(), lang).not.toBe("");
    }
  });
});

// --- quiet "Düzelt" under the answers (every build: no new text) ------------------------------

describe("receipts: one visible 'Düzelt' (the latest answer), any answer still tappable to fix", () => {
  async function state(name: string) {
    return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
  }

  it("older receipts keep 'Düzelt' for focus and hover only; tapping the answer itself reopens its question", async () => {
    const [q1, q2, q3] = [await state("question_1"), await state("question_2"), await state("question_3")];
    let answered = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/booth/phrases") || url.endsWith("/tts")) return new Response(JSON.stringify({ error: { code: "not_found", message_tr: "Yok", retryable: false } }), { status: 404 });
      if (method === "POST" && url.endsWith("/answers")) answered += 1;
      const body = answered === 0 ? q1 : answered === 1 ? q2 : q3;
      return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
    });
    render(<SessionRunner booth={plainBooth} sessionId={plainBooth.session_id ?? ""} />);
    await screen.findByText(/kolunuza/, { selector: ".pw-bubble__text" });
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await screen.findByText(/aspirin/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "100{Enter}");
    await screen.findByText(/hangileri/, { selector: ".pw-bubble__text" });
    await waitFor(() => expect(document.querySelectorAll(".pw-receipt")).toHaveLength(2));
    const [older, latest] = [...document.querySelectorAll<HTMLElement>(".pw-receipt")];
    // Still a real, focusable button on both (keyboard and screen readers); only the latest is shown at rest.
    expect(older!.querySelector(".pw-factcard__fix")).toHaveTextContent(tr.chat.fix);
    expect(older).toHaveAttribute("data-quiet-fix");
    expect(latest).not.toHaveAttribute("data-quiet-fix");
    // A tap on the older answer's own bubble reopens its question.
    await userEvent.click(screen.getByText("Hayır", { selector: ".pw-chat__item--patient .pw-bubble__text" }));
    expect(await screen.findByText(tr.chat.fixReopen, { selector: ".pw-bubble__text" })).toBeInTheDocument();
  });
});
