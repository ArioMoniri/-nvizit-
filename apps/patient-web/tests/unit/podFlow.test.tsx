import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BoothApp, SessionRunner, podContext } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { Presentation } from "@/lib/presentation";

/** The pod's booth (onprem-v1 sections 5.3, 5.4 and 10.6): no staff sign-in, no BFF; T.C. → session → story. */
const SID = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d";
const LOOKUP = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c";
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false } };
const ONE = { lookup_id: LOOKUP, appointments: [{ choice_id: "c1", display_name: "Deneme Hasta", sex: "F", age_years: 47, department: "Kardiyoloji", doctor: "Dr. Deneme Hekim", date: "2026-12-19", time: "10:30" }] };
const o = tr.stage.onboarding;

type Call = { url: string; body: unknown; method: string };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const err = (code: string, status: number) => json({ error: { code, message_tr: "x", retryable: false } }, status);

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

function mockApi(routes: Record<string, (body: unknown, method: string) => Response>) {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const body = init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null;
    const method = init?.method ?? "GET";
    calls.push({ url, body, method });
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (key) return routes[key]!(body, method);
    if (url.includes("/booth/presentation")) return json(STAGE);
    return err("not_found", 404);
  });
  return calls;
}
const posts = (calls: Call[], path: string) => calls.filter((c) => c.method === "POST" && c.url.endsWith(path)).map((c) => c.body);

async function verify() {
  for (const d of "10000000146") await userEvent.click(await screen.findByRole("button", { name: d }));
  await userEvent.click(screen.getByRole("button", { name: o.go }));
  await screen.findByText(o.found);
  await userEvent.click(screen.getByRole("button", { name: o.mine }));
}

describe("the pod: the session starts from the T.C. number", () => {
  it("no BFF: the keypad, the lookup, then the ticket body starts the session", async () => {
    const consent = await stateFixture("consent");
    const calls = mockApi({
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => json({ session_id: SID, resume_until: "2026-12-19T12:00:00Z", state: consent, resumed: false }, 201),
      [`/sessions/${SID}/state`]: () => json(consent),
    });
    render(<BoothApp />);
    await verify();
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(1));
    const sent = posts(calls, "/booth/sessions")[0] as { consent_sha256: Record<string, string> };
    expect(sent).toEqual({ lookup_id: LOOKUP, choice_id: "c1", confirmed: true, on_existing: null, language: "tr", mode: "voice", consent_sha256: expect.any(Object) });
    // The hashes of the consent texts shown now: a session given back after a reset asks again if they changed.
    expect(Object.keys(sent.consent_sha256).sort()).toEqual(["ai_processing_cross_border", "health_data_processing", "voice_recording"]);
    expect(Object.values(sent.consent_sha256).every((h) => /^[0-9a-f]{64}$/.test(h))).toBe(true);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith(`/sessions/${SID}/state`))).toBe(true));
    // The T.C. number never travels anywhere but the lookup.
    expect(calls.filter((c) => JSON.stringify(c.body ?? "").includes("10000000146")).map((c) => c.url.replace(/^.*\/api\/v1/, ""))).toEqual(["/booth/lookup"]);
  });

  it("a filled pre-visit asks before it starts again; the restart says so", async () => {
    let first = true;
    const calls = mockApi({
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => (first ? ((first = false), err("previsit_exists", 409)) : err("lookup_expired", 410)),
    });
    render(<BoothApp />);
    await verify();
    await screen.findByText(o.exists);
    await userEvent.click(screen.getByRole("button", { name: o.restart }));
    // The ticket expired meanwhile: back to the number, said plainly.
    expect(await screen.findByRole("alert")).toHaveTextContent(o.expired);
    expect(posts(calls, "/booth/sessions")[1]).toMatchObject({ on_existing: "restart" });
    expect(screen.getByRole("img", { name: /0\/11/ })).toBeInTheDocument();
  });

  it("a completed pre-visit is said with its signed line and only Başa dön (owner decision 168)", async () => {
    const calls = mockApi({ "/booth/lookup": () => json(ONE), "/booth/sessions": () => err("previsit_done", 409) });
    render(<BoothApp />);
    await verify();
    expect(await screen.findByRole("heading", { name: o.completed })).toBeInTheDocument();
    expect(o.completed).toBe("Bu randevu için ön görüşmeniz tamamlandı.");
    expect(screen.queryByRole("button", { name: o.notMine })).toBeNull();
    expect(screen.queryByRole("button", { name: o.restart })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: o.startOver }));
    expect(await screen.findByRole("img", { name: /0\/11/ })).toBeInTheDocument();
    expect(posts(calls, "/booth/sessions")).toHaveLength(1);
  });

  it("a pre-visit left mid-way comes back at its next question (resumed)", async () => {
    const q = await stateFixture("question_2");
    mockApi({
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => json({ session_id: SID, resume_until: "2026-12-26T10:00:00Z", state: q, resumed: true }, 201),
      [`/sessions/${SID}/state`]: () => json(q),
    });
    render(<BoothApp />);
    await verify();
    // The stage greets a session given back ("Kaldığımız yerden devam edelim.") and goes on at its question.
    expect((await screen.findAllByText(/Kaldığımız yerden devam edelim|Bugün kaç miligram aspirin aldınız\?/, undefined, { timeout: 15_000 })).length).toBeGreaterThan(0);
  });

  it.each([
    ["department_unavailable", 422, o.unavailable],
    ["previsit_busy", 409, o.elsewhere],
    ["choice_unknown", 422, o.gone],
  ])("%s is said in plain words", async (code, status, text) => {
    mockApi({ "/booth/lookup": () => json(ONE), "/booth/sessions": () => err(code, status) });
    render(<BoothApp />);
    await verify();
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });
});

describe("site N6: only the languages installed on this server, and Turkish when one fails", () => {
  const TR = { code: "tr", name: "Türkçe", dir: "ltr", reviewed: true };
  const EN = { code: "en", name: "English", dir: "ltr", reviewed: true };

  it("Turkish only on the server: no picker, the session starts in Turkish", async () => {
    const consent = await stateFixture("consent");
    const calls = mockApi({
      "/booth/languages": () => json([TR]),
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => json({ session_id: SID, resume_until: "2026-12-19T12:00:00Z", state: consent, resumed: false }, 201),
      [`/sessions/${SID}/state`]: () => json(consent),
    });
    render(<BoothApp />);
    await screen.findByRole("button", { name: "1" });
    expect(screen.queryByRole("radiogroup", { name: tr.language.label })).toBeNull();
    await verify();
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(1));
    expect(posts(calls, "/booth/sessions")[0]).toMatchObject({ language: "tr" });
  });

  it("an installed language is offered; a start the server refuses goes on in Turkish", async () => {
    const consent = await stateFixture("consent");
    const calls = mockApi({
      "/booth/languages": () => json([TR, EN]),
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": (body) =>
        (body as { language: string }).language === "en"
          ? err("language_unavailable", 422)
          : json({ session_id: SID, resume_until: "2026-12-19T12:00:00Z", state: consent, resumed: false }, 201),
      [`/sessions/${SID}/state`]: () => json(consent),
    });
    render(<BoothApp />);
    const picker = await screen.findByRole("radiogroup", { name: tr.language.label });
    expect(Array.from(picker.querySelectorAll("[role=radio]")).map((b) => b.textContent)).toEqual(["Türkçe", "English"]);
    await userEvent.click(screen.getByRole("radio", { name: "English" }));
    for (const d of "10000000146") await userEvent.click(await screen.findByRole("button", { name: d }));
    await userEvent.click(screen.getByRole("button", { name: en.stage.onboarding.go }));
    await screen.findByText(en.stage.onboarding.found);
    await userEvent.click(screen.getByRole("button", { name: en.stage.onboarding.mine }));
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(2));
    expect(posts(calls, "/booth/sessions").map((b) => (b as { language: string }).language)).toEqual(["en", "tr"]);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith(`/sessions/${SID}/state`))).toBe(true));
    // The fallback line is a draft waiting for sign-off: not shown until it is signed.
    expect(screen.queryByText(en.stage.onboarding.languageFallback)).toBeNull();
  });

  it("the api's own fallback (language_fallback) starts once, in Turkish", async () => {
    const consent = await stateFixture("consent");
    const calls = mockApi({
      "/booth/languages": () => json([TR, EN]),
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => json({ session_id: SID, resume_until: "2026-12-19T12:00:00Z", state: consent, resumed: false, language_fallback: "en" }, 201),
      [`/sessions/${SID}/state`]: () => json(consent),
    });
    render(<BoothApp />);
    await userEvent.click(await screen.findByRole("radio", { name: "English" }));
    for (const d of "10000000146") await userEvent.click(await screen.findByRole("button", { name: d }));
    await userEvent.click(screen.getByRole("button", { name: en.stage.onboarding.go }));
    await screen.findByText(en.stage.onboarding.found);
    await userEvent.click(screen.getByRole("button", { name: en.stage.onboarding.mine }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith(`/sessions/${SID}/state`))).toBe(true));
    expect(posts(calls, "/booth/sessions")).toHaveLength(1);
  });
});

describe("the story read-back", () => {
  const STORY = { session_id: SID, language: "tr", story_sha256: "a".repeat(64), text: "x", decision: null, can_decide: true, sentences: [{ n: 1, text: "Üç gündür başım ağrıyor.", fact_ids: ["onset"] }, { n: 2, text: "Ateşim yok.", fact_ids: ["fever"] }] };
  const NEW = { ...STORY, story_sha256: "b".repeat(64), sentences: [{ n: 1, text: "İki gündür başım ağrıyor.", fact_ids: ["onset"] }, STORY.sentences[1]] };

  it("waits for the story, corrects a sentence, and approves exactly the story on screen", async () => {
    const st = { ...(await stateFixture("question_1")), screen: "story", question: null };
    let reads = 0;
    const calls = mockApi({
      [`/sessions/${SID}/story/decision`]: () => json({ ...st, screen: "done" }),
      [`/sessions/${SID}/story`]: () => (++reads === 1 ? err("story_not_ready", 409) : json(reads === 2 ? STORY : NEW)),
      [`/sessions/${SID}/answers/onset`]: () => json(st),
      [`/sessions/${SID}/state`]: () => json(st),
      "/done": () => json({}),
    });
    const p = Presentation.parse(STAGE);
    render(<SessionRunner booth={podContext(p, SID)} sessionId={SID} />);
    expect(await screen.findByText(STORY.sentences[0]!.text, {}, { timeout: 6000 })).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: tr.stage.story.fix })[0]!);
    await userEvent.type(screen.getByRole("textbox"), "iki gündür");
    await userEvent.click(screen.getByRole("button", { name: tr.stage.story.save }));
    expect(await screen.findByText(NEW.sentences[0]!.text)).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.url).toMatch(/\/answers\/onset$/);
    expect(put.body).toMatchObject({ value: "iki gündür", mode: "typed" });
    await userEvent.click(screen.getByRole("button", { name: tr.stage.story.approve }));
    await waitFor(() => expect(posts(calls, "/story/decision")).toEqual([{ decision: "approved", story_sha256: NEW.story_sha256 }]));
  }, 20_000);
});
