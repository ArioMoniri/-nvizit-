import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import type { BoothContext } from "@/lib/schemas";
import { CONSENTS_KEY } from "@/lib/consents";
import { markIntroSeen } from "@/lib/intro";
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
  ["summary", /Ön görüşme özetiniz/],
  ["readback", /okuyup kontrol edin/],
  ["done", /Teşekkür ederiz/],
];

describe("SessionRunner renders by SessionState.screen", () => {
  it.each(cases)("%s", async (name, heading) => {
    markIntroSeen(sid); // the intro before consent has its own tests (intro.test.tsx)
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

  it("RED: the staff handoff (Turkish, staff-only) shows the told facts marked unverified", async () => {
    const red = await stateFixture("red");
    const told = "Hasta anlattı (doğrulanmadı): aspirin, ağrı kesici, metformin";
    const entry = (item_id: string, label_tr: string, value_tr: string, status = "told_unconfirmed") => ({ item_id, label_tr, value_tr, status });
    mockApi({
      ...red,
      red: {
        ...(red.red as object),
        staff_handoff: {
          level: "RED",
          trigger: { rule_id: "r_blood_vomit_stool", items: [entry("blood_vomit_stool", "Kusmukta veya dışkıda kan", "Evet", "answered")] },
          complaint: entry("chief_complaint", "Ana şikâyet", "Hasta anlattı (doğrulanmadı): dışkım kömür gibi"),
          medicines: [entry("medicine_list", "İlaçlarınız", told)],
          age: entry("age_years", "Yaş", "Hasta anlattı (doğrulanmadı): 74 yıl"),
          sex: null,
          told: [entry("medicine_list", "İlaçlarınız", told), entry("diabetes", "Şeker hastalığı", "Hasta anlattı (doğrulanmadı): Evet")],
          narrative_alert: [{ item_id: "blood_vomit_stool", label_tr: "Kusmukta veya dışkıda kan" }],
          story_red_flags: [
            { item_id: "blood_vomit_stool", label_tr: "Kusmukta veya dışkıda kan" },
            { item_id: "sudden_speech_difficulty", label_tr: "Ani konuşma bozukluğu", said_tr: "bu sabah konuşamadım. 15 dakika sürdü" },
          ],
          conflicts: [{ item_id: "sudden_one_side_weakness", label_tr: "Ani tek taraflı güçsüzlük", said: "alert", answer_tr: "Hayır", text_tr: "Hikâyede anlattı, soruya \"Hayır\" dedi: kontrol edin" }],
          concerns: [{ label_tr: "Hastanın endişesi", text_tr: "bu tümör mü?" }],
        },
      },
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const dlg = await screen.findByRole("alertdialog");
    const staff = within(dlg).getByRole("region", { name: tr.staff.handoffTitle });
    expect(staff).toHaveAttribute("lang", "tr");
    expect(within(staff).getByText(tr.staff.handoffUnverified)).toBeInTheDocument();
    expect(within(staff).getAllByText(told, { exact: false }).length).toBeGreaterThan(0);
    expect(within(staff).getByText(/Kusmukta veya dışkıda kan: Evet/)).toBeInTheDocument();
    expect(within(staff).getByText(/Şeker hastalığı/)).toBeInTheDocument();
    expect(within(staff).getByText(/Ani tek taraflı güçsüzlük/)).toBeInTheDocument();
    // Sim review r8 F2/F19: every story red flag is its own row (no duplicate), with the told time words.
    expect(within(staff).getAllByText(/^Kusmukta veya dışkıda kan$/)).toHaveLength(1);
    expect(within(staff).getByText(/Ani konuşma bozukluğu: “bu sabah konuşamadım\. 15 dakika sürdü”/)).toBeInTheDocument();
    // A stated fear (sim review r3 m4): staff only, under its own label.
    expect(within(staff).getByText(tr.staff.handoffConcerns)).toBeInTheDocument();
    expect(within(staff).getByText("bu tümör mü?")).toBeInTheDocument();
  });

  it("RED from dahiliye/gastroenteroloji: the signed staff prompt (revision 8, A14) is shown to staff", async () => {
    const red = await stateFixture("red");
    const prompt = "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun";
    mockApi({
      ...red,
      red: {
        ...(red.red as object),
        staff_handoff: {
          level: "RED",
          trigger: null,
          complaint: null,
          medicines: [],
          age: null,
          sex: null,
          told: [],
          narrative_alert: [],
          conflicts: [],
          prompts: [{ code: "orthostatic", text_tr: prompt }],
        },
      },
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const dlg = await screen.findByRole("alertdialog");
    const staff = within(dlg).getByRole("region", { name: tr.staff.handoffTitle });
    expect(within(staff).getByText(prompt)).toBeInTheDocument();
    // Staff only: the patient's script does not carry it.
    expect(within(dlg).getAllByText(prompt)).toHaveLength(1);
  });

  it("RED without a handoff (older api): no staff handoff block", async () => {
    mockApi(await stateFixture("red"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const dlg = await screen.findByRole("alertdialog");
    expect(within(dlg).queryByRole("region", { name: tr.staff.handoffTitle })).toBeNull();
  });

  it("offers the microphone only with voice consent; typing always works", async () => {
    mockApi(await stateFixture("question_1"));
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("textbox", { name: "Mesajınız" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Konuşarak cevap ver" })).toBeNull();
    expect(screen.queryByRole("radiogroup", { name: "Yanıt şekli" })).toBeNull();
    unmount();
    window.sessionStorage.setItem(CONSENTS_KEY, JSON.stringify(["health_data_processing", "voice_recording"]));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("button", { name: "Konuşarak cevap ver" })).toBeInTheDocument();
  });

  it("consent: health data processing is required; nothing is pre-checked", async () => {
    markIntroSeen(sid);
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

  it("consent: the research tick reaches the api as a wish (research_interest), never as a scope", async () => {
    // Live bug: the tick was dropped, so the engine never routed to the research screen after signing.
    markIntroSeen(sid);
    const calls = mockApi(await stateFixture("consent"));
    const on = { ...booth, features: { research_enabled: true } };
    render(<SessionRunner booth={on} sessionId={sid} />);
    const go = await screen.findByRole("button", { name: "Devam et" });
    const tick = screen.getByRole("checkbox", { name: /bilimsel araştırmada/ });
    expect(tick).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: /Sağlık bilgilerimin/ }));
    await userEvent.click(tick);
    await userEvent.click(go);
    expect(calls.find((c) => c.url.endsWith("/consent"))?.body).toEqual({
      terms_version: "kvkk-aydinlatma-v1",
      scopes: ["health_data_processing"],
      text_sha256: { health_data_processing: expect.stringMatching(/^[0-9a-f]{64}$/) },
      research_interest: true,
    });
  });

  it("shows a retryable error when the state cannot be loaded", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Bağlantı koptu");
    expect(screen.getByRole("button", { name: "Tekrar deneyin" })).toBeInTheDocument();
  });
});

describe("one conversation page", () => {
  it("department, narrative, facts and questions are one chat; the summary is its own page", async () => {
    for (const name of ["department", "narrative", "confirm", "question_1"]) {
      mockApi(await stateFixture(name));
      const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
      expect(await screen.findByRole("region", { name: "Görüşmemiz" })).toBeInTheDocument();
      unmount();
    }
    mockApi(await stateFixture("summary"), { "/summary": summary });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: /Ön görüşme özetiniz/ });
    expect(screen.queryByRole("region", { name: "Görüşmemiz" })).toBeNull();
    expect(screen.getByRole("button", { name: "Görevli çağır" })).toBeInTheDocument();
  });
});

describe("the cloud summary goes to no other system: the patient and staff see it in Önvizit", () => {
  it("no booth copy says the summary is sent to a doctor or another system", () => {
    // The stage view's finish rows are the on-prem exception (owner decisions 76, 80: the pre-visit row is
    // written for the doctor, and the owner signed "Anlattıklarınız doktorunuza iletildi."); the stage
    // view is never shown in the cloud product, which keeps the chat view. So are the on-prem legal texts
    // (`legal.onprem`, tests/unit/legal.test.tsx): the cloud shows `legal.cloud` only.
    const { stage, legal, ...rest } = tr;
    const all = JSON.stringify({ ...rest, legal: { cloud: legal.cloud } });
    expect(all).not.toMatch(/doktorunuza ilet|doktorunuz özetinizi|hekime ilet|özetiniz.*iletil/i);
    expect(stage.done.sent).toBe("Anlattıklarınız doktorunuza iletildi.");
    expect(all).not.toMatch(/İmzala ve gönder/);
  });

  it("consent texts match what is done with the data", () => {
    // Cloud: stored in Önvizit, shown to the patient and to staff, no other system; the model and speech abroad.
    expect(consentText("health_data_processing", "cloud")).toMatch(/size ve hastanenin görevlilerine gösterilir/);
    expect(consentText("health_data_processing", "cloud")).toMatch(/başka bir sisteme gönderilmez/);
    expect(consentText("ai_processing_cross_border", "cloud")).toMatch(/yurt dışında/);
    expect(consentText("voice_recording", "cloud")).toMatch(/24 saat içinde silinir/);
    // On-prem: on the hospital's servers, passed on to the doctor, nothing abroad (tests/unit/legal.test.ts).
    expect(consentText("health_data_processing", "onprem")).toMatch(/doktorunuza iletilir/);
    expect(consentText("ai_processing_cross_border", "onprem")).toMatch(/hastanenin kendi sunucusunda çalışır/);
    expect(consentText("ai_processing_cross_border", "onprem")).not.toMatch(/yurt dış/);
    expect(researchText("onprem")).toMatch(/kendi sesinizle/);
    const research = researchText("cloud");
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
    expect(screen.getByRole("checkbox", { name: tr.legal.cloud.research.consent })).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: tr.legal.cloud.research.consent }));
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
