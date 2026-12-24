import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import { SpeechQueue, type SpeechItem } from "@/chat/speech";
import { confidentLocal, intentOf } from "@/chat/answer";
import ctx from "../fixtures/context_session.json";

/**
 * Owner feedback round: one card per assistant turn, one facts card, direct answers taken at once,
 * the guide (why / what it means / again / staff / stop), latest-wins speech, never the patient's raw
 * words to TTS, the narrative continuation and follow-up lead-ins.
 */

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
const shown = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s;
};
const texts = (st: ChatState) => shown(st).msgs.map((m) => m.text);

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
function mockApi(state: Record<string, unknown>, routes: Record<string, (body: unknown) => Response> = {}) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (key) return routes[key]!(body);
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);
const bubble = (re: RegExp) => screen.findByText(re, { selector: ".pw-bubble__text" });
const composer = () => screen.getByRole("textbox", { name: "Mesajınız" });

describe("the guide (reducer)", () => {
  const onsetUnit = async (extra: Record<string, unknown> = {}) => {
    const s = await stateFixture("question_1");
    s.question = {
      ...(s.question as object),
      item_id: "onset_unit",
      kind: "single_choice",
      text_tr: "Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi?",
      label_tr: "Şikayetiniz ne kadar süredir var",
      help_tr: "Gün, hafta, ay ya da yıl olarak seçebilirsiniz.",
      options: [
        { code: "gun", text_tr: "Gün" },
        { code: "hafta", text_tr: "Hafta" },
      ],
      ...extra,
    };
    return SessionState.parse(s);
  };

  it("not understood: names the subject with the signed label and help, then the chips again", async () => {
    const s = await onsetUnit();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "guide", q: s.question!, guide: "explain", copy }]));
    expect(texts(st).at(-1)).toBe("Şunu soruyorum: şikayetiniz ne kadar süredir var. Gün, hafta, ay ya da yıl olarak seçebilirsiniz.");
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: "onset_unit" } });
  });

  it("why asked: the fixed warm explanation (or the pack's why), then the question again", async () => {
    const s = await onsetUnit();
    let st = shown(run([{ type: "server", state: s, copy }, { type: "guide", q: s.question!, guide: "why", copy }]));
    expect(texts(st).slice(-2)).toEqual([tr.booth2.guide.why, s.question!.text_tr]);
    const w = await onsetUnit({ why_tr: "Şikâyetin süresi doktorunuz için önemli." });
    st = shown(run([{ type: "server", state: w, copy }, { type: "guide", q: w.question!, guide: "why", copy }]));
    expect(texts(st).slice(-2)).toEqual(["Şikâyetin süresi doktorunuz için önemli.", w.question!.text_tr]);
  });

  it("unrecognised on a choice question: 'Sizi tam anlayamadım. … hakkında soruyorum', the choices or typing, never the same question again; free text keeps the clarify", async () => {
    // Sim review r4 (R4-M1): the question is still on screen; repeating it word for word is a loop.
    const s = await onsetUnit();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "clarify", q: s.question!, copy }]));
    expect(texts(st).at(-1)).toBe(tr.booth2.guide.unclear("Şikayetiniz ne kadar süredir var"));
    expect(texts(st).filter((x) => x === s.question!.text_tr)).toHaveLength(1);
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: "onset_unit" } });
    const f = await onsetUnit({ kind: "free_text", options: [] });
    const fst = shown(run([{ type: "server", state: f, copy }, { type: "clarify", q: f.question!, copy }]));
    expect(texts(fst).at(-1)).toBe(tr.chat.phrases.clarify);
    expect(texts(fst).filter((x) => x === f.question!.text_tr)).toHaveLength(1);
  });

  it("sim r4 R4-M1: the server's clarify text (a new wording) is asked; the same wording again is not", async () => {
    const s = await onsetUnit({ item_id: "current_medicines", kind: "yes_no", options: [], label_tr: "Düzenli kullanılan ilaç", text_tr: "Her gün ya da düzenli kullandığınız bir ilaç var mı?" });
    const c = await onsetUnit({ item_id: "current_medicines", kind: "yes_no", options: [], label_tr: "Düzenli kullanılan ilaç", text_tr: "Her gün veya sık sık içtiğiniz bir ilaç var mı?" });
    let st = shown(run([{ type: "server", state: s, copy }, { type: "wait" }, { type: "server", state: c, copy }]));
    expect(texts(st).slice(-2)).toEqual([tr.booth2.guide.unclear("Düzenli kullanılan ilaç"), c.question!.text_tr]);
    st = shown(run([{ type: "wait" }, { type: "server", state: structuredClone(c), copy }], st));
    expect(texts(st).at(-1)).toBe(tr.booth2.guide.unclear("Düzenli kullanılan ilaç"));
    expect(texts(st).filter((x) => x === c.question!.text_tr)).toHaveLength(1);
    expect(st.ask).toMatchObject({ kind: "question", q: { item_id: "current_medicines" } });
    expect(st.waiting).toBe(false);
  });

  it("the repeat guide still repeats on request ('tekrar eder misiniz')", async () => {
    const s = await onsetUnit();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "clarify", q: s.question!, copy }, { type: "guide", q: s.question!, guide: "repeat", copy }]));
    expect(texts(st).at(-1)).toBe(s.question!.text_tr);
  });

  it("repeat: the question again", async () => {
    const s = await onsetUnit();
    const st = shown(run([{ type: "server", state: s, copy }, { type: "guide", q: s.question!, guide: "repeat", copy }]));
    expect(texts(st).filter((x) => x === s.question!.text_tr)).toHaveLength(2);
  });

  it("onset after a multi-select gets a context line; a follow-up with context.about_label gets its lead-in", async () => {
    const q3 = SessionState.parse(await stateFixture("question_3"));
    const s = await onsetUnit();
    let st = shown(run([{ type: "server", state: q3, copy }, { type: "wait" }, { type: "server", state: s, copy }]));
    expect(texts(st).slice(-2)).toEqual([tr.booth2.guide.onsetContext, s.question!.text_tr]);
    const f = await onsetUnit({ item_id: "pain_site", context: { about_label: "Karın ağrısı" } });
    st = shown(run([{ type: "server", state: q3, copy }, { type: "wait" }, { type: "server", state: f, copy }]));
    expect(texts(st).slice(-2)).toEqual([tr.booth2.guide.about("Karın ağrısı"), f.question!.text_tr]);
  });

  it("the about lead-in is said once per topic per session, even when the topic comes back later", async () => {
    const q3 = SessionState.parse(await stateFixture("question_3"));
    const a = await onsetUnit({ item_id: "fever", kind: "yes_no", options: [], context: { about_label: "Ana şikâyet" } });
    const b = await onsetUnit({ item_id: "abdominal_pain", kind: "yes_no", options: [], context: { about_label: "Ana şikâyet" } });
    const c = await onsetUnit({ item_id: "pain_site", context: { about_label: "Ağrı" } });
    const d = await onsetUnit({ item_id: "polydipsia", kind: "yes_no", options: [], context: { about_label: "Ana şikâyet" } });
    const st = shown(run([
      { type: "server", state: q3, copy }, { type: "wait" },
      { type: "server", state: a, copy }, { type: "wait" },
      { type: "server", state: b, copy }, { type: "wait" },
      { type: "server", state: c, copy }, { type: "wait" },
      // The topic comes back after other questions: not said again (it repeated all session).
      { type: "server", state: d, copy },
    ]));
    const all = texts(st);
    expect(all.filter((x) => x === tr.booth2.guide.about("Ana şikâyet"))).toHaveLength(1);
    expect(all.filter((x) => x === tr.booth2.guide.about("Ağrı"))).toHaveLength(1);
  });

  it("owner finding 15: right after the story, the transition line alone, never a topic lead-in on top of it", async () => {
    const narrative = SessionState.parse(await stateFixture("narrative"));
    const first = await onsetUnit({ item_id: "pain_site", context: { about_label: "Ağrının yeri" } });
    const later = await onsetUnit({ item_id: "pain_character", context: { about_label: "Ağrının yeri" } });
    const st = shown(run([
      { type: "server", state: narrative, copy }, { type: "wait" },
      { type: "server", state: first, copy }, { type: "wait" },
      { type: "server", state: later, copy },
    ]));
    const all = texts(st);
    const at = all.indexOf(first.question!.text_tr);
    expect(all.slice(at - 1, at)).toEqual([tr.chat.phrases.transition_questions]);
    // The topic counts as introduced: not said later either.
    expect(all.filter((x) => x === tr.booth2.guide.about("Ağrının yeri"))).toHaveLength(0);
  });

  it("sim r3 M6: a question whose item the patient already told is put as a check (question.told)", async () => {
    const q3 = SessionState.parse(await stateFixture("question_3"));
    const told = { label_tr: "Tek tarafta ani güçsüzlük veya uyuşma", value_tr: "Evet" };
    const f = await onsetUnit({ item_id: "sudden_one_side_weakness", kind: "yes_no", options: [], told, context: { about_label: "Ağrı" } });
    const st = shown(run([{ type: "server", state: q3, copy }, { type: "wait" }, { type: "server", state: f, copy }]));
    expect(texts(st).slice(-2)).toEqual([tr.booth2.guide.told(told.label_tr, told.value_tr), f.question!.text_tr]);
    expect(tr.booth2.guide.told("Baş ağrısı", "Evet")).toBe("Anlattıklarınızdan not aldım: Baş ağrısı: Evet. Önemli olduğu için bir kez daha soruyorum.");
  });

  it("brief acknowledgements come from the fixed set, now and then, never every turn", async () => {
    const base = SessionState.parse(await stateFixture("question_1"));
    let st = run([{ type: "server", state: base, copy }]);
    const acks: string[] = [];
    for (let n = 4; n <= 9; n += 1) {
      // Plain (T1) questions: the fixture's own is a red-flag item, after which nothing is acknowledged (C-MED).
      const s = SessionState.parse({ ...structuredClone(base), question: { ...base.question!, item_id: `q${n}`, tier: "T1", red_flag: false }, progress: { answered: n, estimated_total: 40, fraction: 0.1 } });
      const before = shown(st).msgs.length;
      st = shown(run([{ type: "wait" }, { type: "server", state: s, copy }], st));
      acks.push(...st.msgs.slice(before).map((m) => m.text).filter((x) => (tr.booth2.guide.acks as readonly string[]).includes(x)));
    }
    expect(acks.length).toBeGreaterThan(0);
    expect(acks.length).toBeLessThan(6);
  });

  it("owner 2026-12-24: an acknowledgement only for a new answer: never for the same state again or an unchanged count", async () => {
    const base = SessionState.parse(await stateFixture("question_1"));
    const at = (item: string, answered: number) => SessionState.parse({ ...structuredClone(base), question: { ...base.question!, item_id: item, tier: "T1", red_flag: false }, progress: { answered, estimated_total: 40, fraction: 0.1 } });
    const isAck = (x: string) => (tr.booth2.guide.acks as readonly string[]).includes(x);
    let st = shown(run([{ type: "server", state: at("q3", 3), copy }]));
    // A new answer (3 -> 4, % 3 === 1) to a new question: one acknowledgement.
    let before = st.msgs.length;
    st = shown(run([{ type: "wait" }, { type: "server", state: at("q4", 4), copy }], st));
    expect(st.msgs.slice(before).filter((m) => isAck(m.text))).toHaveLength(1);
    // The same question with the same count, sent again: none.
    before = st.msgs.length;
    st = shown(run([{ type: "wait" }, { type: "server", state: at("q4b", 4), copy }], st));
    expect(st.msgs.slice(before).filter((m) => isAck(m.text))).toHaveLength(0);
    // Viva's own clipped line, not the voiceless pair.
    expect(tr.booth2.guide.acks).toEqual(["Anladım, teşekkürler."]);
  });

  it("C-MED: no acknowledgement after a red-flag answer or before a red-flag question", async () => {
    const base = SessionState.parse(await stateFixture("question_1"));
    const at = (item: string, answered: number, red = false) =>
      SessionState.parse({ ...structuredClone(base), question: { ...base.question!, item_id: item, red_flag: red, tier: red ? "T0" : "T1" }, progress: { answered, estimated_total: 40, fraction: 0.1 } });
    const isAck = (x: string) => (tr.booth2.guide.acks as readonly string[]).includes(x);
    const acksIn = (from: ReturnType<typeof at>, to: ReturnType<typeof at>) => {
      const st = shown(run([{ type: "server", state: from, copy }]));
      const before = st.msgs.length;
      const after = shown(run([{ type: "wait" }, { type: "server", state: to, copy }], st));
      return after.msgs.slice(before).filter((m) => isAck(m.text)).length;
    };
    // The control: a new answer between plain questions is acknowledged (3 -> 4).
    expect(acksIn(at("q3", 3), at("q4", 4))).toBe(1);
    // The answer was to a red-flag question («evet, göğsüm sıkışıyor»): no thanks.
    expect(acksIn(at("chest", 3, true), at("q4", 4))).toBe(0);
    // The next question is a red-flag check: it comes straight away.
    expect(acksIn(at("q3", 3), at("chest", 4, true))).toBe(0);
    // The answer just made the visit RED (any item, «evet, kan kusuyorum»): the RED script takes over, no thanks.
    const red = SessionState.parse({ ...structuredClone(at("q4", 4)), screen: "red_core" });
    expect(acksIn(at("q3", 3), red)).toBe(0);
    const st = shown(run([{ type: "server", state: at("q3", 3), copy }]));
    const after = shown(run([{ type: "wait" }, { type: "server", state: red, copy }], st));
    expect(after.msgs.slice(st.msgs.length).map((m) => m.text)).toContain(tr.redCore.banner);
  });

  it("templates carry no advice, reasoning or diagnosis words (all four languages)", () => {
    const deny = [/tanı/i, /teşhis/i, /ilaç al/i, /endişelenme/i, /\bnormal/i, /ciddi değil/i, /merak etme/i, /geçer\b/i, /diagnos/i, /don't worry/i, /take (a|your) /i, /not serious/i, /تشخيص/, /لا تقلق/, /диагноз/i, /не волнуйтесь/i];
    const strings = (o: unknown): string[] =>
      typeof o === "string" ? [o] : typeof o === "function" ? [String((o as (a: string, b: string) => string)("X", "Y"))] : o && typeof o === "object" ? Object.values(o).flatMap(strings) : [];
    for (const d of [tr, en, ar, ru]) {
      const all = [...strings(d.booth2.guide), d.booth2.factsIntro, d.booth2.factsAgain, d.booth2.factsHint, d.booth2.narrativeMore, d.booth2.narrativeCue];
      for (const s of all) for (const re of deny) expect(s, `${s} ~ ${re}`).not.toMatch(re);
    }
  });
});

describe("direct answers and intents (pure)", () => {
  it("exact option, yes/no and number words are confident; looser words are not", async () => {
    const q1 = SessionState.parse(await stateFixture("question_1")).question!;
    expect(confidentLocal(q1, "yok", tr, "tr")).toEqual({ value: "no", label: "Hayır" });
    expect(confidentLocal(q1, "Evet.", tr, "tr")).toEqual({ value: "yes", label: "Evet" });
    expect(confidentLocal(q1, "evet var biraz", tr, "tr")).toBeNull();
    const q2 = SessionState.parse(await stateFixture("question_2")).question!;
    expect(confidentLocal(q2, "yüz", tr, "tr")).toMatchObject({ value: 100 });
    expect(confidentLocal(q2, "100 miligram", tr, "tr")).toMatchObject({ value: 100 });
    // A negation or a whole sentence is not a plain number: interpret and the check card decide.
    expect(confidentLocal(q2, "100 tane değil, 100 miligram", tr, "tr")).toBeNull();
    expect(confidentLocal(q2, "sanırım sabah yüz miligram kadar aldım", tr, "tr")).toBeNull();
    expect(confidentLocal({ ...q1, kind: "single_choice", options: [{ code: "gun", text_tr: "Gün" }] }, "gun", tr, "tr")).toEqual({ value: "gun", label: "Gün" });
  });

  it("'ne alakası var', 'ne demek', 'tekrar' are intents; the api's intent wins; answers are not", () => {
    expect(intentOf("ne alakası var", tr, "tr")).toBe("why_asked");
    expect(intentOf("Ne demek?", tr, "tr")).toBe("not_understood");
    expect(intentOf("tekrar", tr, "tr")).toBe("repeat");
    // No staff-call feature (owner decision): asking for staff is not an intent.
    expect(intentOf("görevli çağırın", tr, "tr")).toBeNull();
    expect(intentOf("yoruldum", tr, "tr")).toBe("stop");
    expect(intentOf("yok", tr, "tr")).toBeNull();
    expect(intentOf("üç gündür başım ağrıyor", tr, "tr")).toBeNull();
    expect(intentOf("bilmem", tr, "tr", "why_asked")).toBe("why_asked");
    expect(intentOf("bilmem", tr, "tr", "something_else")).toBeNull();
  });
});

describe("sim review r12 C1: the yes/no read-back names the item", () => {
  const withLabel = async (label: string | null) => {
    const s = await stateFixture("question_1");
    s.question = { ...(s.question as object), label_tr: label };
    return SessionState.parse(s);
  };
  const cases: [Copy, string, string, string][] = [
    // Pack revision 20 (sign-off item 10, owner-approved): the Turkish read-back names the fact with the signed
    // ending "yok, doğru mu?"; it was "Yani aşırı uyku hâli ya da kafa karışıklığı — Hayır, doğru mu?".
    [copy, "Aşırı uyku hâli ya da kafa karışıklığı", "Hayır", "Yani aşırı uyku hâli ya da kafa karışıklığı yok, doğru mu?"],
    [{ ...copy, t: en, p: en.chat.phrases, lang: "en" }, "Drowsiness or confusion", "No", "So drowsiness or confusion — No, is that right?"],
    [{ ...copy, t: ru, p: ru.chat.phrases, lang: "ru" }, "Сонливость или спутанность", "Нет", "То есть сонливость или спутанность — Нет, верно?"],
    [{ ...copy, t: ar, p: ar.chat.phrases, lang: "ar" }, "نعاس أو تشوش", "لا", "أي أنّ نعاس أو تشوش — لا، هل هذا صحيح؟"],
  ];
  it.each(cases)("%#: the existing template with the signed label and the answer", async (c, label, answer, expected) => {
    const s = await withLabel(label);
    const st = run([{ type: "server", state: s, copy: c }, { type: "whyCheck", q: s.question!, candidate: { value: "no", label: answer }, copy: c }]);
    expect(texts(st).at(-1)).toBe(expected);
  });
  it("without a signed label the read-back is as before", async () => {
    const s = await withLabel(null);
    const st = run([{ type: "server", state: s, copy }, { type: "whyCheck", q: s.question!, candidate: { value: "no", label: "Hayır" }, copy }]);
    expect(texts(st).at(-1)).toBe("Yani hayır, doğru mu?");
  });
});

describe("the guide on the page", () => {
  it("'ne alakası var' is never an answer: the reason, then the question again; nothing is sent", async () => {
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "ne alakası var{Enter}");
    expect(await bubble(/ilgisiz görünebilir/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Hayır" })).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("sim-review r2 (R2-C3): a clear answer with 'ne alakası var' gets the reason and 'Yani hayır, doğru mu?', not a re-ask", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () =>
        json({ candidates: [{ code: "no", label: "Hayır", quote: "yok. ne alakasi var", confidence: "needs_check" }], needs_confirmation: true, intent: "why_asked", source: "rules" }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "yok. ne alakasi var{Enter}");
    expect(await bubble(/ilgisiz görünebilir/)).toBeInTheDocument();
    expect(await bubble(/^Yani hayır, doğru mu\?$/)).toBeInTheDocument();
    expect(posts(calls, "/interpret")).toHaveLength(1);
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.click(await screen.findByRole("button", { name: tr.chat.factYes }));
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ item_id: "cp_radiation_arm", value: "no" })]));
  });

  it("sim-review r2 (R2-C3): a typed 'evet' to the offered answer takes it; 'hayır' asks again", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": (b) =>
        (b as { text: string }).text.includes("alaka")
          ? json({ candidates: [{ code: "no", label: "Hayır", quote: "x" }], intent: "why_asked" })
          : json({ candidates: [], yes_no: null }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "hayir kanama yok, ne alakasi var ki{Enter}");
    expect(await bubble(/^Yani hayır, doğru mu\?$/)).toBeInTheDocument();
    await userEvent.type(composer(), "hayır{Enter}");
    const said = () => [...document.querySelectorAll(".pw-bubble__text")].map((n) => n.textContent);
    await waitFor(() => expect(said()).toContain(tr.chat.retry), { timeout: 3000 });
    expect(posts(calls, "/answers")).toHaveLength(0);
    await userEvent.type(composer(), "yok. ne alakasi var{Enter}");
    await waitFor(() => expect(screen.getAllByText(/^Yani hayır, doğru mu\?$/, { selector: ".pw-bubble__text" })).toHaveLength(2), { timeout: 3000 });
    await userEvent.type(composer(), "evet{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ value: "no" })]));
  });

  it("sim-review r2 (R2-C1) / r4 (R4-M1): an abstention posts not_understood (never an answer); the signed clarify is asked, then the choices or typing, never the same question twice", async () => {
    const q1 = await stateFixture("question_1");
    const clarified = structuredClone(q1);
    (clarified.question as Record<string, unknown>).text_tr = "Kolunuza, çenenize ya da sırtınıza vuran bir ağrı var mı?";
    const calls = mockApi(q1, {
      "/interpret": () => json({ candidates: [], intent: null, source: "rules", abstain: "episodic" }),
      "/answers": () => json(clarified),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza, çenenize ya da sırtınıza yayılıyor/);
    await userEvent.type(composer(), "dün oldu geçti{Enter}");
    expect(await bubble(/vuran bir ağrı var mı/)).toBeInTheDocument();
    const sent = posts(calls, "/answers") as { item_id: string; value: unknown; client_ts: string; text?: string }[];
    expect(sent).toEqual([expect.objectContaining({ item_id: "cp_radiation_arm", value: "not_understood", skipped: false })]);
    expect(sent[0]!.text).toBeUndefined(); // the words are no answer: nothing is filled from them
    // Again: not_understood again, and the same (clarify) wording is not asked a second time.
    await userEvent.type(composer(), "dün oldu geçti{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(2));
    await waitFor(() => expect(screen.getAllByText(/Sizi tam anlayamadım/, { selector: ".pw-bubble__text" })).toHaveLength(2));
    expect(screen.getAllByText(/vuran bir ağrı var mı/, { selector: ".pw-bubble__text" })).toHaveLength(1);
    expect(await screen.findByRole("button", { name: "Evet" })).toBeInTheDocument();
    // Each not_understood has its own client_ts: the real answer later is never taken for a retry of one.
    const ts = (posts(calls, "/answers") as { client_ts: string }[]).map((b) => b.client_ts);
    expect(new Set(ts).size).toBe(2);
    await userEvent.click(screen.getByRole("button", { name: "Hayır" }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(3));
    const last = (posts(calls, "/answers") as { value: unknown; client_ts: string }[]).at(-1)!;
    expect(last.value).toBe("no");
    expect(ts).not.toContain(last.client_ts);
  });

  it("sim review r7 (R7-M1): the words of unread replies go once with that question's answer as earlier_text", async () => {
    const q1 = await stateFixture("question_1");
    const calls = mockApi(q1, {
      "/interpret": () => json({ candidates: [], intent: null, source: "rules", abstain: "question" }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "ben bilmemek{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect((posts(calls, "/answers")[0] as { earlier_text?: string }).earlier_text).toBeUndefined();
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(2));
    const last = posts(calls, "/answers").at(-1) as { value: unknown; earlier_text?: string; text?: string };
    expect(last.value).toBe("no");
    expect(last.earlier_text).toBe("ben bilmemek");
    expect(last.text).toBeUndefined();
  });

  it("R4-M1: offline (no interpret) an unread reply is asked again locally; nothing is sent", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ error: { code: "unavailable", message_tr: "Yok", retryable: true } }, 503),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "şey işte{Enter}");
    expect(await bubble(/tam anlayamadım/i)).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("the api's intent (not_understood) is a guide reply, not an answer", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "yes", label: "Evet" }], needs_confirmation: true, intent: "not_understood" }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "bu soru neyi soruyor acaba{Enter}");
    await waitFor(() => expect(document.querySelectorAll(".pw-bubble__text").length).toBeGreaterThan(2));
    expect(posts(calls, "/answers")).toHaveLength(0);
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
    expect(await screen.findByRole("button", { name: "Evet" })).toBeInTheDocument();
  });

  it("contract #31: intent off_topic is the 'Sizi tam anlayamadım' guide reply, never an answer", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [], needs_confirmation: true, intent: "off_topic" }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "bugün hava çok güzel{Enter}");
    expect(await bubble(/Sizi tam anlayamadım/)).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
    expect(screen.queryByText(/Biraz daha anlatır mısınız/)).toBeNull();
  });

  it("contract #31: per-candidate confident is taken with a receipt; confident on a red-flag item still goes to the check card", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "no", label: "Hayır", quote: "pek sayılmaz", confidence: "confident" }], needs_confirmation: false }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "pek sayılmaz{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toEqual([expect.objectContaining({ value: "no" })]));
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
    vi.restoreAllMocks();
  });

  it("contract #31: a red flag read from loose words is never taken: asked again with its options, no 'doğru mu?' loop", async () => {
    const calls = mockApi(await stateFixture("question_1"), {
      "/interpret": () => json({ candidates: [{ code: "yes", label: "Evet", quote: "biraz", confidence: "needs_check", confirm_explicitly: true }], needs_confirmation: true }),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "biraz öyle{Enter}");
    expect(await bubble(/Sizi tam anlayamadım/)).toBeInTheDocument();
    expect(screen.queryByText(/Doğru anladım mı/)).toBeNull();
    expect(screen.queryByText(/doğru mu\?/)).toBeNull();
    expect(await screen.findByRole("button", { name: "Evet" })).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("'görevli çağırın' opens no staff-call sheet; 'yoruldum' opens the finish-early dialog", async () => {
    const q1 = await stateFixture("question_1");
    q1.can_finish_early = true;
    mockApi(q1);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "görevli çağırın{Enter}");
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.type(composer(), "yoruldum{Enter}");
    expect(await screen.findByRole("dialog", { name: tr.common.tiredConfirmTitle })).toBeInTheDocument();
  });

  it("the narrative opening is roomy: a taller field and a 'long answers are welcome' line, no chips", async () => {
    mockApi(await stateFixture("narrative"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Bugün sizi buraya ne getirdi/);
    expect(composer()).toHaveAttribute("rows", "3");
    expect(composer()).toHaveAccessibleDescription(tr.booth2.narrativeCue);
    expect(document.querySelector(".chatx-answers")).toBeNull();
  });

  it("a 'Not aldım: …' receipt after a story turn is shown but never spoken; the question still is", async () => {
    const n = (await stateFixture("narrative")) as unknown as SessionState;
    const after = {
      ...structuredClone(n),
      narrative: { ...n.narrative!, open: true, turns: 1, max_turns: 4, covered: [{ item_id: "chief_complaint", label_tr: "Ana şikâyet", status: "pending" }] },
    } as SessionState;
    const st = shown(run([{ type: "server", state: n, copy }, { type: "wait" }, { type: "server", state: after, copy }]));
    const noted = st.msgs.find((m) => m.text === tr.booth2.narrativeNoted("Ana şikâyet"));
    const more = st.msgs.find((m) => m.text === tr.booth2.narrativeMore);
    expect(noted).toMatchObject({ from: "assistant", silent: true });
    expect(more && "silent" in more ? more.silent : undefined).toBeFalsy();
  });

  it("RB-22: a signed follow prompt replaces 'anything else?' and the story goes on in the patient's words", async () => {
    const n = (await stateFixture("narrative")) as unknown as SessionState;
    const text_tr = "Şikâyetiniz başladığından beri nasıl seyretti?";
    const after = {
      ...structuredClone(n),
      narrative: { ...n.narrative!, open: true, turns: 1, max_turns: 4, follow_prompt: { n: 1, text_tr }, covered: [] },
    } as SessionState;
    const st = shown(run([{ type: "server", state: n, copy }, { type: "wait" }, { type: "server", state: after, copy }]));
    expect(st.msgs.find((m) => m.text === text_tr)).toMatchObject({ from: "assistant" });
    expect(st.msgs.find((m) => m.text === tr.booth2.narrativeMore)).toBeUndefined();
    expect(st.ask).toEqual({ kind: "narrative" });
  });

  it("RB-22: after the red flags the story opens again with the background prompt, not the first prompt", async () => {
    const n = (await stateFixture("narrative")) as unknown as SessionState;
    const q = (await stateFixture("question_1")) as unknown as SessionState;
    const text_tr = "Bilinen bir hastalığınız var mı?";
    const reopened = { ...structuredClone(n), narrative: { ...n.narrative!, open: true, turns: 2, max_turns: 4, follow_prompt: { n: 2, text_tr }, covered: [] } } as SessionState;
    const st = shown(run([{ type: "server", state: q, copy }, { type: "server", state: reopened, copy }]));
    expect(st.msgs.at(-1)).toMatchObject({ from: "assistant", text: text_tr });
    expect(st.ask).toEqual({ kind: "narrative" });
  });

  it("#32 multi-turn narrative: covered labels as '✓' chips, the composer stays open, 'Bu kadar, başka yok' sends done: true", async () => {
    const n = await stateFixture("narrative");
    const c = await stateFixture("confirm");
    const after = {
      ...structuredClone(n),
      narrative: { open: true, turns: 1, max_turns: 4, time_left_s: 95, closed_reason: null, covered: [{ item_id: "chief_complaint", label_tr: "Ana şikâyet", status: "pending" }, { item_id: "pain_present", label_tr: "Ağrı", status: "pending" }] },
    };
    const calls = mockApi(n, {
      "/narrative": (body) => json((body as { done?: boolean }).done ? c : after),
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Bugün sizi buraya ne getirdi/);
    await userEvent.type(composer(), "basim agriyo iki gundur{Enter}");
    expect(await bubble(/Not aldım: Ana şikâyet, Ağrı/)).toBeInTheDocument();
    expect(await bubble(/Başka eklemek istediğiniz bir şey var mı\?/)).toBeInTheDocument();
    const group = await screen.findByRole("group", { name: tr.booth2.narrativeMore });
    const covered = within(group).getByRole("list", { name: tr.booth2.narrativeCovered });
    expect(within(covered).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Ana şikâyet", "Ağrı"]);
    // Covered items are not buttons; remaining turns are said softly.
    expect(within(group).queryByRole("button", { name: "Ağrı" })).toBeNull();
    expect(within(group).getByText(tr.booth2.narrativeLeft(3))).toBeInTheDocument();
    // The roomy composer stays open for another turn.
    expect(composer()).toHaveAttribute("rows", "3");
    await userEvent.click(within(group).getByRole("button", { name: "Bu kadar, başka yok" }));
    await waitFor(() => expect(posts(calls, "/narrative").at(-1)).toMatchObject({ done: true }));
    expect(calls.some((x) => x.url.endsWith("/narrative/done"))).toBe(false);
  });

  it("#32 the patient's own words go with the answer (text), never a chip label; reply facts are noted and not asked", async () => {
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    const after = {
      ...q2,
      deferred: ["onset_unit"],
      pending_confirmations: [{ fact_id: "f-reply-1", item_id: "onset_unit", label_tr: "Ne zamandır", value_tr: "2 gündür", spans: [], origin: "reply" }],
    };
    const calls = mockApi(q1, { "/answers": () => json(after) });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.type(composer(), "yok{Enter}");
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", text: "yok" });
    expect(await bubble(/Cevabınızdan not aldım: Ne zamandır\./)).toBeInTheDocument();
    // Never the value the model read, only the signed label.
    expect(screen.queryByText(/2 gündür/)).toBeNull();
  });

  it("#32 a chip tap sends no text", async () => {
    const calls = mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).not.toHaveProperty("text");
  });

  it("#32 context.about_label: '{label} hakkında birkaç şey daha soracağım.' (that field only)", () => {
    expect(tr.booth2.guide.about("Ağrı")).toBe("Ağrı hakkında birkaç şey daha soracağım.");
  });
});

describe("speech: latest wins, never the patient's own words", () => {
  it("a newer turn stops the older one at once, aborts its fetch and never plays it late", async () => {
    const played: string[] = [];
    const signals: AbortSignal[] = [];
    const pending: ((u: string) => void)[] = [];
    const q = new SpeechQueue({
      resolve: (i, signal) => {
        signals.push(signal);
        return new Promise<string>((r) => pending.push(() => r(`tts:${i.text}`)));
      },
      play: async (url, current) => {
        if (current()) played.push(url);
      },
      stop: () => undefined,
    });
    const item = (id: number, text: string, turn: number): SpeechItem => ({ id, text, clip: null, turn });
    q.enqueue(item(1, "soru 1", 0));
    q.enqueue(item(2, "soru 2", 1));
    q.enqueue(item(3, "soru 3", 2));
    // The fetches of turns 0 and 1 resolve late: they must not play.
    pending.forEach((f) => f(""));
    await new Promise((r) => setTimeout(r, 0));
    pending.slice(2).forEach((f) => f(""));
    await new Promise((r) => setTimeout(r, 0));
    expect(signals[0]!.aborted).toBe(true);
    expect(signals[1]!.aborted).toBe(true);
    expect(played).toEqual(["tts:soru 3"]);
    // A late item of an older turn is dropped.
    q.enqueue(item(4, "eski", 1));
    expect(q.pending).toBe(0);
  });

  it("answering three questions quickly: only the last question's clip plays, no earlier play() after a newer turn", async () => {
    const plays: string[] = [];
    class FakeAudio {
      src = "";
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      play() {
        plays.push(this.src);
        return Promise.resolve();
      }
      pause() {}
      removeAttribute() {
        this.src = "";
      }
    }
    vi.stubGlobal("Audio", FakeAudio);
    const consents = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
    const [q1, q2, q3, sum] = await Promise.all(["question_1", "question_2", "question_3", "summary"].map(stateFixture));
    for (const s of [q1, q2, q3, sum]) s!.consents = consents;
    let n = 0;
    const next = [q2, q3, sum];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
      if (url.endsWith("/tts")) return json({ clip_url: `/clip/${encodeURIComponent(body.text_tr)}` });
      if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      if (url.endsWith("/answers")) return json(next[n++]);
      return json(n === 0 ? q1 : next[n - 1]);
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    await bubble(/aspirin/);
    await userEvent.click(await screen.findByRole("button", { name: "Bilmiyorum" }));
    await bubble(/hangileri/);
    await waitFor(() => expect(plays.at(-1)).toContain(encodeURIComponent("hangileri")));
    const firstQ3 = plays.findIndex((p) => p.includes(encodeURIComponent("hangileri")));
    expect(plays.slice(firstQ3).every((p) => !p.includes(encodeURIComponent("kolunuza")) && !p.includes(encodeURIComponent("aspirin")))).toBe(true);
    vi.unstubAllGlobals();
  });

  it("staging bug 1: after the narrative, ack + transition + question are ONE assistant bubble with one replay and one TTS sequence", async () => {
    const plays: string[] = [];
    class FakeAudio {
      src = "";
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      play() {
        plays.push(this.src);
        // Finish at once so the turn's clip queue runs through.
        queueMicrotask(() => this.onended?.());
        return Promise.resolve();
      }
      pause() {}
      removeAttribute() {
        this.src = "";
      }
    }
    vi.stubGlobal("Audio", FakeAudio);
    const consents = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
    const n = await stateFixture("narrative");
    const q1 = await stateFixture("question_1");
    n.consents = consents;
    q1.consents = consents;
    const tts: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
      if (url.endsWith("/tts")) {
        tts.push(body.text_tr);
        return json({ clip_url: `/clip/${tts.length}` });
      }
      if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      if (url.endsWith("/narrative")) return json(q1);
      return json(n);
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Bugün sizi buraya ne getirdi/);
    const before = document.querySelectorAll(".pw-chat__item--assistant").length;
    await userEvent.type(composer(), "İki gündür göğsüm ağrıyor.{Enter}");
    await bubble(/kolunuza/);
    await waitFor(() => expect(document.querySelectorAll(".pw-chat__item--assistant").length).toBe(before + 1));
    const turn = [...document.querySelectorAll(".pw-chat__item--assistant")].at(-1)!;
    // The acknowledgement / transition and the question share the one card…
    expect(turn.textContent).toMatch(/Şimdi birkaç kısa soru soracağım/);
    expect(turn.textContent).toMatch(/kolunuza/);
    expect(turn.querySelectorAll(".ov-bubble")).toHaveLength(1);
    // …with one replay control.
    expect(within(turn as HTMLElement).getAllByRole("button", { name: tr.chat.replay ?? "Tekrar dinle" })).toHaveLength(1);
    // One TTS sequence, in order: transition before the question, nothing from an older turn after it.
    await waitFor(() => expect(tts.some((x) => /kolunuza/.test(x))).toBe(true));
    const iTrans = tts.findIndex((x) => /Şimdi birkaç kısa soru/.test(x));
    const iQ = tts.findIndex((x) => /kolunuza/.test(x));
    expect(iTrans).toBeGreaterThanOrEqual(0);
    expect(iTrans).toBeLessThan(iQ);
    expect(tts.slice(iTrans).some((x) => /Bugün sizi buraya ne getirdi/.test(x))).toBe(false);
    vi.unstubAllGlobals();
  });

  it("staging bug 2: a new assistant message stops the previous one's speech at once; typing or tapping stops it too", async () => {
    const events: string[] = [];
    class FakeAudio {
      src = "";
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      play() {
        events.push(`play ${this.src}`);
        return Promise.resolve(); // never ends on its own: a long message still playing
      }
      pause() {
        events.push("pause");
      }
      removeAttribute() {
        this.src = "";
      }
    }
    vi.stubGlobal("Audio", FakeAudio);
    const consents = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
    const [q1, q2] = await Promise.all(["question_1", "question_2"].map(stateFixture));
    q1!.consents = consents;
    q2!.consents = consents;
    let answered = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
      if (url.endsWith("/tts")) return json({ clip_url: `/clip/${encodeURIComponent(body.text_tr)}` });
      if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      if (url.endsWith("/answers")) {
        answered = true;
        return json(q2);
      }
      return json(answered ? q2 : q1);
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/kolunuza/);
    // The resume turn ("Kaldığımız yerden…" + the question) is being read and never ends on its own.
    await waitFor(() => expect(events.some((e) => e.startsWith("play"))).toBe(true));
    const playing = events.length;
    // The patient taps while the question is still being read: speech stops before anything else.
    await userEvent.click(await screen.findByRole("button", { name: "Hayır" }));
    expect(events.slice(playing)[0]).toBe("pause");
    await bubble(/aspirin/);
    // The new message starts (its first clip), and nothing from the previous message plays after the tap.
    await waitFor(() => expect(events.slice(playing).some((e) => e.startsWith("play"))).toBe(true));
    const old = (e: string) => e.includes(encodeURIComponent("kolunuza")) || e.includes(encodeURIComponent("Kaldığımız"));
    expect(events.slice(playing).some(old)).toBe(false);
    // Typing (sending) stops the current message too.
    const mark = events.length;
    await userEvent.type(composer(), "100{Enter}");
    expect(events.slice(mark)[0]).toBe("pause");
    vi.unstubAllGlobals();
  });

  it("the patient's raw words are never sent to TTS (facts card, check card)", async () => {
    const c = await stateFixture("confirm");
    c.consents = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];
    const facts = c.pending_confirmations as Record<string, unknown>[];
    facts[0] = { ...facts[0], label_tr: "Ana şikâyet", value_tr: "basim agriyo" };
    const calls = mockApi(c);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("group", { name: tr.booth2.factsList });
    await waitFor(() => expect(posts(calls, "/tts").length).toBeGreaterThan(0));
    const spoken = posts(calls, "/tts").map((b) => (b as { text_tr: string }).text_tr);
    expect(spoken.some((x) => /basim agriyo|Merdiven çıkınca|Geçiyor/.test(x))).toBe(false);
    expect(spoken).toContain(tr.booth2.factsIntro);
  });
});

describe("CSS", () => {
  it("the receipt and the facts card use logical properties and no dashed borders", () => {
    const sheet = readFileSync(resolve(__dirname, "../../src/app/chat-enhance.css"), "utf8");
    const block = sheet.slice(sheet.indexOf("/* ── Receipts and the facts card"));
    expect(block).not.toMatch(/(margin|padding)-(left|right)|\b(left|right):|dashed/);
  });
});
