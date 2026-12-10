import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import { CONSENTS_KEY } from "@/lib/consents";
import ctx from "../fixtures/context_session.json";
import summary from "../fixtures/summary.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return (await import(`../fixtures/states/${name}.json`)).default as Record<string, unknown>;
}

function mockApi(state: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: init?.body && typeof init.body === "string" ? JSON.parse(init.body) : null });
    const key = Object.keys(extra).find((k) => url.endsWith(k));
    const body = key ? extra[key] : state;
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

const cases: [string, RegExp][] = [
  ["consent", /Bilgilendirme ve onay/],
  ["department", /Bugün hangi bölüme geldiniz/],
  ["narrative", /kendi sözlerinizle/],
  ["confirm", /Anlattıklarınızdan şunları anladık/],
  ["question_1", /kolunuza, çenenize/],
  ["summary", /Doktorunuza iletilecek özet/],
  ["readback", /yüksek sesle okuyun/],
  ["done", /Teşekkür ederiz/],
];

describe("SessionRunner renders by SessionState.screen", () => {
  it.each(cases)("%s", async (name, heading) => {
    mockApi(await stateFixture(name), { "/summary": summary, "/done": { visit_time: null, location_tr: null } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
  });

  it("RED: verbatim script in an alert dialog, no patient controls", async () => {
    const red = await stateFixture("red");
    mockApi(red);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const dlg = await screen.findByRole("alertdialog");
    expect(within(dlg).getByText((red.red as { text_tr: string }).text_tr)).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("button", { name: "Yoruldum, bitir" })).toBeNull();
  });

  it("hides the Sesli ⇄ Yazılı switch without voice consent and shows it with it", async () => {
    mockApi(await stateFixture("question_1"));
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("radiogroup", { name: "Yanıt şekli" })).toBeNull();
    unmount();
    window.sessionStorage.setItem(CONSENTS_KEY, JSON.stringify(["health_data_processing", "voice_recording"]));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("radiogroup", { name: "Yanıt şekli" })).toBeInTheDocument();
  });

  it("question: Atla only when allow_skip; every answer is a POST", async () => {
    const q1 = await stateFixture("question_1");
    const calls = mockApi(q1);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /kolunuza/ });
    expect(screen.queryByRole("button", { name: "Atla" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Bilmiyorum" }));
    const post = calls.find((c) => c.url.endsWith("/answers"));
    expect(post?.body).toMatchObject({ item_id: "cp_radiation_arm", value: "unknown", mode: "typed", skipped: false });
  });

  it("consent: health data processing is required; nothing is pre-checked", async () => {
    const calls = mockApi(await stateFixture("consent"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const go = await screen.findByRole("button", { name: "Devam et" });
    expect(go).toBeDisabled();
    for (const cb of screen.getAllByRole("checkbox")) expect(cb).not.toBeChecked();
    expect(screen.queryByText(/bilimsel araştırma/)).toBeNull(); // research flag off
    await userEvent.click(screen.getByRole("checkbox", { name: /Sağlık bilgilerimin/ }));
    await userEvent.click(screen.getByRole("checkbox", { name: /Sesli yanıt vermek/ }));
    await userEvent.click(go);
    expect(calls.find((c) => c.url.endsWith("/consent"))?.body).toEqual({
      terms_version: "kvkk-aydinlatma-v1",
      scopes: ["health_data_processing", "voice_recording"],
      text_sha256: {
        health_data_processing: expect.stringMatching(/^[0-9a-f]{64}$/),
        voice_recording: expect.stringMatching(/^[0-9a-f]{64}$/),
      },
    });
  });

  it("shows a retryable error when the state cannot be loaded", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Bağlantı kurulamadı");
    expect(screen.getByRole("button", { name: "Tekrar deneyin" })).toBeInTheDocument();
  });
});

describe("live-call layout", () => {
  it("question: the chosen answer confirms, then the answered pair joins the history", async () => {
    const q1 = await stateFixture("question_1");
    const q2 = await stateFixture("question_2");
    let answered = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).endsWith("/answers")) answered = true;
      return new Response(JSON.stringify(answered ? q2 : q1), { status: 200, headers: { "content-type": "application/json" } });
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("complementary", { name: "Önvizit asistanı" })).toBeInTheDocument();
    const no = await screen.findByRole("button", { name: "Hayır" });
    await userEvent.click(no);
    expect(no).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByRole("heading", { level: 1, name: /aspirin/ })).toBeInTheDocument();
    const history = screen.getByRole("list", { name: "Önceki sorular" });
    expect(within(history).getByText(/kolunuza/)).toBeInTheDocument();
    expect(within(history).getByText("Hayır")).toBeInTheDocument();
  });

  it("summary has no call bar; the narrative has one", async () => {
    mockApi(await stateFixture("narrative"));
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("complementary", { name: "Önvizit asistanı" })).toBeInTheDocument();
    unmount();
    mockApi(await stateFixture("summary"), { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /Doktorunuza/ });
    expect(screen.queryByRole("complementary", { name: "Önvizit asistanı" })).toBeNull();
  });
});
