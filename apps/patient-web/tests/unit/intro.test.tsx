import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BoothApp, SessionRunner } from "@/booth/BoothApp";
import { DICTS, LANGS } from "@/i18n";
import { tr } from "@/i18n/tr";
import { INTRO_KEY_PREFIX, introSeen, markIntroSeen } from "@/lib/intro";
import { resetBooth } from "@/lib/reset";
import type { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

function mockApi(state: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
    const key = Object.keys(extra).find((k) => url.endsWith(k));
    const body = key ? extra[key] : state;
    return new Response(JSON.stringify(body), { status: url.endsWith("/booth/sessions") ? 201 : 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

async function renderIntro(language = "tr") {
  const calls = mockApi({ ...(await stateFixture("consent")), language }, { "/tts": { clip_url: "/api/v1/clips/intro.mp3" } });
  const view = render(<SessionRunner booth={booth} sessionId={sid} />);
  return { calls, view };
}

const next = () => userEvent.click(screen.getByRole("button", { name: tr.intro.next }));

afterEach(() => {
  vi.useRealTimers();
});

describe("intro before consent: how the pre-visit talk works", () => {
  it("three steps, then consent", async () => {
    await renderIntro();
    expect(await screen.findByRole("heading", { level: 1, name: /Birlikte kısa bir ön görüşme yapacağız/ })).toBeInTheDocument();
    expect(screen.getByText("Adım 1 / 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.intro.skip })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: tr.intro.back })).toBeNull();
    await next();
    expect(await screen.findByRole("heading", { level: 1, name: tr.intro.s2.title })).toBeInTheDocument();
    expect(screen.getByText("Adım 2 / 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.intro.back })).toBeInTheDocument();
    await next();
    expect(await screen.findByRole("heading", { level: 1, name: tr.intro.s3.title })).toBeInTheDocument();
    expect(screen.getByText("Adım 3 / 3")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: tr.intro.next })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: tr.intro.start }));
    expect(await screen.findByRole("heading", { level: 1, name: /Bilgilendirme ve onay/ })).toBeInTheDocument();
    expect(introSeen(sid)).toBe(true);
  });

  it("Geri goes back one step", async () => {
    await renderIntro();
    await screen.findByText("Adım 1 / 3");
    await next();
    await userEvent.click(screen.getByRole("button", { name: tr.intro.back }));
    expect(await screen.findByText("Adım 1 / 3")).toBeInTheDocument();
  });

  it("'Hemen başla' goes straight to consent", async () => {
    await renderIntro();
    await userEvent.click(await screen.findByRole("button", { name: tr.intro.skip }));
    expect(await screen.findByRole("heading", { level: 1, name: /Bilgilendirme ve onay/ })).toBeInTheDocument();
    expect(introSeen(sid)).toBe(true);
  });

  it("is shown once per session: with the flag set, consent comes first", async () => {
    markIntroSeen(sid);
    expect(window.sessionStorage.getItem(`${INTRO_KEY_PREFIX}${sid}`)).not.toBeNull();
    await renderIntro();
    expect(await screen.findByRole("heading", { level: 1, name: /Bilgilendirme ve onay/ })).toBeInTheDocument();
    expect(screen.queryByText("Adım 1 / 3")).toBeNull();
  });

  it("never past consent: a resumed chat does not show it", async () => {
    mockApi(await stateFixture("question_1"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("region", { name: "Görüşmemiz" })).toBeInTheDocument();
    expect(screen.queryByText(/Adım \d \/ 3/)).toBeNull();
  });

  it("the next patient sees it again: reset clears the flag", async () => {
    mockApi({});
    markIntroSeen(sid);
    await resetBooth();
    expect(introSeen(sid)).toBe(false);
  });

  it("moves focus to the new headline on each step", async () => {
    await renderIntro();
    await screen.findByText("Adım 1 / 3");
    await next();
    const h = await screen.findByRole("heading", { level: 1, name: tr.intro.s2.title });
    await waitFor(() => expect(h).toHaveFocus());
  });

  it("keeps 'Yazıyı büyüt' in reach (no staff-call button); dots are decoration", async () => {
    const { view } = await renderIntro();
    await screen.findByText("Adım 1 / 3");
    expect(screen.queryByRole("button", { name: /görevli/i })).toBeNull();
    expect(screen.getByRole("button", { name: "Yazıyı büyüt" })).toBeInTheDocument();
    const dots = view.container.querySelector(".pw-intro__dots");
    expect(dots).toHaveAttribute("aria-hidden", "true");
    expect(dots?.querySelectorAll(".pw-intro__dot")).toHaveLength(3);
    expect(dots?.querySelector('.pw-intro__dot[data-active="true"]')).not.toBeNull();
  });

  it("never shows the patient's name (shared screen)", async () => {
    mockApi({ ...booth, session_id: null, staff: { display_name: "Görevli" } }, {
      "/booth/sessions": { session_id: sid, resume_until: "2026-12-10T12:00:00Z", state: await stateFixture("consent") },
      "/state": await stateFixture("consent"),
    });
    render(<BoothApp />);
    await screen.findByRole("heading", { name: "Hasta bilgileri" });
    await userEvent.type(screen.getByLabelText("Ad", { exact: true }), "Deniz");
    await userEvent.type(screen.getByLabelText("Soyad"), "Kaya");
    await userEvent.type(screen.getByLabelText("Protokol numarası"), "20261210");
    await userEvent.click(screen.getByRole("button", { name: "Oturumu başlat" }));
    expect(await screen.findByText("Adım 1 / 3")).toBeInTheDocument();
    expect(screen.queryByText(/Deniz|Kaya/)).toBeNull();
  });

  it("'Dinle' asks for speech only when tapped, and reads the step's own words", async () => {
    const { calls } = await renderIntro();
    await screen.findByText("Adım 1 / 3");
    expect(calls.some((c) => c.url.endsWith("/tts"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: tr.intro.listen }));
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/tts"))).toHaveLength(1));
    const body = calls.find((c) => c.url.endsWith("/tts"))!.body as { text_tr: string; language: string };
    expect(body.language).toBe("tr");
    expect(body.text_tr).toContain("Birlikte kısa bir ön görüşme yapacağız");
    expect(body.text_tr).toContain(tr.intro.s1.body);
  });

  it("greets by the hospital clock", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    for (const [iso, greeting, part] of [
      ["2026-12-10T08:00:00+03:00", "Günaydın", "morning"],
      ["2026-12-10T13:00:00+03:00", "İyi günler", "day"],
      ["2026-12-10T19:00:00+03:00", "İyi akşamlar", "evening"],
      ["2026-12-10T23:30:00+03:00", "Hoş geldiniz", "night"],
    ] as const) {
      vi.setSystemTime(new Date(iso));
      const { view } = await renderIntro();
      expect(await screen.findByRole("heading", { level: 1, name: new RegExp(`^${greeting}\\.`) })).toBeInTheDocument();
      expect(view.container.querySelector(".pw-intro")).toHaveAttribute("data-daypart", part);
      view.unmount();
      vi.restoreAllMocks();
    }
  });

  it("Arabic: right-to-left, Arabic greeting and steps", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-10T08:00:00+03:00"));
    await renderIntro("ar");
    const h = await screen.findByRole("heading", { level: 1, name: new RegExp(DICTS.ar.intro.greeting.morning) });
    expect(h).toBeInTheDocument();
    await waitFor(() => expect(document.documentElement.dir).toBe("rtl"));
    expect(screen.getByText(DICTS.ar.intro.step(1, 3))).toBeInTheDocument();
    expect(screen.getByRole("button", { name: DICTS.ar.intro.next })).toBeInTheDocument();
  });
});

describe("intro copy", () => {
  it.each(LANGS)("%s: short, plain, sentence case, no promised duration in minutes", (lang) => {
    const d = DICTS[lang].intro;
    for (const body of [d.s1.body, d.s2.body, d.s3.body]) {
      expect(body.length).toBeLessThanOrEqual(220);
      expect(body).not.toMatch(/\d/);
    }
    const all = [d.s1.title(d.greeting.morning), d.s2.title, d.s3.title, d.next, d.back, d.start, d.skip, d.listen, d.step(1, 3)];
    // No all-caps (scripts without case, like Arabic, pass trivially).
    for (const s of all) if (s.toLocaleLowerCase(lang) !== s.toLocaleUpperCase(lang)) expect(s).not.toBe(s.toLocaleUpperCase(lang));
    expect(d.step(2, 3)).toMatch(/2/);
    expect(d.step(2, 3)).toMatch(/3/);
    // There is no staff-call button (owner decision): the steps never point to one, nor to a place on screen.
    expect(d.s3.body).not.toMatch(/görevli çağır|call staff|استدعاء موظف|позвать сотрудника/i);
    expect(d.s3.body).not.toMatch(/sağ üst|top right|أعلى|справа/i);
  });

  it("Turkish: 'birkaç dakika', no 'İyi geceler' (a goodbye), not a staff group", () => {
    expect(tr.intro.s1.body).toMatch(/birkaç dakika/i);
    expect(JSON.stringify(tr.intro)).not.toMatch(/İyi geceler/);
    expect(tr.intro.greeting).toEqual({ morning: "Günaydın", day: "İyi günler", evening: "İyi akşamlar", night: "Hoş geldiniz" });
    expect(tr.intro.step(1, 3)).toBe("Adım 1 / 3");
    expect(tr.intro.start).toBe("Başlayalım");
    expect(tr.intro.skip).toBe("Hemen başla");
    expect(tr.intro.listen).toBe("Dinle");
  });
});
