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

  it("the appointment screen starts at its top, never at the keypad's scroll (kit 3f.2, tester A F7)", async () => {
    mockApi({ "/booth/lookup": () => json(ONE) });
    render(<BoothApp />);
    for (const d of "10000000146") await userEvent.click(await screen.findByRole("button", { name: d }));
    const page = document.querySelector<HTMLElement>(".stg[data-stage='pip']")!;
    page.scrollTop = 653; // a tall keypad scrolled the page
    await userEvent.click(screen.getByRole("button", { name: o.go }));
    await screen.findByText(o.found);
    expect(document.querySelector<HTMLElement>(".stg[data-stage='pip']")!.scrollTop).toBe(0);
  });

  it("a filled pre-visit asks before it starts again; the restart says so", async () => {
    let first = true;
    const calls = mockApi({
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => (first ? ((first = false), err("previsit_exists", 409)) : err("lookup_expired", 410)),
    });
    render(<BoothApp />);
    await verify();
    // previsit_exists: a pre-visit an admin reopened (a completed one is previsit_done, below): the booth asks
    // before it starts over.
    await screen.findByText(o.exists);
    await userEvent.click(screen.getByRole("button", { name: o.restart }));
    // The ticket expired meanwhile: back to the number, said plainly.
    expect(await screen.findByRole("alert")).toHaveTextContent(o.expired);
    expect(posts(calls, "/booth/sessions")[1]).toMatchObject({ on_existing: "restart" });
    expect(screen.getByRole("img", { name: /0\/11/ })).toBeInTheDocument();
  });

  it("a pre-visit open on another booth (previsit_busy) is offered to go on here, never a dead end (kit 3f.2)", async () => {
    const q = await stateFixture("question_2");
    let first = true;
    const calls = mockApi({
      "/booth/lookup": () => json(ONE),
      "/booth/sessions": () => (first ? ((first = false), err("previsit_busy", 409)) : json({ session_id: SID, resume_until: "2026-12-26T10:00:00Z", state: q, resumed: true }, 201)),
      [`/sessions/${SID}/state`]: () => json(q),
    });
    render(<BoothApp />);
    await verify();
    // Not the calm "contact staff" screen (B-…): the resume line, a continue key and "Benim değil".
    expect((await screen.findAllByText(tr.chat.resume)).length).toBeGreaterThan(0);
    expect(screen.queryByText(tr.boothErrors.halt.body)).toBeNull();
    expect(screen.getByRole("button", { name: o.notMine })).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("sg-resume-here"));
    await waitFor(() => expect(posts(calls, "/booth/sessions")).toHaveLength(2));
    expect(posts(calls, "/booth/sessions")[1]).toMatchObject({ on_existing: "resume" });
    await waitFor(() => expect(calls.some((c) => c.url.endsWith(`/sessions/${SID}/state`))).toBe(true));
  });

  it("previsit_busy again after choosing to go on here: the calm screen (the other booth is in use)", async () => {
    const calls = mockApi({ "/booth/lookup": () => json(ONE), "/booth/sessions": () => json({ error: { code: "previsit_busy", message_tr: "x", retryable: false, reference: "B-W5XG" } }, 409), "/reject": () => new Response(null, { status: 204 }) });
    render(<BoothApp />);
    await verify();
    await userEvent.click(await screen.findByTestId("sg-resume-here"));
    expect(await screen.findByText(tr.boothErrors.halt.body)).toBeInTheDocument();
    expect(screen.getByText(tr.boothErrors.halt.code("B-W5XG"))).toBeInTheDocument();
    expect(posts(calls, "/booth/sessions")).toHaveLength(2);
  });

  it("a completed pre-visit is said with its signed line and only Başa dön (owner decision 168)", async () => {
    const calls = mockApi({ "/booth/lookup": () => json(ONE), "/booth/sessions": () => err("previsit_done", 409) });
    render(<BoothApp />);
    await verify();
    expect(await screen.findByRole("heading", { name: "Bu randevu için ön görüşmeniz tamamlandı." })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: o.notMine })).toBeNull();
    expect(screen.queryByRole("button", { name: o.restart })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Başa dön" }));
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
    // The caption is one copy split into words (read whole): matched as the line's whole text.
    const said = /Kaldığımız yerden devam edelim|Bugün kaç miligram aspirin aldınız\?/;
    expect((await screen.findAllByText((_, el) => !!el?.matches(".sg-line, .sg-pre") && said.test(el.textContent ?? ""), undefined, { timeout: 15_000 })).length).toBeGreaterThan(0);
  }, 20_000);

  it.each([["choice_unknown", 422, o.gone]])("%s is said in plain words", async (code, status, text) => {
    mockApi({ "/booth/lookup": () => json(ONE), "/booth/sessions": () => err(code, status) });
    render(<BoothApp />);
    await verify();
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });
});

/** Owner decision 168: a failure the patient cannot fix is one calm screen with the admin panel's code. */
describe("the calm screen", () => {
  const h = tr.boothErrors.halt;
  const withRef = (code: string, status: number, reference?: string) => json({ error: { code, message_tr: "x", retryable: false, ...(reference ? { reference } : {}) } }, status);

  it.each([
    ["department_unavailable", 422],
    // previsit_busy is offered to go on here first (kit 3f.2); the calm screen only if that is refused too (above).
    ["internal_error", 500],
    ["forbidden", 403],
  ])("the start's %s: the calm lines, the code, one 'Başa dön', and back to the start", async (code, status) => {
    const calls = mockApi({ "/booth/lookup": () => json(ONE), "/booth/sessions": () => withRef(code, status, "B-7K3Q"), "/reject": () => new Response(null, { status: 204 }) });
    render(<BoothApp />);
    await verify();
    await screen.findByRole("heading", { name: h.title });
    expect(screen.getByText(h.body)).toBeInTheDocument();
    expect(screen.getByText(h.code("B-7K3Q"))).toBeInTheDocument();
    const main = document.body.textContent ?? "";
    expect(main).not.toContain(code);
    expect(main).not.toMatch(/\b[45]\d\d\b/);
    await userEvent.click(screen.getByRole("button", { name: h.home }));
    await screen.findByText(o.ask);
    expect(screen.getByRole("img", { name: /0\/11/ })).toBeInTheDocument();
    // The lookup ticket is not left for the next person.
    expect(calls.some((c) => c.method === "POST" && c.url.endsWith(`/booth/lookup/${LOOKUP}/reject`))).toBe(true);
  });

  it("no connection: the booth reports it, shows the code it gets, and returns to the start after 30 s", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let online = false;
      const calls = mockApi({
        "/booth/errors": () => (online ? json({ reference: "B-AB12" }, 201) : Promise.reject(new TypeError("offline")) as never),
        "/booth/lookup": () => Promise.reject(new TypeError("offline")) as never,
      });
      render(<BoothApp />);
      for (const d of "10000000146") await userEvent.click(await screen.findByRole("button", { name: d }));
      await userEvent.click(screen.getByRole("button", { name: o.go }));
      await screen.findByRole("heading", { name: h.title });
      expect(screen.queryByText(/Kod:/)).toBeNull();
      online = true;
      await vi.advanceTimersByTimeAsync(5_000);
      await screen.findByText(h.code("B-AB12"));
      const report = posts(calls, "/booth/errors").at(-1);
      expect(report).toEqual({ error_class: "network", endpoint: "/api/v1/booth/lookup", method: "POST", code: "network", status: 0 });
      expect(JSON.stringify(posts(calls, "/booth/errors"))).not.toContain("10000000146");
      await vi.advanceTimersByTimeAsync(30_000);
      await screen.findByText(o.ask);
    } finally {
      vi.useRealTimers();
    }
  });

  it("too many attempts: the calm screen, no count and no wait", async () => {
    mockApi({ "/booth/lookup": () => withRef("lookup_rate_limited", 429, "B-QMVD") });
    render(<BoothApp />);
    for (const d of "10000000146") await userEvent.click(await screen.findByRole("button", { name: d }));
    await userEvent.click(screen.getByRole("button", { name: o.go }));
    await screen.findByRole("heading", { name: h.title });
    expect(screen.getByText(h.code("B-QMVD"))).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/deneme|saniye|tries/);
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

describe("the calm screen's lines (owner decision 168)", () => {
  it("Turkish is signed; en/ar/ru drafts are held and this kit's signed lines stand in", async () => {
    const { haltLines, completedLine, haltSigned } = await import("@/stage/halt");
    const { DICTS } = await import("@/i18n");
    expect(haltLines(tr, "tr")).toBe(tr.boothErrors.halt);
    expect([tr.boothErrors.halt.title, tr.boothErrors.halt.body, tr.boothErrors.halt.home, tr.boothErrors.halt.code("B-7K3Q")]).toEqual(["Şu anda devam edemiyoruz.", "Lütfen bir görevliye başvurun.", "Başa dön", "Kod: B-7K3Q"]);
    expect(completedLine(tr, "tr")).toBe("Bu randevu için ön görüşmeniz tamamlandı.");
    for (const lang of ["en", "ar", "ru"] as const) {
      const t = DICTS[lang];
      expect(haltSigned("halt.title", lang)).toBe(false);
      const l = haltLines(t, lang);
      expect([l.title, l.body, l.home, l.code("B-7K3Q")]).toEqual([t.common.errorGeneric, t.red.title, t.stage.onboarding.restart, "B-7K3Q"]);
      expect(completedLine(t, lang)).toBe(t.stage.onboarding.exists);
    }
    expect(en.boothErrors.halt.title).toBe("We cannot continue right now.");
  });
});
