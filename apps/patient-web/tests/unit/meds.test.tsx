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

  it("a matched entry is shown with Evet (not drawn as chosen) and Düzelt, and is kept only on the patient's tap", async () => {
    const onDone = chips([metformin]);
    expect(screen.getByText("Metformin 1000 mg · günde 2")).toBeInTheDocument();
    const yes = screen.getByRole("button", { name: tr.meds.yes });
    // Kit 3f.2 (tester A, F10): «Evet» must not look already chosen while «Tamam, devam» waits for it.
    expect(yes).not.toHaveClass("pw-chip--primary");
    expect(yes).toHaveAttribute("aria-pressed", "false");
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

// --- a medicine named as the yes/no answer ("metoklioprit") ------------------------------------

const metoklopramid = entry({
  said: "metoklioprit",
  heard: "metoklioprit",
  name: "metoklopramid",
  ingredient: "metoklopramid",
  match: "fuzzy",
  score: 0.75,
  status: "check",
  reason: "fuzzy",
  suggestions: ["metoklopramid"],
});
const reply = (entries: ListEntry[], list_item_id: string | null = "medicine_list") => ({ list_item_id, kind: "medicines", entries, lexicon_version: "x", source: "rules" });

describe("reply card (a name as the yes/no answer)", () => {
  const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
  const shown = (st: ChatState) => {
    let s = st;
    while (s.queue.length) s = chatReducer(s, { type: "reveal" });
    return s;
  };
  const yn = { item_id: "current_medicines", kind: "yes_no", text_tr: "Her gün ya da düzenli kullandığınız bir ilaç var mı?", options: [] } as unknown as Question;

  it("asks with the lexicon name and the right Turkish particle", () => {
    expect(tr.listReply.one("Metoklopramid")).toBe("Metoklopramid mi?");
    expect(tr.listReply.one("Parol")).toBe("Parol mu?");
    expect(tr.listReply.one("Astım")).toBe("Astım mı?");
    expect(tr.listReply.one("KOAH")).toBe("KOAH mı?");
    expect(tr.listReply.one("Lantus")).toBe("Lantus mu?");
    expect(tr.listReply.one("Glifor")).toBe("Glifor mu?");
    expect(tr.listReply.one("Ötiroks")).toBe("Ötiroks mu?");
    expect(tr.listReply.one("Gölge")).toBe("Gölge mi?");
    const st = shown(chatReducer(initialChat, { type: "listReply", q: yn, said: "metoklioprit", reply: reply([metoklopramid]) as never, mode: "typed", copy }));
    expect(st.msgs.at(-1)!.text).toBe("Metoklopramid mi?");
    expect(st.ask).toMatchObject({ kind: "listReply", fixing: false });
    const many = shown(chatReducer(initialChat, { type: "listReply", q: yn, said: "parol, metformin", reply: reply([metformin, metoklopramid]) as never, mode: "typed", copy }));
    expect(many.msgs.at(-1)!.text).toBe(tr.listReply.many);
  });

  it("the list step shows the carried entry instead of asking again, and spends it once answered", () => {
    const drafts: EntryDraft[] = [{ entry: metoklopramid, decision: "confirmed", name: "metoklopramid" }];
    const carried = chatReducer(initialChat, { type: "carry", itemId: "medicine_list", said: "metoklioprit", drafts });
    const list = { item_id: "medicine_list", kind: "free_text", text_tr: "Hangi ilaçları kullanıyorsunuz?", options: [] } as unknown as Question;
    const fake = { screen: "question", question: list, pending_confirmations: [], progress: { answered: 4, estimated_total: 12, fraction: 0.3 }, deferred: [] } as unknown as SessionState;
    const st = shown(chatReducer({ ...carried, key: "x", screen: "question", asked: yn }, { type: "server", state: fake, copy }));
    expect(st.msgs.at(-1)!.text).toBe(tr.listReply.carried(tr.meds.done));
    expect(st.msgs.some((m) => m.text === list.text_tr)).toBe(false);
    expect(st.ask).toMatchObject({ kind: "entries", entries: [], settled: drafts });
    const after = chatReducer(st, { type: "noted", label: "metoklioprit", q: list });
    expect(after.carry?.medicine_list).toBeUndefined();
  });

  it("every language has the reply copy", () => {
    for (const d of [tr, en, ar, ru]) {
      for (const k of ["many", "yes", "yesMany", "fix", "ownWords"] as const) expect(d.listReply[k].trim().length).toBeGreaterThan(0);
      expect(d.listReply.one("X")).toContain("X");
      expect(d.listReply.carried(d.meds.done)).toContain(d.meds.done);
    }
  });

  it("an ICD-10 code goes with the condition on its chip", () => {
    const [d] = initialDrafts([entry({ said: "E11", heard: "E11", name: "Diyabet", code: "diabetes", icd: "E11", status: "check", reason: "icd", match: "exact", score: 1 })]);
    expect(entryLabel(d!, tr, "tr")).toBe("Diyabet · E11");
    const [u] = initialDrafts([entry({ said: "K58", heard: "K58", icd: "K58", status: "check", reason: "icd_unmapped" })]);
    expect(entryLabel(u!, tr, "tr")).toBe("K58");
  });
});

describe("conversation page (a medicine named as the yes/no answer)", () => {
  async function atMedicineQuestion() {
    const q1 = await stateFixture("question_1");
    q1.question = { ...(q1.question as object), item_id: "current_medicines", kind: "yes_no", text_tr: "Her gün ya da düzenli kullandığınız bir ilaç var mı?", options: [] };
    const q2 = await stateFixture("question_1");
    q2.question = { ...(q2.question as object), item_id: "medicine_list", kind: "free_text", text_tr: "Hangi ilaçları kullanıyorsunuz?", options: [], allow_skip: true };
    q2.progress = { answered: 4, estimated_total: 12, fraction: 0.33 };
    const q3 = await stateFixture("question_2");
    return { q1, q2, q3 };
  }
  const interpretBody = (extra: Record<string, unknown>) => ({ candidates: [], display: "metoklioprit", yes_no: null, needs_confirmation: true, entries: null, stt_unsure: false, ...extra });

  it("'metoklioprit': the card asks 'Metoklopramid mi?'; Evet, bu posts yes, then the list step shows it and posts it confirmed", async () => {
    const { q1, q2, q3 } = await atMedicineQuestion();
    let answered = 0;
    const calls = mockApi(q1, {
      "/interpret": () => json(interpretBody({ list_reply: reply([metoklopramid]) })),
      "/answers": () => json(++answered === 1 ? q2 : q3),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/düzenli kullandığınız/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "metoklioprit{Enter}");
    await screen.findByText("Metoklopramid mi?", { selector: ".pw-bubble__text" });
    expect(screen.getByText(tr.meds.heard)).toBeInTheDocument();
    expect(screen.queryByText(/anlayamadım/)).toBeNull();
    expect(posts(calls, "/answers")).toHaveLength(0); // never confirmed unseen
    await userEvent.click(screen.getByRole("button", { name: tr.listReply.yes }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "current_medicines", value: "yes", text: "metoklioprit" });
    // the list step: the entry is shown, settled; "Tamam, devam" sends it as the list answer
    await screen.findByText(tr.listReply.carried(tr.meds.done), { selector: ".pw-bubble__text" });
    expect(screen.queryByText("Hangi ilaçları kullanıyorsunuz?", { selector: ".pw-bubble__text" })).toBeNull();
    const done = await screen.findByRole("button", { name: tr.meds.done });
    expect(done).toBeEnabled();
    await userEvent.click(done);
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(2));
    const body = posts(calls, "/answers")[1] as { item_id: string; value: string; entries: { name: string; ingredient: string; decision: string }[] };
    expect(body.item_id).toBe("medicine_list");
    expect(body.value).toBe("metoklioprit");
    expect(body.entries).toEqual([expect.objectContaining({ name: "metoklopramid", ingredient: "metoklopramid", decision: "confirmed" })]);
  });

  it("'Hayır, düzelteyim' opens the chips for correcting; nothing is posted before", async () => {
    const { q1, q2 } = await atMedicineQuestion();
    const calls = mockApi(q1, {
      "/interpret": () => json(interpretBody({ list_reply: reply([metoklopramid]) })),
      "/answers": () => json(q2),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/düzenli kullandığınız/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "metoklioprit{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: tr.listReply.fix }));
    await userEvent.click(await screen.findByRole("button", { name: tr.meds.fix }));
    const field = screen.getByRole("textbox", { name: tr.meds.medicineName });
    await userEvent.clear(field);
    await userEvent.type(field, "Metpamid");
    await userEvent.click(screen.getByRole("button", { name: tr.meds.save }));
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "current_medicines", value: "yes" });
  });

  it("a denial keeps its reading: no card, the no is taken", async () => {
    const { q1, q3 } = await atMedicineQuestion();
    const calls = mockApi(q1, {
      "/interpret": () => json(interpretBody({ candidates: [{ code: "no", label: "Hayır", quote: "yok", confirm_explicitly: false, confidence: "needs_check" }], list_reply: null })),
      "/answers": () => json(q3),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/düzenli kullandığınız/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "parol yok{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "current_medicines", value: "no" });
    expect(screen.queryByRole("button", { name: tr.listReply.yes })).toBeNull();
  });

  it("a card is never shown against a 'no' reading, even if the server sent entries", async () => {
    const { q1, q3 } = await atMedicineQuestion();
    const calls = mockApi(q1, {
      "/interpret": () => json(interpretBody({ candidates: [{ code: "no", label: "Hayır", quote: "x", confirm_explicitly: false, confidence: "needs_check" }], list_reply: reply([metoklopramid]) })),
      "/answers": () => json(q3),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/düzenli kullandığınız/, { selector: ".pw-bubble__text" });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "metoklioprit yok{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ value: "no" });
  });
});

describe("allergen lexicon (live bug: \"pamador\" stored as typed)", () => {
  const pamador = entry({
    said: "pamador",
    heard: "pamador",
    name: "Domates",
    code: "tomato",
    category: "food",
    display: "Domates (pamador)",
    match: "exact",
    score: 1,
    status: "ok",
  });

  it("the chip shows the lexicon name with the patient's word", () => {
    const [d] = initialDrafts([pamador]);
    expect(entryLabel(d!, tr, "tr")).toBe("Domates (pamador)");
    // a corrected name drops the patient's word
    expect(entryLabel({ ...d!, name: "Çilek", decision: "corrected" }, tr, "tr")).toBe("Çilek");
  });

  it("a confirmed allergen is kept in the answer as the name with the patient's word; the code goes along", () => {
    const [d] = initialDrafts([pamador]);
    const done = { ...d!, decision: "confirmed" as const };
    expect(applyToText("pamador ve çilek", [done])).toBe("Domates (pamador) ve çilek");
    const domates = entry({ said: "domates", heard: "domates", name: "Domates", code: "tomato", category: "food", display: "Domates", match: "exact", score: 1, status: "ok" });
    expect(applyToText("domates", [{ entry: domates, decision: "confirmed", name: "Domates" }])).toBe("domates");
    expect(toConfirmed([done])[0]).toMatchObject({ name: "Domates", code: "tomato", said: "pamador", decision: "confirmed" });
  });

  it("recall chips add their words to the answer and never send it", async () => {
    const q1 = await stateFixture("question_1");
    q1.question = {
      ...(q1.question as object),
      item_id: "allergy_list",
      kind: "free_text",
      text_tr: "Neye alerjiniz var?",
      options: [],
      recall_tr: ["Çamaşır deterjanı", "Yumuşatıcı"],
      recall_hint_tr: "Çoğu kişinin aklına gelmeyenler. Dokunursanız cevabınıza eklenir.",
    };
    SessionState.parse(q1);
    const calls = mockApi(q1, {});
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/Neye alerjiniz/, { selector: ".pw-bubble__text" });
    expect(screen.getByText(/Çoğu kişinin aklına gelmeyenler/)).toBeTruthy();
    const box = screen.getByRole("textbox", { name: "Mesajınız" }) as HTMLTextAreaElement;
    await userEvent.type(box, "polen");
    await userEvent.click(screen.getByRole("button", { name: "Yumuşatıcı" }));
    await userEvent.click(screen.getByRole("button", { name: "Çamaşır deterjanı" }));
    expect(box.value).toBe("polen, Yumuşatıcı, Çamaşır deterjanı");
    expect(posts(calls, "/interpret")).toHaveLength(0);
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("no recall chips on other questions", async () => {
    const q1 = await stateFixture("question_1");
    q1.question = { ...(q1.question as object), item_id: "allergy_list", kind: "free_text", text_tr: "Neye alerjiniz var?", options: [] };
    mockApi(q1, {});
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(/Neye alerjiniz/, { selector: ".pw-bubble__text" });
    expect(screen.queryByRole("button", { name: "Yumuşatıcı" })).toBeNull();
  });
});
