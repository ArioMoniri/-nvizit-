import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { ar } from "@/i18n/ar";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, factsToConfirm, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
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

  it("the same state again while waiting means the answer was not taken: a kind clarify, ask again", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const st = run([{ type: "server", state: q1, copy }, { type: "wait" }, { type: "server", state: q1, copy }]);
    expect(texts(st).at(-1)).toBe(tr.chat.phrases.clarify);
    expect(st.ask?.kind).toBe("question");
    expect(st.waiting).toBe(false);
  });

  it("a failed request gives the turn back", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const st = run([{ type: "server", state: q1, copy }, { type: "wait" }]);
    expect(st.ask).toBeNull();
    expect(run([{ type: "settled" }], st).ask?.kind).toBe("question");
  });

  it("reads an answer back with the confirm prefix; nothing is submitted by the reducer", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    const st = run([
      { type: "server", state: q1, copy },
      { type: "confirm", q: q1.question!, answer: { value: "no", label: "Hayır", mode: "voice", quote: "yok" }, copy, choice: false },
    ]);
    expect(texts(st).at(-1)).toBe("Yani hayır, doğru mu?");
    expect(st.ask).toMatchObject({ kind: "confirm", answer: { value: "no", quote: "yok" } });
  });

  it("a confirmed answer collapses into a fact card on the answer, not on the 'Evet, doğru' reply", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1"));
    let st = shown(
      run([
        { type: "server", state: q1, copy },
        { type: "patient", text: "yok", via: "voice" },
        { type: "confirm", q: q1.question!, answer: { value: "no", label: "Hayır", mode: "voice" }, copy, choice: false },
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

  it("confirms narrative facts one at a time, only those with evidence in the patient's words", async () => {
    const c = SessionState.parse(await stateFixture("confirm"));
    const noSpan = { ...c.pending_confirmations[0]!, fact_id: "x", spans: [] };
    expect(factsToConfirm([...c.pending_confirmations, noSpan]).map((f) => f.fact_id)).not.toContain("x");
    let st = run([{ type: "server", state: c, copy }]);
    expect(texts(st)).toContain(tr.chat.factIntro);
    expect(texts(st).at(-1)).toBe("Göğüs ağrısı: var, 2 gündür. Doğru anlamış mıyım?");
    st = run([{ type: "factDecide", decision: "confirm", copy }, { type: "factDecide", decision: "reject", copy }, { type: "factFix", copy }, { type: "factFixText", text: "Geçmiyor", copy }, { type: "factFixed", copy }], st);
    expect(st.facts?.decisions.map((d) => d.decision)).toEqual(["confirm", "reject", "edit"]);
    expect(st.facts?.decisions[2]).toMatchObject({ value: { text: "Geçmiyor" } });
    expect(st.ask).toBeNull();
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
  it("a red-flag chip is read back first: no answer is posted until the patient confirms", async () => {
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    expect(await bubble(/Emin olmak için soruyorum: cevabınız “Hayır”, doğru mu\?/)).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: /Evet, doğru/ }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", skipped: false });
  });

  it("free words go through interpret and are never applied silently", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "yok öyle bir şey" }], needs_confirmation: true }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yok öyle bir şey{Enter}");
    expect(await bubble(/^Yani hayır, doğru mu\?$/)).toBeInTheDocument();
    expect(posts(calls, "/cp_radiation_arm/interpret")).toEqual([{ text: "yok öyle bir şey" }]);
    const card = screen.getByRole("group", { name: "Evet, doğru" });
    expect(within(card).getByText("Sizin sözleriniz: “yok öyle bir şey”")).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.click(within(card).getByRole("button", { name: "Düzelt" }));
    expect(await bubble(/Nasıl söylemek istersiniz/)).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("a confirmed reading whose words state more (related values) sends those words with the answer", async () => {
    // "6 gündür" on onset: the server reads onset_unit/onset_amount from the same words; the booth only
    // passes the patient's own text along, never the values.
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () =>
        json({
          candidates: [{ code: "no", label: "Hayır", quote: "6 gündür yok", related: [{ item_id: "onset_amount", value: 6 }] }],
          needs_confirmation: true,
        }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "6 gündür yok{Enter}");
    const card = await screen.findByRole("group", { name: "Evet, doğru" });
    await userEvent.click(within(card).getByRole("button", { name: /Evet, doğru/ }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", text: "6 gündür yok" });
  });

  it("a confirmed reading without related values sends no text", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "yok öyle bir şey" }], needs_confirmation: true }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yok öyle bir şey{Enter}");
    const card = await screen.findByRole("group", { name: "Evet, doğru" });
    await userEvent.click(within(card).getByRole("button", { name: /Evet, doğru/ }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).not.toHaveProperty("text");
  });

  it("no candidates: a kind clarify and the example chips again", async () => {
    mockApi(await stateFixture("question_1"), { "/interpret": () => json({ candidates: [], needs_confirmation: true }) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "hmm{Enter}");
    expect(await bubble(/tam anlayamadım/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Evet" })).toBeInTheDocument();
  });

  it("numbers are read locally and still confirmed; the answer then shows as a fact card", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    let answered = false;
    const calls = mockApi(q2, { "/answers": () => ((answered = true), json(q3)) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    expect(screen.getByRole("button", { name: "Bu ne demek?" })).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    expect(await bubble(/^Yani 100 miligram, doğru mu\?$/)).toBeInTheDocument();
    expect(answered).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: /Evet, doğru/ }));
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "med_aspirin_dose", value: 100 })]));
    const card = await screen.findByText("100 miligram", { selector: ".pw-factcard__value" });
    expect(card.closest(".pw-factcard")).toHaveTextContent("Sizin sözleriniz: “yüz”");
  });

  it("“Düzelt” on a fact card asks again inline, reads back, then PUTs the correction", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    const calls = mockApi(q2, { "PUT /answers/": () => json(q3), "/answers": () => json(q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    await screen.findByText("100 miligram", { selector: ".pw-factcard__value" });
    await userEvent.click(screen.getByRole("button", { name: /düzelt$/ }));
    expect(await bubble(/^Tabii, bu cevabı birlikte düzeltelim\.$/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Vazgeç" })).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "200{Enter}");
    expect(await bubble(/^Yani 200 miligram, doğru mu\?$/)).toBeInTheDocument();
    expect(puts(calls, "/answers/med_aspirin_dose")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: /Evet, doğru/ }));
    await waitFor(() => expect(puts(calls, "/answers/med_aspirin_dose")).toEqual([expect.objectContaining({ value: 200, mode: "typed" })]));
    expect(posts(calls, "/answers")).toHaveLength(1);
    expect(await bubble(/^Düzelttim, teşekkür ederim\.$/)).toBeInTheDocument();
    const value = await screen.findByText(/200 miligram/, { selector: ".pw-factcard__value" });
    expect(value).toHaveTextContent("Düzeltildi");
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
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    await userEvent.click(await screen.findByRole("button", { name: /düzelt$/ }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "200{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Mesajınız" })).toBeNull();
  });

  it("an api without corrections (404): the card is marked for the summary", async () => {
    const q2 = await stateFixture("question_2");
    const q3 = await stateFixture("question_3");
    mockApi(q2, { "PUT /answers/": () => json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404), "/answers": () => json(q3) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/aspirin/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "yüz{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    await userEvent.click(await screen.findByRole("button", { name: /düzelt$/ }));
    await userEvent.type(await screen.findByRole("textbox", { name: "Mesajınız" }), "200{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    expect(await bubble(/özette bu cevabı birlikte düzelteceğiz/)).toBeInTheDocument();
    expect(screen.getByText("Özette düzelteceğiz")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("interpret unavailable (404): the answer is read locally, still with a read-back", async () => {
    const calls = mockApi(await stateFixture("question_1"), { "/interpret": () => json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(screen.getByRole("textbox", { name: "Mesajınız" }), "evet var{Enter}");
    expect(await bubble(/^Yani evet, doğru mu\?$/)).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("narrative facts: one at a time, decisions posted together", async () => {
    const calls = mockApi(await stateFixture("confirm"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Göğüs ağrısı: var, 2 gündür/);
    await userEvent.click(screen.getByRole("button", { name: "Evet, doğru" }));
    await bubble(/Eforla artma/);
    await userEvent.click(screen.getByRole("button", { name: "Bunu söylemedim" }));
    await bubble(/Dinlenince geçme/);
    await userEvent.click(screen.getByRole("button", { name: "Evet, doğru" }));
    await waitFor(() => expect(posts(calls, "/confirmations")).toHaveLength(1));
    expect(posts(calls, "/confirmations")[0]).toEqual({
      decisions: [
        { fact_id: expect.any(String), decision: "confirm" },
        { fact_id: expect.any(String), decision: "reject" },
        { fact_id: expect.any(String), decision: "confirm" },
      ],
    });
  });

  it("department: the booked one is confirmed with a tap", async () => {
    const calls = mockApi(await stateFixture("department"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Randevunuz Kardiyoloji bölümüne görünüyor/);
    await userEvent.click(screen.getByRole("button", { name: "Evet, buraya geldim" }));
    await waitFor(() => expect(posts(calls, "/department")).toEqual([{ code: "kardiyoloji" }]));
  });

  it("“Bilmiyorum” on a red-flag item is still read back, then accepted as unknown", async () => {
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Bilmiyorum" }));
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    await waitFor(() => expect(posts(calls, "/answers")[0]).toMatchObject({ value: "unknown" }));
  });

  it("header: progress by section, speaker, staff call and the tired button", async () => {
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    expect(screen.getByRole("list", { name: "İlerleme" })).toHaveTextContent("Sorular · 4/12");
    expect(screen.getByRole("button", { name: "Görevli çağır" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yazıyı büyüt" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sesli okuma" })).toHaveAttribute("aria-pressed", "false");
  });

  it("RED interrupts the chat at once with the full-screen takeover", async () => {
    const red = await stateFixture("red");
    mockApi(await stateFixture("question_1"), { "/answers": () => json(red) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: "Evet" }));
    await userEvent.click(await screen.findByRole("button", { name: /Evet, doğru/ }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Mesajınız" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Görevli çağır" })).toBeNull();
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
