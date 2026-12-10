import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import { CONSENTS_KEY } from "@/lib/consents";
import { tr } from "@/i18n/tr";
import { consentText, researchText } from "@/lib/consentText";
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
  ["summary", /Ön görüşme özetiniz/],
  ["readback", /okuyup kontrol edin/],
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
    await screen.findByRole("heading", { level: 1, name: /Ön görüşme özetiniz/ });
    expect(screen.queryByRole("complementary", { name: "Önvizit asistanı" })).toBeNull();
  });
});

describe("the summary goes nowhere: it is only shown to the patient", () => {
  it("no booth copy says the summary is sent to a doctor or another system", () => {
    const all = JSON.stringify(tr);
    expect(all).not.toMatch(/doktorunuza ilet|doktorunuz özetinizi|hekime ilet|özetiniz.*iletil/i);
    expect(all).not.toMatch(/İmzala ve gönder/);
  });

  it("consent texts match what is done with the data", () => {
    expect(consentText("health_data_processing")).toMatch(/size gösterilir/);
    expect(consentText("health_data_processing")).toMatch(/başka bir sisteme gönderilmez/);
    expect(consentText("ai_processing_cross_border")).toMatch(/yurt dışında/);
    expect(consentText("voice_recording")).toMatch(/geçici/);
    expect(consentText("voice_recording")).toMatch(/oturum bitince silinir/);
    const research = researchText();
    expect(research).toMatch(/yapay bir sese/);
    expect(research).toMatch(/kimliğinizle ilişkilendirilmez/i);
    expect(research).toMatch(/kod/);
    expect(research).toMatch(/bakımınızı etkilemez/);
  });

  it("research: posts consent with the text hash, never a recording id", async () => {
    const st = await stateFixture("done");
    const research = { ...st, screen: "research" };
    const calls = mockApi(research, { "/research": { withdrawal_code: "ABCD-EFGH-IJKL" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: tr.research.title });
    const join = screen.getByRole("button", { name: tr.research.join });
    expect(join).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: tr.research.consent })).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: tr.research.consent }));
    await userEvent.click(join);
    expect(await screen.findByText("ABCD-EFGH-IJKL")).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/research"))?.body).toEqual({
      consent: true,
      terms_version: "kvkk-aydinlatma-v1",
      text_sha256: expect.stringMatching(/^[0-9a-f]{64}$/),
    });
  });

  it("research: declining posts consent=false only", async () => {
    const st = await stateFixture("done");
    const calls = mockApi({ ...st, screen: "research" }, { "/research": { withdrawal_code: null } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("button", { name: tr.research.decline }));
    expect(calls.find((c) => c.url.endsWith("/research"))?.body).toEqual({ consent: false });
  });

  it("done: shows the summary read-only, loaded before /done closes the session", async () => {
    const calls = mockApi(await stateFixture("done"), { "/summary": summary, "/done": { visit_time: null, location_tr: null } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /Teşekkür/ });
    const doc = await screen.findByRole("region", { name: tr.done.summaryTitle });
    expect(within(doc).getByText("Göğüs ağrısı")).toBeInTheDocument();
    expect(within(doc).getByText("Var, 2 gündür")).toBeInTheDocument();
    expect(within(doc).queryByRole("button")).toBeNull(); // read-only
    const order = calls.map((c) => c.url).filter((u) => u.endsWith("/summary") || u.endsWith("/done"));
    expect(order).toEqual([`/api/v1/sessions/${sid}/summary`, `/api/v1/sessions/${sid}/done`]);
    expect(document.body.textContent).not.toMatch(/doktorunuz/i);
  });
});
