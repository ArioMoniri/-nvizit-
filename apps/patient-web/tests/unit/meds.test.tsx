import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { I18nProvider } from "@/i18n/context";
import { EntryChips } from "@/chat/EntryChips";
import { applyToText, entryLabel, freqLabel, initialDrafts, listKind, pending, toConfirmed, type EntryDraft } from "@/chat/entries";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import { CollectedEntry, ListEntry, SessionState, type BoothContext, type Question } from "@/lib/schemas";
import { entryText } from "@/chat/CollectedPanel";
import type { Lang } from "@/i18n";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import ctx from "../fixtures/context_session.json";

/** Medicine capture: list entries as chips, the patient's confirmation / correction, Arabic right to left. */

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

const entry = (e: Partial<ListEntry> & { said: string }): ListEntry => ListEntry.parse({ name: null, match: "unknown", score: 0, status: "unknown", ...e });

const metformin = entry({
  said: "metformin 1000 mg günde iki kere",
  heard: "metformin",
  name: "metformin",
  ingredient: "metformin",
  dose: 1000,
  unit: "mg",
  frequency: { times: 2, per: "day", when: [], food: null, as_needed: false, every_other_day: false },
  match: "exact",
  score: 1,
  status: "ok",
});
const lantis = entry({
  said: "lantis 20 ünite akşam",
  heard: "lantis",
  name: "lantus",
  ingredient: "insulin glargin",
  dose: 20,
  unit: "unit",
  frequency: { times: null, per: null, when: ["evening"], food: null, as_needed: false, every_other_day: false },
  match: "fuzzy",
  score: 0.83,
  status: "check",
  reason: "fuzzy",
  suggestions: ["lantus", "levemir"],
});
const nameless = entry({ said: "tansiyon hapı", heard: "tansiyon hapı", drug_class: "antihypertensive", reason: "class_only" });

function chips(entries: ListEntry[], { lang = "tr" as Lang, voice = false, kind = "medicines" as const } = {}) {
  const onDone = vi.fn<(d: EntryDraft[]) => void>();
  render(
    <I18nProvider lang={lang}>
      <EntryChips entries={entries} kind={kind} voice={voice} onDone={onDone} />
    </I18nProvider>,
  );
  return onDone;
}

afterEach(() => vi.restoreAllMocks());

describe("list entries (labels and answer text)", () => {
  it("list items are known by id", () => {
    expect(listKind("medicine_list")).toBe("medicines");
    expect(listKind("current_medications")).toBe("medicines");
    expect(listKind("allergy_list")).toBe("allergies");
    expect(listKind("chronic_illness_list")).toBe("conditions");
    expect(listKind("main_complaint")).toBeNull();
  });

  it("a chip reads 'Metformin 1000 mg · günde 2' in the session language", () => {
    const [d] = initialDrafts([metformin]);
    expect(entryLabel(d!, tr, "tr")).toBe("Metformin 1000 mg · günde 2");
    expect(entryLabel(d!, en, "en")).toBe(`Metformin 1000 mg · ${en.meds.perDay("2")}`);
    expect(entryLabel(d!, ru, "ru")).toBe("Metformin 1000 мг · 2 раза в день");
    expect(entryLabel(d!, ar, "ar")).toContain("Metformin");
  });

  it("frequency words come from the catalogue", () => {
    expect(freqLabel(lantis.frequency, tr, "tr")).toBe("akşam");
    expect(freqLabel({ times: null, per: null, when: [], food: "fasting", as_needed: true, every_other_day: false }, tr, "tr")).toBe("aç karnına · gerektiğinde");
    expect(freqLabel(null, tr, "tr")).toBeNull();
  });

  it("every entry waits for the patient, even a matched one (sim r5 R5-C2: never confirmed unseen)", () => {
    const drafts = initialDrafts([metformin, lantis, nameless]);
    expect(drafts.map((d) => d.decision)).toEqual([null, null, null]);
    expect(pending(drafts)).toBe(true);
    expect(pending(drafts.slice(0, 1))).toBe(true);
    expect(pending([{ ...drafts[0]!, decision: "confirmed" }])).toBe(false);
  });

  it("a correction replaces the heard words; a typed name goes next to the words it names", () => {
    const [m, l, n] = initialDrafts([metformin, lantis, nameless]);
    const text = applyToText("Metformin 1000 mg, Lantis 20 ünite, bir de tansiyon hapı", [
      m!,
      { ...l!, decision: "corrected", name: "lantus" },
      { ...n!, decision: "typed", name: "Beloc" },
    ]);
    expect(text).toBe("Metformin 1000 mg, lantus 20 ünite, bir de tansiyon hapı (Beloc)");
    expect(applyToText("ilaç kullanıyorum", [{ ...n!, decision: "typed", name: "Beloc" }])).toBe("ilaç kullanıyorum, Beloc");
  });

  it("what is posted: a changed name drops the lexicon's ingredient, a skipped one has no name", () => {
    const [m, l, n] = initialDrafts([metformin, lantis, nameless]);
    const out = toConfirmed([{ ...m!, decision: "confirmed" }, { ...l!, decision: "corrected", name: "levemir" }, { ...n!, decision: "dont_know", name: null }]);
    expect(out[0]).toMatchObject({ name: "metformin", ingredient: "metformin", dose: 1000, unit: "mg", decision: "confirmed" });
    expect(out[1]).toMatchObject({ name: "levemir", ingredient: null, decision: "corrected", match: "fuzzy" });
    expect(out[2]).toMatchObject({ name: null, decision: "dont_know" });
  });
});

describe("entry chips", () => {
  it("an unsure name asks 'Bunu doğru mu duydum?' with Evet / Düzelt; Evet keeps it", async () => {
    const onDone = chips([metformin, lantis]);
    expect(screen.getByText("Metformin 1000 mg · günde 2")).toBeInTheDocument();
    expect(screen.getByText(tr.meds.heard)).toBeInTheDocument();
    const done = screen.getByRole("button", { name: tr.meds.done });
    expect(done).toBeDisabled();
    const yes = screen.getAllByRole("button", { name: tr.meds.yes });
    expect(yes).toHaveLength(2);
    await userEvent.click(yes[1]!);
    expect(done).toBeDisabled(); // the matched one too waits for its own tap
    await userEvent.click(yes[0]!);
    expect(done).toBeEnabled();
    await userEvent.click(done);
    const drafts = onDone.mock.calls[0]![0];
    expect(drafts.map((d) => [d.decision, d.name])).toEqual([
      ["confirmed", "metformin"],
      ["confirmed", "lantus"],
    ]);
  });

  it("a matched entry is shown with Evet pre-selected and Düzelt, and is kept only on the patient's tap", async () => {
    const onDone = chips([metformin]);
    expect(screen.getByText("Metformin 1000 mg · günde 2")).toBeInTheDocument();
    const yes = screen.getByRole("button", { name: tr.meds.yes });
    expect(yes).toHaveClass("pw-chip--primary");
    expect(screen.getByRole("button", { name: tr.meds.fix })).toBeInTheDocument();
    expect(screen.queryByText(tr.meds.heard)).toBeNull(); // not an unsure name
    const done = screen.getByRole("button", { name: tr.meds.done });
    expect(done).toBeDisabled();
    await userEvent.click(yes);
    await userEvent.click(done);
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "confirmed", name: "metformin" });
  });

  it("Düzelt on a matched entry opens the field", async () => {
    const onDone = chips([metformin]);
    await userEvent.click(screen.getByRole("button", { name: tr.meds.fix }));
    const field = screen.getByRole("textbox", { name: tr.meds.medicineName });
    expect(field).toHaveValue("metformin");
    await userEvent.clear(field);
    await userEvent.type(field, "Glifor{Enter}");
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "corrected", name: "Glifor" });
  });

  it("Düzelt opens the field with what was heard and the lexicon's spellings", async () => {
    const onDone = chips([lantis]);
    await userEvent.click(screen.getByRole("button", { name: tr.meds.fix }));
    const field = screen.getByRole("textbox", { name: tr.meds.medicineName });
    expect(field).toHaveValue("lantis");
    const suggest = screen.getByRole("group", { name: tr.meds.suggestions });
    expect(within(suggest).getByRole("button", { name: "levemir" })).toBeInTheDocument();
    await userEvent.click(within(suggest).getByRole("button", { name: "levemir" }));
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "corrected", name: "levemir" });
  });

  it("a typed correction is saved with Enter", async () => {
    const onDone = chips([lantis]);
    await userEvent.click(screen.getByRole("button", { name: tr.meds.fix }));
    const field = screen.getByRole("textbox", { name: tr.meds.medicineName });
    await userEvent.clear(field);
    await userEvent.type(field, "Lantus Solostar{Enter}");
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "corrected", name: "Lantus Solostar" });
  });

  it("a nameless one asks for the name on the box and can be skipped with 'Bilmiyorum'", async () => {
    const onDone = chips([nameless]);
    expect(screen.getByText(tr.meds.typeName)).toBeInTheDocument();
    expect(screen.getByText("Adını yazabilir misiniz? Kutunun üstünde yazar.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.meds.dontKnow }));
    expect(screen.getByText(`tansiyon hapı · ${tr.meds.nameUnknown}`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "dont_know", name: null });
  });

  it("a nameless one typed in is 'typed'", async () => {
    const onDone = chips([nameless]);
    await userEvent.type(screen.getByRole("textbox", { name: tr.meds.medicineName }), "Beloc");
    await userEvent.click(screen.getByRole("button", { name: tr.meds.save }));
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    expect(onDone.mock.calls[0]![0][0]).toMatchObject({ decision: "typed", name: "Beloc" });
  });

  it("a condition asks without the box hint", () => {
    chips([entry({ said: "şeker hastalığı gibi bir şey", heard: "" })], { kind: "conditions" as never });
    expect(screen.getByText(tr.meds.typeCondition)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: tr.meds.conditionName })).toBeInTheDocument();
  });

  it("in voice mode the first unsure name opens for typing at once", () => {
    chips([metformin, lantis], { voice: true });
    const field = screen.getByRole("textbox", { name: tr.meds.medicineName });
    expect(field).toHaveValue("lantis");
    expect(field).toHaveFocus();
  });

  it("Arabic: the group runs right to left, names isolated, catalogue copy in Arabic", () => {
    chips([metformin, lantis], { lang: "ar" });
    const group = screen.getByRole("group", { name: ar.meds.list });
    expect(group).toHaveAttribute("dir", "rtl");
    expect(within(group).getByText(ar.meds.heard)).toBeInTheDocument();
    expect(within(group).getAllByRole("button", { name: ar.meds.fix })).toHaveLength(2);
    const label = within(group).getByText(/Metformin/);
    expect(label.tagName).toBe("BDI");
    expect(label).toHaveAttribute("dir", "auto");
  });

  it("every language has the meds copy", () => {
    for (const d of [tr, en, ar, ru]) {
      for (const k of ["checkIntro", "voicePrompt", "heard", "yes", "fix", "typeName", "typeCondition", "dontKnow", "save", "done"] as const) {
        expect(d.meds[k].trim().length).toBeGreaterThan(0);
      }
    }
  });
});

describe("chat reducer (lists and unsure numbers)", () => {
  const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
  const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
  const shown = (st: ChatState) => {
    let s = st;
    while (s.queue.length) s = chatReducer(s, { type: "reveal" });
    return s;
  };
  const q = { item_id: "medicine_list", kind: "free_text", text_tr: "Hangi ilaçları kullanıyorsunuz?", options: [] } as unknown as Question;

  it("spoken entries: the fixed prompt asks for typing", () => {
    const st = shown(run([{ type: "entries", q, said: "lantis", display: "lantis", entries: [lantis], mode: "voice", copy }]));
    expect(st.msgs.at(-1)!.text).toBe(tr.meds.voicePrompt);
    expect(st.ask).toMatchObject({ kind: "entries", voice: true, entries: [lantis] });
  });

  it("spoken entries all matched: a plain 'please look', no 'could not hear'", () => {
    const st = shown(run([{ type: "entries", q, said: "metformin", display: "metformin", entries: [metformin], mode: "voice", copy }]));
    expect(st.msgs.at(-1)!.text).toBe(tr.meds.checkIntro);
    expect(st.ask).toMatchObject({ kind: "entries", voice: true, entries: [metformin] });
  });

  it("typed entries: a plain 'please look'", () => {
    const st = shown(run([{ type: "entries", q, said: "lantis", display: "lantis", entries: [lantis], mode: "typed", copy }]));
    expect(st.msgs.at(-1)!.text).toBe(tr.meds.checkIntro);
    expect(st.ask).toMatchObject({ kind: "entries", voice: false });
  });

  it("an unsure number is read back, and 'Düzelt' asks for it typed", () => {
    const age = { item_id: "age", kind: "number", text_tr: "Kaç yaşındasınız?", options: [] } as unknown as Question;
    const st = shown(run([{ type: "heardCheck", q: age, candidate: { code: null, value: 47, label: "47" } as never, copy }]));
    expect(st.msgs.at(-1)!.text).toBe(tr.meds.numberCheck("47"));
    expect(st.ask).toMatchObject({ kind: "choose", check: true, heard: true });
    const typed = shown(run([{ type: "typeAnswer", q: age, copy }], st));
    expect(typed.msgs.at(-1)!.text).toBe(tr.meds.numberType);
    expect(typed.ask).toMatchObject({ kind: "question", q: { item_id: "age" } });
  });
});

// --- the conversation page --------------------------------------------------------------------

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function mockApi(state: Record<string, unknown>, routes: Record<string, (body: unknown) => Response> = {}) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    const key = Object.keys(routes).find((k) => method !== "PUT" && url.includes(k));
    if (key) return routes[key]!(body);
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

describe("conversation page (medicine list)", () => {
  it("an unsure medicine is checked before the answer is posted; the correction goes into the text and the entries", async () => {
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    q1.question = { ...(q1.question as object), item_id: "medicine_list", kind: "free_text", text_tr: "Hangi ilaçları kullanıyorsunuz?", options: [] };
    SessionState.parse(q1);
    const said = "metformin 1000 mg günde iki kere, lantis 20 ünite akşam";
    const calls = mockApi(q1, {
      "/interpret": () =>
        json({ candidates: [], display: said, yes_no: null, needs_confirmation: false, entries: [metformin, lantis], lexicon_version: "medicines_tr@0.1.0-draft+conditions_tr@0.1.0-draft", stt_unsure: false }),
      "/answers": () => json(q2),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/Hangi ilaçları/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), `${said}{Enter}`);
    await screen.findByText(tr.meds.heard);
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.click(screen.getAllByRole("button", { name: tr.meds.yes })[0]!); // the matched metformin, tapped
    await userEvent.click(screen.getByRole("button", { name: tr.meds.fix }));
    await userEvent.click(within(screen.getByRole("group", { name: tr.meds.suggestions })).getByRole("button", { name: "lantus" }));
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    const body = posts(calls, "/answers")[0] as { value: string; entries: { name: string; decision: string }[] };
    expect(body).toMatchObject({ item_id: "medicine_list", value: "metformin 1000 mg günde iki kere, lantus 20 ünite akşam" });
    expect(body.entries.map((e) => [e.name, e.decision])).toEqual([
      ["metformin", "confirmed"],
      ["lantus", "corrected"],
    ]);
  });

  it("entries all matched: shown to the patient, posted only after their Evet (sim r5 R5-C2)", async () => {
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    q1.question = { ...(q1.question as object), item_id: "medicine_list", kind: "free_text", text_tr: "Hangi ilaçları kullanıyorsunuz?", options: [] };
    const calls = mockApi(q1, {
      "/interpret": () => json({ candidates: [], display: metformin.said, yes_no: null, needs_confirmation: false, entries: [metformin], lexicon_version: "x", stt_unsure: false }),
      "/answers": () => json(q2),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/Hangi ilaçları/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), `${metformin.said}{Enter}`);
    await screen.findByText("Metformin 1000 mg · günde 2");
    expect(screen.getAllByText(tr.meds.checkIntro).length).toBeGreaterThan(0);
    expect(screen.queryByText(tr.meds.heard)).toBeNull();
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: tr.meds.yes }));
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ entries: [{ name: "metformin", decision: "confirmed" }] });
  });
});

describe("collected panel: confirmed medicine entries", () => {
  const glifor = {
    name: "glifor",
    dose: 1000,
    unit: "mg",
    frequency: { times: 2, per: "day", when: ["morning", "evening"], food: null, as_needed: false, every_other_day: false },
    status: "confirmed",
  };

  it("the api's structured entry parses and is worded in the session language", () => {
    const e = CollectedEntry.parse(glifor);
    expect(entryText(e, tr, "tr")).toBe("Glifor 1000 mg · günde 2 · sabah, akşam");
    expect(entryText(e, en, "en")).toBe(`Glifor 1000 mg · ${en.meds.perDay("2")} · ${en.meds.when.morning}, ${en.meds.when.evening}`);
    expect(entryText(e, ar, "ar")).toContain(ar.meds.when.morning);
    expect(entryText(CollectedEntry.parse({ name: "Beloc", status: "typed" }), tr, "tr")).toBe("Beloc");
    // the older string form still reads
    expect(entryText(CollectedEntry.parse({ name: "Aspirin", dose: "100 mg", frequency: "günde 1" }), tr, "tr")).toBe("Aspirin 100 mg · günde 1");
    // an unknown unit or status is dropped, never the entry
    expect(CollectedEntry.parse({ name: "x", unit: "kg", status: "maybe" })).toMatchObject({ name: "x", unit: null, status: undefined });
  });
});
