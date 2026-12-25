import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { chatReducer, initialChat, type ChatEvent, type ChatState, type Copy } from "@/chat/model";
import { isPartCheck, toldConfirm } from "@/chat/answer";
import ctx from "../fixtures/context_session.json";

/**
 * Pack revision 10 (round-8 F7): a question whose item the story already told is asked as a check with
 * the signed template ("Anlattığınıza göre: {label}: {value}. Doğru mu?", `question.confirm_tr`). "Evet"
 * answers with the told value; "Hayır" asks the question itself, answered as usual. No model text.
 */

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";
const copy: Copy = { t: tr, p: tr.chat.phrases, lang: "tr", departments: booth.departments, voice: true };
const CONFIRM = "Anlattığınıza göre: Göğüs ağrısının yayıldığı yer: Sol kola. Doğru mu?";

async function confirmState(extra: Record<string, unknown> = {}) {
  const s = structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>;
  s.question = {
    ...(s.question as object),
    item_id: "cp_radiation",
    kind: "single_choice",
    text_tr: "Ağrınız bir yere yayılıyor mu?",
    label_tr: "Göğüs ağrısının yayıldığı yer",
    options: [
      { code: "left_arm", text_tr: "Sol kola" },
      { code: "jaw", text_tr: "Çeneye" },
    ],
    told: { label_tr: "Göğüs ağrısının yayıldığı yer", value_tr: "Sol kola", origin: "narrative", value: "left_arm", fact_id: "f-1" },
    confirm_tr: CONFIRM,
    clip_url: "https://clips.example/q.mp3",
    ...extra,
  };
  return SessionState.parse(s);
}
const run = (events: ChatEvent[], from: ChatState = initialChat) => events.reduce(chatReducer, from);
const shown = (st: ChatState) => {
  let s = st;
  while (s.queue.length) s = chatReducer(s, { type: "reveal" });
  return s;
};

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
function mockApi(state: SessionState) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    calls.push({ url, body, method: init?.method ?? "GET" });
    if (url.includes("/booth/phrases") || url.endsWith("/tts")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
    return json(state);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body as Record<string, unknown>);
const bubble = (re: RegExp | string) => screen.findByText(re, { selector: ".pw-bubble__text" });
const composer = () => screen.getByRole("textbox", { name: "Mesajınız" });

describe("told-confirm (reducer)", () => {
  it("asks the signed check text instead of the told lead-in and the question, without the question's clip", async () => {
    const st = shown(run([{ type: "server", state: await confirmState(), copy }]));
    const last = st.msgs.at(-1)!;
    expect(last.text).toBe(CONFIRM);
    expect(last.from === "assistant" && last.clip).toBeFalsy();
    expect(st.msgs.map((m) => m.text)).not.toContain(tr.booth2.guide.told("Göğüs ağrısının yayıldığı yer", "Sol kola"));
  });

  it("'Hayır' asks the question itself, with its clip; a repeat then stays the question", async () => {
    const s = await confirmState();
    let st = run([{ type: "server", state: s, copy }, { type: "confirmNo", q: s.question! }]);
    expect(shown(st).msgs.at(-1)!.text).toBe("Ağrınız bir yere yayılıyor mu?");
    expect(st.ask?.kind === "question" && st.ask.plain).toBe(true);
    st = run([{ type: "guide", q: s.question!, guide: "repeat", copy }], st);
    expect(shown(st).msgs.at(-1)!.text).toBe("Ağrınız bir yere yayılıyor mu?");
  });

  it("no check without a told value or template (an older api keeps the told lead-in)", async () => {
    expect(toldConfirm((await confirmState({ confirm_tr: null })).question!)).toBeNull();
    const old = await confirmState({ confirm_tr: undefined, told: { label_tr: "Göğüs ağrısının yayıldığı yer", value_tr: "Sol kola" } });
    expect(toldConfirm(old.question!)).toBeNull();
    const st = shown(run([{ type: "server", state: old, copy }]));
    expect(st.msgs.slice(-2).map((m) => m.text)).toEqual([tr.booth2.guide.told("Göğüs ağrısının yayıldığı yer", "Sol kola"), "Ağrınız bir yere yayılıyor mu?"]);
  });
});

describe("told-confirm on the page", () => {
  it("'Evet' (tapped) answers with the told value", async () => {
    const calls = mockApi(await confirmState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Anlattığınıza göre/);
    await userEvent.click(await screen.findByRole("button", { name: /Evet/ }));
    await vi.waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation", value: "left_arm" });
  });

  it("'evet' (typed) answers with the told value", async () => {
    const calls = mockApi(await confirmState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Anlattığınıza göre/);
    await userEvent.type(composer(), "evet{Enter}");
    await vi.waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_radiation", value: "left_arm" });
  });

  it("'Hayır' asks the question with its options; nothing is sent", async () => {
    const calls = mockApi(await confirmState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Anlattığınıza göre/);
    await userEvent.click(await screen.findByRole("button", { name: /Hayır/ }));
    expect(await bubble("Ağrınız bir yere yayılıyor mu?")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Çeneye" })).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
    expect(posts(calls, "/confirmations")).toHaveLength(0);
  });
});

/**
 * Review of pack revision 22 (SC8): the check of a told "no" ("Anlattığınıza göre ateş yok, doğru mu?") is
 * decided locally only by the plain "evet"; "he", "var", "aynen öyle" go to the server with `check_shown`.
 */
describe("told-confirm of a told 'no'", () => {
  const ABSENT = "Anlattığınıza göre ateş yok, doğru mu?";
  const absentState = () =>
    confirmState({
      item_id: "fever_present",
      kind: "yes_no",
      text_tr: "Ateşiniz var mı?",
      label_tr: "Ateş",
      options: [],
      told: { label_tr: "Ateş", value_tr: "Hayır", origin: "narrative", value: "no", fact_id: "f-2" },
      confirm_tr: ABSENT,
    });

  it("'evet' (typed) answers with the told 'no'", async () => {
    const calls = mockApi(await absentState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/ateş yok, doğru mu/);
    await userEvent.type(composer(), "evet{Enter}");
    await vi.waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "fever_present", value: "no" });
  });

  it.each(["he", "var", "aynen öyle"])("'%s' is read by the server with check_shown, never taken as the 'no' here", async (said) => {
    const calls = mockApi(await absentState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/ateş yok, doğru mu/);
    await userEvent.type(composer(), `${said}{Enter}`);
    await vi.waitFor(() => expect(posts(calls, "/answers/fever_present/interpret")).toHaveLength(1));
    expect(posts(calls, "/answers/fever_present/interpret")[0]).toMatchObject({ text: said, check_shown: true });
    expect(posts(calls, "/answers").filter((b) => b.value === "no")).toHaveLength(0);
  });
});

/**
 * C-SIM verify-5 finding 13 (C-MED ruling): the check of a part the story told («… 20 dakikadan uzun
 * sürdüğünü söylediniz. Dinlenirken mi başladı?», `told.part`) asks a question of its own: its "Hayır" is the
 * answer "no", by tap or by word, with no re-ask. Every other told check keeps the re-ask (above).
 */
describe("told-confirm of a told part", () => {
  const DUTY = "Göğüs ağrınızın 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?";
  const DUTY_PROXY = "Hastanın göğüs ağrısının 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?";
  const partState = (confirm = DUTY) =>
    confirmState({
      item_id: "cp_rest_20min",
      kind: "yes_no",
      text_tr: "Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü?",
      label_tr: "Dinlenirken 20 dakikadan uzun göğüs ağrısı",
      options: [],
      told: { label_tr: "Dinlenirken 20 dakikadan uzun göğüs ağrısı", value_tr: "Evet", origin: "narrative", value: "yes", fact_id: "f-3", part: "duration" },
      confirm_tr: confirm,
    });

  it.each([DUTY, DUTY_PROXY])("'Hayır' (tapped) answers 'no' at once: %s", async (confirm) => {
    const calls = mockApi(await partState(confirm));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/20 dakikadan uzun sürdüğünü söylediniz/);
    await userEvent.click(await screen.findByRole("button", { name: /Hayır/ }));
    await vi.waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_rest_20min", value: "no" });
  });

  it.each([DUTY, DUTY_PROXY])("'hayır' (said or typed) answers 'no' at once: %s", async (confirm) => {
    const calls = mockApi(await partState(confirm));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/20 dakikadan uzun sürdüğünü söylediniz/);
    await userEvent.type(composer(), "hayır{Enter}");
    await vi.waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_rest_20min", value: "no" });
  });

  it("'Evet' still answers with the told 'yes'", async () => {
    const calls = mockApi(await partState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/20 dakikadan uzun sürdüğünü söylediniz/);
    await userEvent.click(await screen.findByRole("button", { name: /Evet/ }));
    await vi.waitFor(() => expect(posts(calls, "/answers")).toHaveLength(1));
    expect(posts(calls, "/answers")[0]).toMatchObject({ item_id: "cp_rest_20min", value: "yes" });
  });

  it("a told yes/no check without a part keeps the re-ask on 'Hayır'", async () => {
    const s = await partState();
    const whole = SessionState.parse({ ...s, question: { ...s.question!, told: { ...s.question!.told!, part: undefined }, confirm_tr: "Anlattığınıza göre: Dinlenirken 20 dakikadan uzun göğüs ağrısı: Evet. Doğru mu?" } });
    const calls = mockApi(whole);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await bubble(/Anlattığınıza göre/);
    await userEvent.click(await screen.findByRole("button", { name: /Hayır/ }));
    expect(await bubble("Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü?")).toBeInTheDocument();
    expect(posts(calls, "/answers")).toHaveLength(0);
  });

  it("isPartCheck: only a yes/no check with a part", async () => {
    const s = await partState();
    expect(isPartCheck(s.question!)).toBe(true);
    expect(isPartCheck({ ...s.question!, told: { ...s.question!.told!, part: undefined } })).toBe(false);
    expect(isPartCheck((await confirmState()).question!)).toBe(false);
  });
});
