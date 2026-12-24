import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { ar } from "@/i18n/ar";
import { en } from "@/i18n/en";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, factsToConfirm, factsWithEvidence, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import { mergeDictation, viaOf } from "@/chat/compose";
import { SpeechQueue, type SpeechItem } from "@/chat/speech";
import { mergePhrases } from "@/chat/usePhrases";
import { exampleChips, readNumber } from "@/chat/answer";
import { heightCm, readDate, readDuration, wordNumber } from "@/chat/spoken";
import ctx from "../fixtures/context_session.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
/** Everything queued, as if the typing indicator had finished. */
const shown = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s;
};
const texts = (st: ChatState) => shown(st).msgs.map((m) => m.text);

describe("chat reducer", () => {
  it("onboards warmly before the opening question, with the safety line and spoken examples", async () => {
    const st = shown(run([{ type: "server", state: SessionState.parse(await stateFixture("narrative")), copy }]));
    expect(st.msgs.map((m) => m.text)).toEqual([
      tr.chat.phrases.greeting,
      tr.chat.phrases.how_it_works,
      tr.chat.phrases.voice_or_type,
      tr.chat.notEmergency,
      tr.chat.phrases.narrative_prompt,
    ]);
    const prompt = st.msgs.at(-1)!;
    expect(prompt.from === "assistant" && prompt.sub).toBe(tr.chat.narrativeExamples);
    expect(st.ask).toEqual({ kind: "narrative" });
  });

  it("r10 M7: \"dedim ya terliyorum\" told before is put as the told-check, answered only on a tap", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const q = q1.question!;
    const text = "Anlattığınıza göre: Soğuk terleme: Evet. Doğru mu?";
    const candidate = { value: "yes", label: "Evet" };
    const st = run([{ type: "server", state: q1, copy }, { type: "toldCheck", q, candidate, text }]);
    expect(texts(st).at(-1)).toBe(text);
    expect(st.ask).toEqual({ kind: "choose", q, candidates: [candidate], check: true });
  });

  it("without voice consent the onboarding talks about typing only", async () => {
    const st = run([{ type: "server", state: SessionState.parse(await stateFixture("narrative")), copy: { ...copy, voice: false } }]);
    expect(texts(st)).toContain(tr.chat.typeOnly);
    expect(texts(st)).not.toContain(tr.chat.phrases.voice_or_type);
  });

  it("resumes mid-interview without the onboarding", async () => {
    const st = run([{ type: "server", state: SessionState.parse(await stateFixture("question_1")), copy }]);
    expect(texts(st)[0]).toBe(tr.chat.resume);
    expect(texts(st)).not.toContain(tr.chat.phrases.greeting);
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: "cp_radiation_arm" } });
  });

  it("the same state again while waiting means the answer was not taken: the guide says so and offers the choices, never the same question again", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const st = run([{ type: "server", state: q1, copy }, { type: "wait" }, { type: "server", state: q1, copy }]);
    // A choice question never gets "Biraz daha anlatır mısınız?"; that is for free-text questions only.
    expect(texts(st).at(-1)).toBe(tr.booth2.guide.unclearPlain);
    expect(texts(st).filter((x) => x === q1.question!.text_tr)).toHaveLength(1); // sim r4 R4-M1
    expect(texts(st)).not.toContain(tr.chat.phrases.clarify);
    expect(st.ask?.kind).toBe("question");
    expect(st.waiting).toBe(false);
  });

  it("a failed request gives the turn back", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const st = run([{ type: "server", state: q1, copy }, { type: "wait" }]);
    expect(st.ask).toBeNull();
    expect(run([{ type: "settled" }], st).ask?.kind).toBe("question");
  });

  it("a taken answer gets its fact card on the answer, never on a later yes/no reply", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    let st = shown(
      run([
        { type: "server", state: q1, copy },
        { type: "patient", text: "yok", via: "voice" },
        { type: "patient", text: "Evet, doğru", via: "chip", reply: true },
        { type: "noted", label: "Hayır", q: q1.question! },
      ]),
    );
    const answer = st.msgs.find((m) => m.from === "patient" && m.text === "yok")!;
    expect(answer.from === "patient" && answer.card).toEqual({ label: q1.question!.text_tr, value: "Hayır", q: q1.question });
    const reply = st.msgs.find((m) => m.from === "patient" && m.text === "Evet, doğru")!;
    expect(reply.from === "patient" && reply.card).toBeFalsy();
    st = shown(chatReducer(st, { type: "fixLater", id: answer.id, copy }));
    const fixed = st.msgs.find((m) => m.id === answer.id)!;
    expect(fixed.from === "patient" && fixed.card?.fix).toBe(true);
    expect(st.msgs.at(-1)!.text).toBe(tr.chat.fixLater);
  });

  it("“Düzelt” reopens the card's question; the server's answer updates the card and resumes the turn", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const q2 = SessionState.parse(await stateFixture("question_2"));
    let st = shown(
      run([
        { type: "server", state: q1, copy },
        { type: "patient", text: "yok", via: "voice" },
        { type: "wait" },
        { type: "noted", label: "Hayır", q: q1.question! },
        { type: "server", state: q2, copy },
      ]),
    );
    const card = st.msgs.find((m) => m.from === "patient" && m.card)!;
    st = shown(chatReducer(st, { type: "reopen", id: card.id, copy }));
    expect(texts(st).slice(-2)).toEqual([tr.chat.fixReopen, q1.question!.text_tr]);
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: "cp_radiation_arm" } });
    expect(st.fixing).toMatchObject({ id: card.id, resume: { kind: "question", q: { item_id: q2.question!.item_id } } });
    // A second "Düzelt" while one is open does nothing.
    expect(chatReducer(st, { type: "reopen", id: card.id, copy })).toBe(st);
    st = run([{ type: "patient", text: "evet var", via: "typed" }, { type: "fixSent", label: "Evet", said: "evet var" }], st);
    expect(st.waiting).toBe(true);
    // The PUT answered with the same turn: card corrected, back to the question that was waiting.
    st = shown(chatReducer(st, { type: "server", state: structuredClone(q2), copy }));
    const fixed = st.msgs.find((m) => m.id === card.id)!;
    expect(fixed.from === "patient" && fixed.card).toMatchObject({ value: "Evet", corrected: true, said: "evet var" });
    expect(texts(st).slice(-3)).toEqual([tr.chat.fixDone, tr.chat.fixBack, q2.question!.text_tr]);
    expect(texts(st)).not.toContain(tr.chat.phrases.clarify);
    expect(st.fixing).toBeNull();
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: q2.question!.item_id } });
  });

  it("a correction can be cancelled, and an api without corrections leaves it for the summary", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const q2 = SessionState.parse(await stateFixture("question_2"));
    const base = shown(
      run([
        { type: "server", state: q1, copy },
        { type: "patient", text: "yok", via: "voice" },
        { type: "noted", label: "Hayır", q: q1.question! },
        { type: "server", state: q2, copy },
      ]),
    );
    const id = base.msgs.find((m) => m.from === "patient" && m.card)!.id;
    const open = chatReducer(base, { type: "reopen", id, copy });
    const back = shown(chatReducer(open, { type: "fixCancel", copy }));
    expect(back.fixing).toBeNull();
    expect(back.ask).toMatchObject({ kind: "question", q: { item_id: q2.question!.item_id } });
    const old = shown(run([{ type: "fixSent", label: "Evet" }, { type: "fixUnavailable", copy }], open));
    const card = old.msgs.find((m) => m.id === id)!;
    expect(card.from === "patient" && card.card?.fix).toBe(true);
    expect(texts(old)).toContain(tr.chat.fixLater);
    expect(old.ask).toMatchObject({ kind: "question", q: { item_id: q2.question!.item_id } });
  });

  it("checks narrative facts together in one card (one fixed intro), only those with evidence", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    const noSpan = { ...c.pending_confirmations[0]!, fact_id: "x", spans: [] };
    // Kit 3f.2 (C-SIM finding 3): the end check shows every fact the server waits on, evidence or not.
    expect(factsToConfirm([...c.pending_confirmations, noSpan]).map((f) => f.fact_id)).toContain("x");
    expect(factsWithEvidence([...c.pending_confirmations, noSpan]).map((f) => f.fact_id)).not.toContain("x");
    let st = shown(run([{ type: "server", state: c, copy }]));
    // One fixed sentence, no per-fact "…: … Doğru anlamış mıyım?" bubbles, nothing decided yet.
    expect(texts(st).at(-1)).toBe(tr.booth2.factsIntro);
    expect(texts(st).some((x) => /Doğru anlamış mıyım/.test(x))).toBe(false);
    expect(st.ask).toEqual({ kind: "facts" });
    expect(st.facts?.decisions).toBeNull();
    const [a, b, d] = st.facts!.list.map((f) => f.fact_id);
    st = run([{ type: "factsToggle", id: b! }, { type: "factsEdit", id: d!, copy }], st);
    expect(st.ask).toMatchObject({ kind: "factEdit", fact: { fact_id: d } });
    st = run([{ type: "factsEditText", text: "Geçmiyor", copy }], st);
    expect(st.ask).toEqual({ kind: "facts" });
    expect(st.facts?.decisions).toBeNull();
    st = run([{ type: "factsConfirm" }], st);
    expect(st.facts?.decisions).toEqual([
      { fact_id: a, decision: "confirm" },
      { fact_id: b, decision: "reject" },
      { fact_id: d, decision: "edit", value: { text: "Geçmiyor" } },
    ]);
    expect(st.ask).toBeNull();
    // A failed post opens the card again.
    const back = chatReducer(st, { type: "settled" });
    expect(back.ask).toEqual({ kind: "facts" });
    expect(back.facts?.decisions).toBeNull();
  });

  it("reads each edit back and reopens the check for a fact it could not read (sim round 2, R2-M1)", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    let st = shown(run([{ type: "server", state: c, copy }]));
    const [a, b, d] = st.facts!.list;
    st = run([{ type: "factsEdit", id: b!.fact_id, copy }, { type: "factsEditText", text: "bel, sag bacak, sag ayak", copy }], st);
    st = run([{ type: "factsEdit", id: d!.fact_id, copy }, { type: "factsEditText", text: "su an yok, merdiven cikinca oluyi", copy }], st);
    st = run([{ type: "factsConfirm" }], st);
    // The server recorded a and b; d stays pending (same screen), with per-fact results.
    const after = SessionState.parse({
      ...c,
      pending_confirmations: [c.pending_confirmations.find((f) => f.fact_id === d!.fact_id)],
      edit_results: [
        { fact_id: b!.fact_id, item_id: b!.item_id, status: "applied", value: ["gogus", "bel"], value_tr: "Göğüs, Bel", unmatched: ["sag ayak"], noted: true },
        { fact_id: d!.fact_id, item_id: d!.item_id, status: "needs_clarification", value: null, value_tr: null, unmatched: [], noted: false },
      ],
    });
    st = shown(chatReducer(st, { type: "server", state: after, copy }));
    const said = texts(st);
    expect(said).toContain(tr.booth2.editRead(b!.label_tr, "Göğüs, Bel", ["sag ayak"], true));
    expect(said).toContain(tr.booth2.editUnclear(d!.label_tr));
    expect(said.some((x) => x.includes("sag ayak"))).toBe(true);
    expect(st.ask).toEqual({ kind: "facts" });
    expect(st.facts?.decisions).toBeNull();
    expect(st.facts?.list.map((f) => f.fact_id)).toEqual([d!.fact_id]);
    expect(a).toBeDefined();
    // Nothing recorded at all (every edit unclear): the same turn, the card open again.
    const same = SessionState.parse({
      ...c,
      edit_results: [{ fact_id: d!.fact_id, item_id: d!.item_id, status: "needs_clarification", value: null, value_tr: null, unmatched: [], noted: false }],
    });
    let st2 = shown(run([{ type: "server", state: c, copy }]));
    st2 = run([{ type: "factsEdit", id: d!.fact_id, copy }, { type: "factsEditText", text: "mavi bulut", copy }, { type: "factsConfirm" }], st2);
    st2 = shown(chatReducer(st2, { type: "server", state: same, copy }));
    expect(texts(st2).at(-1)).toBe(tr.booth2.editUnclear(d!.label_tr));
    expect(st2.ask).toEqual({ kind: "facts" });
    expect(st2.facts?.decisions).toBeNull();
  });

  it("sim review r7 (R7-M6): an edit `noted` (value unchanged, words kept) is read back like an applied one", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    let st = shown(run([{ type: "server", state: c, copy }]));
    const [, b] = st.facts!.list;
    st = run([{ type: "factsEdit", id: b!.fact_id, copy }, { type: "factsEditText", text: "gogus, zaten dedim", copy }, { type: "factsConfirm" }], st);
    const after = SessionState.parse({
      ...c,
      pending_confirmations: [],
      edit_results: [{ fact_id: b!.fact_id, item_id: b!.item_id, status: "noted", value: ["gogus"], value_tr: "Göğüs", unmatched: [], noted: true }],
    });
    expect(after.edit_results).toHaveLength(1);
    st = shown(chatReducer(st, { type: "server", state: after, copy }));
    expect(texts(st)).toContain(tr.booth2.editRead(b!.label_tr, "Göğüs", [], true));
  });

  it("checks facts an answer implied (no story span) at the end too", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    const implied = { ...c.pending_confirmations[0]!, fact_id: "imp", spans: [], origin: "implied" };
    expect(factsToConfirm([implied]).map((f) => f.fact_id)).toEqual(["imp"]);
  });

  it("C-SIM finding 3 (kit 3f.2): an answer read with a check (origin answer_check) is on the end-check card", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    const check = { ...c.pending_confirmations[0]!, fact_id: "check:event:41", spans: [], source_text_ref: "event:41", origin: "answer_check" };
    expect(factsToConfirm([check]).map((f) => f.fact_id)).toEqual(["check:event:41"]);
    const st = shown(run([{ type: "server", state: { ...c, pending_confirmations: [check] }, copy }]));
    expect(st.ask).toMatchObject({ kind: "facts" });
  });

  it("C-SIM finding 3, second trigger: a fact read from a free-text answer (no spans) beside a story fact is on the card", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    const story = c.pending_confirmations[0]!;
    const typed = { ...story, fact_id: "f-weight", item_id: "weight_gain_kg", label_tr: "Kilo artışı", value_tr: "3 kilo", spans: [], origin: "narrative" };
    expect(factsToConfirm([story, typed]).map((f) => f.fact_id)).toEqual([story.fact_id, "f-weight"]);
  });

  it("never an empty end check while the server waits on facts: unknown kinds are shown rather than dropped", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    const odd = { ...c.pending_confirmations[0]!, fact_id: "odd", spans: [], origin: "something_new" };
    expect(factsToConfirm([odd]).map((f) => f.fact_id)).toEqual(["odd"]);
  });
});

describe("composer merge", () => {
  it("appends dictation to what was typed", () => {
    expect(mergeDictation("Başım ", " ağrıyor ")).toBe("Başım ağrıyor");
    expect(mergeDictation("", "ağrıyor")).toBe("ağrıyor");
    expect(mergeDictation("Başım", "")).toBe("Başım");
    expect(viaOf(true, true)).toBe("mixed");
    expect(viaOf(false, true)).toBe("voice");
    expect(viaOf(true, false)).toBe("typed");
  });
});

describe("SpeechQueue", () => {
  function setup() {
    const played: string[] = [];
    const ends: (() => void)[] = [];
    const stop = vi.fn(() => ends.splice(0).forEach((f) => f()));
    const q = new SpeechQueue({
      resolve: async (i) => `tts:${i.text}`,
      play: (url) =>
        new Promise<void>((r) => {
          played.push(url);
          ends.push(r);
        }),
      stop,
    });
    const end = async () => {
      ends.shift()?.();
      await new Promise((r) => setTimeout(r, 0));
    };
    const item = (id: number, text: string): SpeechItem => ({ id, text, clip: null });
    return { q, played, end, stop, item };
  }

  it("speaks bubbles in order, one at a time", async () => {
    const { q, played, end, item } = setup();
    q.enqueue(item(1, "a"));
    q.enqueue(item(2, "b"));
    await new Promise((r) => setTimeout(r, 0));
    expect(played).toEqual(["tts:a"]);
    await end();
    expect(played).toEqual(["tts:a", "tts:b"]);
  });

  it("goes quiet while the patient records, drops the backlog, and speaks what comes after", async () => {
    const { q, played, stop, item } = setup();
    q.enqueue(item(1, "a"));
    q.enqueue(item(2, "b"));
    await new Promise((r) => setTimeout(r, 0));
    q.hold(true);
    expect(stop).toHaveBeenCalled();
    expect(q.speaking).toBeNull();
    q.enqueue(item(3, "c"));
    await new Promise((r) => setTimeout(r, 0));
    expect(played).toEqual(["tts:a"]);
    q.hold(false);
    await new Promise((r) => setTimeout(r, 0));
    expect(played).toEqual(["tts:a", "tts:c"]);
  });
});

describe("spoken answers", () => {
  it("reads Turkish number words, heights and onsets", () => {
    expect(wordNumber("yedi", "tr")?.value).toBe(7);
    expect(heightCm(null, wordNumber("bir yetmiş beş", "tr"))).toBe(175);
    expect(readDuration("üç gündür", "tr")).toEqual({ amount: 3, unit: "day" });
    expect(readDate("2 hafta önce", "tr", new Date("2026-12-10T12:00:00"))).toBe("2026-11-26");
    expect(readDate("yarın", "tr", new Date("2026-12-10T12:00:00"))).toBeNull();
  });

  it("“Bilmiyorum” is always offered when the item allows it", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1")).question!;
    expect(exampleChips(q1, tr, "tr").chips.map((c) => c.label)).toEqual(["Evet", "Hayır", "Bilmiyorum"]);
    const q2 = SessionState.parse(await stateFixture("question_2")).question!;
    expect(exampleChips(q2, tr, "tr").chips.map((c) => c.value)).toContain("unknown");
    expect(readNumber(q2, "yüz", "tr")).toMatchObject({ value: 100 });
  });

  it("an item whose own options already say “Bilmiyorum” gets no second one (kit 3f.2, tester A F2)", async () => {
    const base = SessionState.parse(await stateFixture("question_2")).question!;
    const vaccine = {
      ...base,
      kind: "single_choice" as const,
      allow_unknown: true,
      examples: undefined,
      options: [
        { code: "tam", text_tr: "Evet, tam" },
        { code: "eksik", text_tr: "Eksik aşısı var" },
        { code: "bilmiyorum", text_tr: "Bilmiyorum" },
      ],
    };
    const labels = exampleChips(vaccine, tr, "tr").chips.map((c) => c.label);
    expect(labels.filter((l) => l === "Bilmiyorum")).toHaveLength(1);
    expect(exampleChips(vaccine, tr, "tr").chips.some((c) => c.quiet)).toBe(false);
    // An English session reads the same option by its code.
    expect(exampleChips(vaccine, en, "en").chips.some((c) => c.quiet)).toBe(false);
    // Without such an option the quiet one is still there.
    const plain = { ...vaccine, options: vaccine.options.slice(0, 2) };
    expect(exampleChips(plain, tr, "tr").chips.filter((c) => c.quiet).map((c) => c.label)).toEqual(["Bilmiyorum"]);
  });

  it("api phrases override the dictionary only for known, non-empty keys", () => {
    const p = mergePhrases(tr.chat.phrases, { greeting: " Merhaba! ", unknown_key: "x", clarify: "" });
    expect(p.greeting).toBe("Merhaba!");
    expect(p.clarify).toBe(tr.chat.phrases.clarify);
    expect(p).not.toHaveProperty("unknown_key");
  });
});

// --- the conversation page, end to end in jsdom -------------------------------------------------

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function mockApi(state: Record<string, unknown>, routes: Record<string, (body: unknown) => Response> = {}) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    // "PUT /answers/x" keys match PUT only; plain keys match any other method.
    const key = Object.keys(routes).find((k) => (k.startsWith("PUT ") ? method === "PUT" && url.includes(k.slice(4)) : method !== "PUT" && url.includes(k)));
    if (key) return routes[key]!(body);
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);
const puts = (calls: Call[], path: string) => calls.filter((c) => c.method === "PUT" && c.url.endsWith(path)).map((c) => c.body);
const bubble = (re: RegExp) => screen.findByText(re, { selector: ".pw-bubble__text" });

describe("conversation page", () => {
  it("a tapped chip is the patient's own answer: posted at once, a receipt with 'Düzelt', no read-back", async () => {
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", skipped: false });
    expect(screen.queryByText(/doğru mu\?/)).toBeNull();
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
  });

  it("an exact word ('yok') is a direct answer: no interpret call, no check card, a receipt", async () => {
    const q2 = await stateFixture("question_2");
    const calls = mockApi(await stateFixture("question_1"), { "/answers": () => json(q2) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yok{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "cp_radiation_arm", value: "no" })]));
    expect(posts(calls, "/interpret")).toHaveLength(0);
    const receipt = await screen.findByText(tr.chat.noted("Hayır"), { selector: ".pw-factcard__value .pw-sr-only" });
    expect(receipt.closest(".pw-receipt")!.querySelector(".pw-factcard__fix")).toHaveTextContent("Düzelt");
    expect(screen.queryByText(/Yani hayır/)).toBeNull();
  });

  it("needs_check words: taken at once with a receipt (no 'Yani …' bubble, no card); checked on the summary at the end", async () => {
    const q2 = await stateFixture("question_2");
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "yok öyle bir şey" }], needs_confirmation: true }),
      "/answers": () => json(q2),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yok öyle bir şey{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "cp_radiation_arm", value: "no", text: "yok öyle bir şey" })]));
    expect(posts(calls, "/cp_radiation_arm/interpret")).toEqual([{ text: "yok öyle bir şey" }]);
    expect(screen.queryByText(/doğru mu\?/)).toBeNull();
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
    expect(await screen.findByText("Not aldım: Hayır")).toBeInTheDocument();
  });

  it("staging repro: 'basim catliyo' then 'he' — free text taken at once, 'he' never becomes the answer, never 'Yani …, doğru mu?'", async () => {
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    q1.question = { ...(q1.question as object), item_id: "main_complaint", kind: "free_text", text_tr: "Sizi bugün buraya ne getirdi?", options: [] };
    const calls = mockApi(q1, { "/answers": () => json(q2) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/buraya ne getirdi/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "basim catliyo{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "main_complaint", value: "basim catliyo" });
    expect(screen.queryByText(/Yani .*doğru mu\?/)).toBeNull();
    // The receipt never echoes the raw words back: just "Not aldım" (plus "Düzelt").
    const receipt = await screen.findByText(tr.chat.notedPlain);
    expect(receipt.closest(".pw-receipt")).not.toHaveTextContent("basim catliyo");
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "he{Enter}");
    // "he" is read against the current question only, never recorded as main_complaint.
    expect(posts(calls, "/answers").filter((b) => (b as { item_id: string }).item_id === "main_complaint")).toHaveLength(1);
    expect(screen.queryByText(/Yani he, doğru mu\?/)).toBeNull();
    expect(screen.queryByText(/doğru mu\?/)).toBeNull();
  });

  it("free text goes through interpret: the corrected text is shown and posted as value, the raw words only as text", async () => {
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    q1.question = { ...(q1.question as object), item_id: "main_complaint", kind: "free_text", text_tr: "Sizi bugün buraya ne getirdi?", options: [] };
    const calls = mockApi(q1, {
      "/interpret": () =>
        json({ candidates: [{ code: null, value: "başım çatlıyor", label: "başım çatlıyor", quote: "basim catliyo" }], display: "başım çatlıyor", yes_no: null, needs_confirmation: false }),
      "/answers": () => json(q2),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/buraya ne getirdi/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "basim catliyo{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/main_complaint/interpret")).toEqual([{ text: "basim catliyo" }]);
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "main_complaint", value: "başım çatlıyor", text: "basim catliyo" });
    const receipt = await screen.findByText(tr.chat.noted("başım çatlıyor"));
    expect(receipt.closest(".pw-receipt") ?? receipt).not.toHaveTextContent("basim catliyo");
    expect(screen.queryByText(/doğru mu\?/)).toBeNull();
  });

  it("a check pending: the api's yes_no reads 'he' as the reply, never as an answer to the current question", async () => {
    const c = await stateFixture("confirm");
    const q2 = await stateFixture("question_2");
    c.question = q2.question;
    const calls = mockApi(c, {
      "/interpret": () => json({ candidates: [{ code: "yes", label: "Evet" }], yes_no: "yes", display: "he", needs_confirmation: true }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("group", { name: tr.booth2.factsList });
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "hee{Enter}");
    await waitFor(() => expect(posts(calls, "/confirmations")).toHaveLength(1));
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("a confident interpretation is taken at once with a receipt", async () => {
    const q2 = await stateFixture("question_2");
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "kolumda ağrı olmadı" }], needs_confirmation: false, confidence: "confident" }),
      "/answers": () => json(q2),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "kolumda ağrı olmadı{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ value: "no" })]));
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
    expect(await screen.findByText(tr.chat.noted("Hayır"), { selector: ".pw-factcard__value .pw-sr-only" })).toBeInTheDocument();
  });

  it("no candidates on a choice question: the guide names it and offers the chips (never 'Biraz daha anlatır mısınız?')", async () => {
    mockApi(await stateFixture("question_1"), { "/interpret": () => json({ candidates: [], needs_confirmation: true }) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "hmm{Enter}");
    expect(await bubble(/tam anlayamadım/)).toBeInTheDocument();
    expect(screen.queryByText(/Biraz daha anlatır mısınız/)).toBeNull();
    expect(await screen.findByRole("button", { name: "Evet" })).toBeInTheDocument();
  });

  it("numbers are read locally and taken at once; the receipt shows the value", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    const calls = mockApi(q2, { "/answers": () => json(q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    expect(screen.getByRole("button", { name: "Bu ne demek?" })).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "med_aspirin_dose", value: 100 })]));
    expect(screen.queryByText(/Yani 100 miligram/)).toBeNull();
    expect(await screen.findByText(tr.chat.noted("100 miligram"), { selector: ".pw-factcard__value .pw-sr-only" })).toBeInTheDocument();
  });

  it("“Düzelt” on a receipt asks again inline, then PUTs the correction", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    const calls = mockApi(q2, { "PUT /answers/": () => json(q3), "/answers": () => json(q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    await screen.findByText(tr.chat.noted("100 miligram"), { selector: ".pw-factcard__value .pw-sr-only" });
    await userEvent.click(screen.getByRole("button", { name: /düzelt$/ }));
    expect(await bubble(/^Tabii, bu cevabı birlikte düzeltelim\.$/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Vazgeç" })).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "200{Enter}");
    await waitFor(() => expect(puts(calls, "/answers/med_aspirin_dose")).toEqual([expect.objectContaining({ value: 200, mode: "typed" })]));
    expect(posts(calls, "/answers")).toHaveLength(1);
    expect(await bubble(/^Düzelttim, teşekkür ederim\.$/)).toBeInTheDocument();
    const value = await screen.findByText(tr.chat.noted("200 miligram"), { selector: ".pw-factcard__value" });
    expect(value.closest(".pw-factcard")).toHaveTextContent("Düzeltildi");
    expect(value.closest(".pw-factcard")).toHaveTextContent("Sizin sözleriniz: “200”");
  });

  it("a correction that raises RED shows the takeover at once", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    const red = await stateFixture("red");
    mockApi(q2, { "PUT /answers/": () => json(red), "/answers": () => json(q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: /düzelt$/ }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "200{Enter}");
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Mesajınız" })).toBeNull();
  });

  it("an api without corrections (404): the receipt is marked for the summary", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    mockApi(q2, { "PUT /answers/": () => json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404), "/answers": () => json(q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: /düzelt$/ }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "200{Enter}");
    expect(await bubble(/özette bu cevabı birlikte düzelteceğiz/)).toBeInTheDocument();
    expect(screen.getByText("Özette düzelteceğiz")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("interpret unavailable (404): looser words are read locally and taken with a receipt, no card", async () => {
    const q2 = await stateFixture("question_2");
    const calls = mockApi(await stateFixture("question_1"), { "/interpret": () => json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404), "/answers": () => json(q2) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "evet var biraz{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ value: "yes" })]));
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
  });

  it("narrative facts: one card, per-row 'Bunu söylemedim' and 'Düzelt', one 'Evet' posts every decision once", async () => {
    const calls = mockApi(await stateFixture("confirm"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await bubble(new RegExp(tr.booth2.factsIntro))).toBeInTheDocument();
    const card = await screen.findByRole("group", { name: tr.booth2.factsList });
    expect(within(card).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByText(/Doğru anlamış mıyım/)).toBeNull();
    const rows = within(card).getAllByRole("listitem");
    await userEvent.click(within(rows[1]!).getByRole("button", { name: "Bunu söylemedim" }));
    expect(within(rows[1]!).getByText(tr.booth2.factsRemoved)).toBeInTheDocument();
    await userEvent.click(within(rows[2]!).getByRole("button", { name: /düzelt$/ }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "Dinlenince de geçmiyor{Enter}");
    expect(await bubble(/Bir kez daha bakar mısınız\?/)).toBeInTheDocument();
    expect(posts(calls, "/confirmations")).toHaveLength(0);
    await userEvent.click(await screen.findByRole("button", { name: tr.booth2.factsSave }));
    await waitFor(() => expect(posts(calls, "/confirmations")).toHaveLength(1));
    expect(posts(calls, "/confirmations")[0]).toEqual({
      decisions: [
        { fact_id: expect.any(String), decision: "confirm" },
        { fact_id: expect.any(String), decision: "reject" },
        { fact_id: expect.any(String), decision: "edit", value: { text: "Dinlenince de geçmiyor" } },
      ],
    });
  });

  it("narrative facts: 'Evet, hepsi doğru' confirms all; a normalised value is shown, the raw words only quietly", async () => {
    const c = await stateFixture("confirm");
    const facts = c.pending_confirmations as Record<string, unknown>[];
    facts[0] = { ...facts[0], label_tr: "Ana şikâyet", value_tr: "basim agriyo", value_normalized_tr: "başım ağrıyor" };
    const calls = mockApi(c);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const card = await screen.findByRole("group", { name: tr.booth2.factsList });
    expect(within(card).getByText("başım ağrıyor")).toBeInTheDocument();
    expect(within(card).getByText(tr.chat.yourWords("basim agriyo"))).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: tr.booth2.factsAllYes }));
    await waitFor(() => expect(posts(calls, "/confirmations")).toHaveLength(1));
    expect((posts(calls, "/confirmations")[0] as { decisions: { decision: string }[] }).decisions.map((d) => d.decision)).toEqual(["confirm", "confirm", "confirm"]);
  });

  it("end check (new flow: narrative → questions → confirm once): narrative and reply facts in one batched card", async () => {
    const q2 = await stateFixture("question_2");
    const c = await stateFixture("confirm");
    const facts = c.pending_confirmations as Record<string, unknown>[];
    facts.push({ ...facts[0], fact_id: "f-reply-1", item_id: "onset_unit", label_tr: "Ne zamandır", value_tr: "2 gündür", value_normalized_tr: null, spans: [], source_text_ref: "answer", origin: "reply" });
    const calls = mockApi(q2, { "/answers": () => json(c) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "100{Enter}");
    const card = await screen.findByRole("group", { name: tr.booth2.factsList });
    expect(screen.getAllByRole("group", { name: tr.booth2.factsList })).toHaveLength(1);
    expect(within(card).getByText("2 gündür")).toBeInTheDocument();
    const rows = within(card).getAllByRole("listitem");
    expect(rows).toHaveLength(facts.length);
    for (const row of rows) expect(within(row).getByRole("button", { name: /düzelt$/ })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: tr.booth2.factsAllYes }));
    await waitFor(() => expect(posts(calls, "/confirmations")).toHaveLength(1));
    const ids = (posts(calls, "/confirmations")[0] as { decisions: { fact_id: string; decision: string }[] }).decisions.map((d) => d.fact_id);
    expect(ids).toContain("f-reply-1");
    expect(ids).toHaveLength(facts.length);
  });

  it("department: the booked one is confirmed with a tap", async () => {
    const calls = mockApi(await stateFixture("department"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Randevunuz Kardiyoloji bölümüne görünüyor/);
    await userEvent.click(screen.getByRole("button", { name: "Evet, buraya geldim" }));
    await waitFor(() => expect(posts(calls, "/department")).toEqual([{ code: "kardiyoloji" }]));
  });

  it("“Bilmiyorum” is a tap like any other: accepted as unknown at once", async () => {
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Bilmiyorum" }));
    await waitFor(() => expect(posts(calls, "/answers")[0]).toMatchObject({ value: "unknown" }));
  });

  it("no speaker toggle and no speech without the AI / abroad consent, even with voice consent", async () => {
    const q1 = await stateFixture("question_1");
    q1.consents = ["health_data_processing", "voice_recording"];
    const calls = mockApi(q1);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(screen.getByRole("button", { name: "Diğer seçenekler" }));
    expect(screen.getByRole("button", { name: "Yazıyı büyüt" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sesli okuma" })).toBeNull();
    expect(calls.some((c) => c.url.endsWith("/tts"))).toBe(false);
  });

  it("header: progress by section, no staff-call button; text size and speaker sit in the composer's '+'", async () => {
    const q1 = await stateFixture("question_1");
    q1.consents = ["health_data_processing", "ai_processing_cross_border"];
    mockApi(q1);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    expect(screen.getByRole("list", { name: "İlerleme" })).toHaveTextContent("Sorular");
    expect(screen.getByRole("list", { name: "İlerleme" })).not.toHaveTextContent("4/12");
    expect(screen.queryByRole("button", { name: /görevli/i })).toBeNull();
    expect(screen.queryByRole("button", { name: "Yazıyı büyüt" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Diğer seçenekler" }));
    expect(screen.getByRole("button", { name: "Yazıyı büyüt" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sesli okuma" })).toHaveAttribute("aria-pressed", "false");
  });

  it("RED interrupts the chat at once with the full-screen takeover", async () => {
    const red = await stateFixture("red");
    mockApi(await stateFixture("question_1"), { "/answers": () => json(red) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Evet" }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Mesajınız" })).toBeNull();
  });

  it("an Arabic session: right-to-left, Arabic chrome, assistant on the start side", async () => {
    const q1 = await stateFixture("question_1");
    q1.language = "ar";
    mockApi(q1);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByText(ar.chat.resume, { selector: ".pw-bubble__text" });
    expect(document.documentElement).toHaveAttribute("dir", "rtl");
    expect(document.documentElement).toHaveAttribute("lang", "ar");
    expect(screen.getByRole("textbox", { name: ar.chat.composer.label })).toBeInTheDocument();
    const item = screen.getByText(ar.chat.resume, { selector: ".pw-bubble__text" }).closest(".ov-bubble");
    expect(item).toHaveClass("ov-bubble--assistant");
  });
});

describe("RTL by construction", () => {
  it("chat CSS uses logical sides only, so Arabic mirrors without overrides", () => {
    const css = readFileSync(resolve(process.cwd(), "src/app/booth.css"), "utf8");
    const chat = css.slice(css.indexOf("Conversation page"));
    expect(chat).not.toMatch(/(margin|padding|border)-(left|right)\b|\b(left|right):|text-align:\s*(left|right)/);
    const ui = readFileSync(resolve(process.cwd(), "../../packages/ui/src/components.css"), "utf8");
    expect(ui).toMatch(/\.ov-bubble--assistant \{ align-self: flex-start/);
    expect(ui).toMatch(/\.ov-bubble--patient \{ align-self: flex-end/);
  });
});
