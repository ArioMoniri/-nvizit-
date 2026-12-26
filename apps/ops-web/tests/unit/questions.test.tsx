import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TABS } from "@/components/Shell";
import { resetAdminApi } from "@/lib/adminApi";
import { conditionTr, fieldTr, mediaUrl, reasonTr, type FailedLines, type Job, type QuestionDetail, type Quote, type TextEntry } from "@/lib/catalogue";
import { roleLabel } from "@/lib/labels";
import { QuestionsScreen } from "@/screens/Questions";

/** Every wording here is made up for the test; hashes are placeholders. No patient data is involved. */
const SIGNED = "a".repeat(64);
const DRAFT_SHA = "d".repeat(64);
const CLIP = "c".repeat(64);
const TOKEN = "onay-kodu-".padEnd(43, "x");

const text = (over: Partial<TextEntry> = {}): TextEntry => ({
  key: "item:onset:text",
  field: "text",
  part: "",
  signed_text: "Şikâyetiniz ne zaman başladı?",
  signed_sha256: SIGNED,
  text: "Şikâyetiniz ne zaman başladı?",
  text_sha256: SIGNED,
  state: "signed",
  draft: null,
  signoff: null,
  voice: { state: "ready", clip_sha256: CLIP, source: "shipped", speaker: "viva", provider: "cloud", fingerprint: "008b12e1", duration_ms: null, rendered_at: null },
  video: { state: "plate", clip_sha256: CLIP, plate: "speaking.neutral", eligible: true },
  ...over,
});

const detail = (texts: TextEntry[], live = { enabled: false, allowed: true, recent: [] as string[], records_available: false }): QuestionDetail => ({
  department: "kardiyoloji",
  language: "tr",
  languages: ["tr", "en"],
  item: { item_id: "onset", label: "Başlangıç", kind: "single_choice", tier: "T0", section: "complaint", module: null, red_flag: false, options: ["today", "week"] },
  texts,
  followups: {
    signed: [{ trigger_id: "onset_recent", when: { item: "onset", eq: "today" }, modules: ["acute"], items: [{ item_id: "acute_pain", label: "Ani ağrı", text: "Ağrı birden mi başladı?", red_flag: false }] }],
    live,
  },
});

const quote = (over: Partial<Quote> = {}): Quote => ({
  kind: "voice",
  provider: "on_prem",
  paid: false,
  item_count: 1,
  characters: 29,
  credits: null,
  cap: null,
  within_cap: true,
  confirm_token: TOKEN,
  expires_at: "2026-12-19T10:10:00Z",
  ...over,
});

const job: Job = {
  id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d",
  kind: "voice",
  provider: "cloud",
  paid: true,
  status: "done",
  failure_reason: null,
  item_count: 2,
  done_count: 1,
  failed_count: 1,
  characters: 58,
  created_at: "2026-12-19T09:00:00Z",
  items: [
    { department: "kardiyoloji", language: "tr", key: "item:onset:text", clip_sha256: CLIP, status: "done", reason: null },
    { department: "kardiyoloji", language: "tr", key: "item:severity:text", clip_sha256: CLIP, status: "failed", reason: "quota" },
  ],
};

type Call = { method: string; path: string; query: URLSearchParams; body: unknown; csrf: string | null };
type World = { roles: string[]; texts: TextEntry[]; quote: Quote | { error: string }; jobs: Job[]; session: boolean; red?: boolean; failed?: FailedLines; media?: "pod" | "cloud" };
let calls: Call[] = [];

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const refused = (code: string, status: number) => json({ error: { code, message_tr: `ret: ${code}`, retryable: false } }, status);

function serve(over: Partial<World> = {}) {
  const world: World = { roles: ["content_author"], texts: [text()], quote: quote(), jobs: [], session: true, ...over };
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, "https://admin.test");
      const method = init.method ?? "GET";
      const path = url.pathname.replace("/admin/v1/", "");
      const headers = new Headers(init.headers);
      calls.push({ method, path, query: url.searchParams, body: init.body ? JSON.parse(String(init.body)) : undefined, csrf: headers.get("X-CSRF") });
      if (path === "auth/session") return world.session ? json({ roles: world.roles, csrf_token: "csrf-1" }) : refused("not_found", 404);
      if (path === "catalogue/departments") {
        return json({
          departments: [
            { code: "kardiyoloji", name: "Kardiyoloji", questions: 2, drafts_pending: 1, overlays: 0 },
            { code: "noroloji", name: "Nöroloji", questions: 5, drafts_pending: 0, overlays: 2 },
          ],
          languages: ["tr", "en"],
          filters: ["stale_media", "drafts_pending", "no_video", "no_voice", "red_flag"],
        });
      }
      if (path === "catalogue/media/providers") {
        const cap = { limit: 5000, used: 0, remaining: 5000 };
        return json({
          reachable: true,
          // The pod renders on its own speech and video servers (on-site P0: nothing is bought); "cloud" is the
          // install whose choice still names a paid provider: the panel offers it nothing.
          ...(world.media === "cloud"
            ? {
                voice: { choice: "auto", selected: "cloud", cloud: { connected: true }, on_prem: { configured: true }, cap },
                video: { choice: "auto", selected: "voice_only", cloud: { connected: false, needs_vendor_details: true }, on_prem: { configured: false }, cap },
              }
            : {
                voice: { choice: "on_prem", selected: "on_prem", cloud: { connected: false }, on_prem: { configured: true }, cap },
                video: { choice: "on_prem", selected: "on_prem", cloud: { connected: false, needs_vendor_details: true }, on_prem: { configured: true }, cap },
              }),
        });
      }
      if (path === "catalogue/media/jobs") return json({ jobs: world.jobs });
      if (path === "catalogue/media/failed" && world.failed) return json(world.failed);
      if (path === "catalogue/media/quote") return "error" in world.quote ? refused(world.quote.error, 409) : json(world.quote);
      if (path === "catalogue/media/regenerate") return json({ ...job, status: "queued" }, 202);
      if (/^catalogue\/departments\/[a-z_]+\/questions$/.test(path)) {
        const code = path.split("/")[2]!;
        return json({
          department: { code, name: code === "noroloji" ? "Nöroloji" : "Kardiyoloji", pack_hash: SIGNED },
          language: url.searchParams.get("language") ?? "tr",
          languages: ["tr", "en"],
          counts: { all: 2, drafts_pending: 1, stale_media: 1, no_video: 2, no_voice: 0, red_flag: 0 },
          items: [
            { item_id: "onset", label: "Başlangıç", kind: "single_choice", tier: "T0", section: "complaint", module: null, red_flag: false, text: "Şikâyetiniz ne zaman başladı?", texts: 3, overlays: 0, drafts_pending: 1, stale_media: 0, voice: "ready", video: "plate", followups: 1, live_followups: true },
            { item_id: "severity", label: "Şiddet", kind: "scale", tier: "T0", section: "complaint", module: null, red_flag: false, text: "Şikâyetiniz ne kadar şiddetli?", texts: 1, overlays: 1, drafts_pending: 0, stale_media: 1, voice: "stale", video: "plate", followups: 0, live_followups: false },
          ],
        });
      }
      if (/^catalogue\/departments\/[a-z_]+\/questions\/[a-z_]+$/.test(path)) {
        const found = detail(world.texts);
        return json({ ...found, item: { ...found.item, red_flag: Boolean(world.red) } });
      }
      if (method !== "GET") return json({ id: "draft-1", status: "ok" });
      return refused("not_found", 404);
    }),
  );
}

const sent = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === `catalogue/${path}`);
const openQuestion = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Aç: Başlangıç" }, { timeout: 10_000 }));
  return screen.findByRole("dialog");
};
/** Owner decision 150: department-wide and bulk actions sit in the "Toplu işlem" menu. */
const bulk = async (name: RegExp) => {
  fireEvent.click(await screen.findByRole("button", { name: "Toplu işlem" }));
  fireEvent.click(within(screen.getByRole("menu", { name: "Toplu işlem" })).getByRole("menuitem", { name }));
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  resetAdminApi();
  // A tab or view chosen in one test is in the address; the next starts on the plain page.
  window.history.replaceState(null, "", "/");
});

describe("Sorular screen", () => {
  it("is in the navigation and the clinical approver role has a name", () => {
    expect(TABS.find((t) => t.id === "sorular")?.href).toBe("/sorular");
    expect(roleLabel("clinical_approver")).toBe("Klinik onaylayıcı");
  });

  it("says so when the installation has no question catalogue, and asks nothing else", async () => {
    serve({ session: false });
    render(<QuestionsScreen />);
    expect(await screen.findByText("Soru kataloğu bu kurulumda açık değil")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Sorular" })).toBeTruthy();
    expect(calls.map((c) => c.path)).toEqual(["auth/session"]);
  });

  it("lists departments and the questions of the first one, with their text, voice and video state", async () => {
    serve();
    render(<QuestionsScreen />);
    const table = await screen.findByRole("table", { name: "Sorular" });
    expect(within(screen.getByRole("navigation", { name: "Bölümler" })).getByRole("button", { name: /^Kardiyoloji\s*2\s*soru, 1 taslak$/ })).toBeTruthy();
    expect(within(table).getByText("Şikâyetiniz ne zaman başladı?")).toBeTruthy();
    const [, first, second] = within(table).getAllByRole("row");
    expect(first!.textContent).toMatch(/1 taslak bekliyor/);
    expect(second!.textContent).toMatch(/onaylı değişiklik/);
    expect(within(table).getByText("Eski")).toBeTruthy();
    expect(within(table).getByText("Hazır")).toBeTruthy();
    expect(within(table).getAllByText("Genel görüntü")).toHaveLength(2);
    expect(within(table).getAllByRole("row")[2]!.textContent).toMatch(/0 · canlı kapalı/);
    expect(screen.getByLabelText("Sağlayıcı durumu").textContent).toMatch(/Ses: Kurum içi uç nokta · Video: Kurum içi uç nokta/);
    expect(screen.getByLabelText("Sağlayıcı durumu").textContent).toMatch(/Bulut üretimi bu kurulumda kapalıdır/);
    expect(document.body.textContent).toMatch(/klinik onaya kadar taslaktır ve hastaya gösterilmez/);
    // The filter segments carry the API's counts; no selection, no selection bar.
    expect(screen.getByRole("radio", { name: /^İmzasız değişiklik\s*1$/ })).toBeTruthy();
    for (const name of ["Tümü", "Sesi eksik", "Kırmızı bayraklı", "Videosu yok"]) expect(screen.getByRole("radio", { name: new RegExp(`^${name}`) })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Seçim" })).toBeNull();
    expect(screen.getByText("1–2 / 2")).toBeTruthy();
  });

  it("searches, filters, changes language and department through the API", async () => {
    serve();
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    fireEvent.change(screen.getByRole("searchbox", { name: "Ara" }), { target: { value: " göğüs " } });
    fireEvent.submit(screen.getByRole("search", { name: "Bu bölümde ara" }));
    await waitFor(() => expect(calls.some((c) => c.query.get("q") === "göğüs")).toBe(true));
    fireEvent.click(screen.getByRole("radio", { name: /^Kırmızı bayraklı/ }));
    await waitFor(() => expect(calls.some((c) => c.query.get("only") === "red_flag")).toBe(true));
    fireEvent.click(screen.getByRole("radio", { name: /^Sesi eksik/ }));
    await waitFor(() => expect(calls.some((c) => c.query.get("only") === "no_voice")).toBe(true));
    fireEvent.change(screen.getByRole("combobox", { name: "Dil" }), { target: { value: "en" } });
    await waitFor(() => expect(calls.some((c) => c.query.get("language") === "en")).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: /Nöroloji/ }));
    await waitFor(() => expect(calls.some((c) => c.path === "catalogue/departments/noroloji/questions")).toBe(true));
  });

  it("an author saves a draft against the signed text they were shown, and cannot approve", async () => {
    serve();
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    const editor = await within(drawer).findByRole("textbox", { name: /Soru metni/ });
    expect((editor as HTMLTextAreaElement).value).toBe("Şikâyetiniz ne zaman başladı?");
    const save = within(drawer).getAllByRole("button", { name: "Taslağı kaydet" })[0]!;
    expect((save as HTMLButtonElement).disabled).toBe(true); // nothing changed yet
    fireEvent.change(editor, { target: { value: "Şikâyetiniz ilk ne zaman başladı?" } });
    fireEvent.click(save);
    await waitFor(() => expect(sent("PUT", "drafts")).toHaveLength(1));
    const call = sent("PUT", "drafts")[0]!;
    expect(call.body).toEqual({ department: "kardiyoloji", language: "tr", key: "item:onset:text", text: "Şikâyetiniz ilk ne zaman başladı?", base_sha256: SIGNED });
    expect(call.csrf).toBe("csrf-1");
    expect(await screen.findByRole("status")).toBeTruthy();
    expect(within(drawer).queryByRole("button", { name: "Taslağı onayla" })).toBeNull();
    expect(within(drawer).queryByRole("button", { name: "İmzalı metne dön" })).toBeNull();
    expect(drawer.textContent).toMatch(/yalnızca metin düzenlenir/);
  });

  it("a clinical approver approves exactly the draft they read, and rolls an overlay back", async () => {
    const draft = { id: "draft-9", text: "Şikâyetiniz ilk ne zaman başladı?", text_sha256: DRAFT_SHA, author_role: "content_author", updated_at: "2026-12-19T09:00:00Z", stale: false };
    const overlay = text({ key: "item:onset:help", field: "help", state: "overlay", text: "Yaklaşık bir zaman yeterli.", signed_text: "Tahmini söyleyin.", signoff: { action: "approve", approver_role: "clinical_approver", author_role: "content_author", decided_at: "2026-12-19T08:00:00Z" } });
    serve({ roles: ["clinical_approver"], texts: [text({ draft }), overlay] });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    expect((await within(drawer).findByText("Taslak: hastaya gösterilmez")).closest("p")?.textContent).toMatch(/İçerik yazarı/);
    expect(((await within(drawer).findByRole("textbox", { name: /Soru metni/ })) as HTMLTextAreaElement).readOnly).toBe(true);
    expect(within(drawer).queryByRole("button", { name: "Taslağı kaydet" })).toBeNull();
    fireEvent.click(within(drawer).getByRole("button", { name: "Taslağı onayla" }));
    // The sign step: the diff, the role, the time and the hash recorded; nothing is sent until it is signed.
    const step = within(drawer).getByRole("group", { name: /İmza adımı/ });
    expect(step.textContent).toContain(DRAFT_SHA);
    expect(step.textContent).toContain("Klinik onaylayıcı");
    expect(sent("POST", "drafts/draft-9/approve")).toHaveLength(0);
    const sign = within(step).getByRole("button", { name: "İmzala" }) as HTMLButtonElement;
    expect(sign.disabled).toBe(true);
    fireEvent.click(within(step).getByRole("checkbox", { name: /Farkı okudum/ }));
    fireEvent.click(sign);
    await waitFor(() => expect(sent("POST", "drafts/draft-9/approve")).toHaveLength(1));
    expect(sent("POST", "drafts/draft-9/approve")[0]!.body).toEqual({ text_sha256: DRAFT_SHA });
    fireEvent.click(await within(drawer).findByRole("button", { name: "İmzalı metne dön" }));
    await waitFor(() => expect(sent("POST", "rollback")).toHaveLength(1));
    expect(sent("POST", "rollback")[0]!.body).toEqual({ department: "kardiyoloji", language: "tr", key: "item:onset:help" });
    expect(drawer.textContent).toMatch(/İmzalı metin: “?Tahmini söyleyin\./);
  });

  it("a red-flag wording is signed only with its warning acknowledged", async () => {
    const draft = { id: "draft-7", text: "Son günlerde hiç bayıldınız mı?", text_sha256: DRAFT_SHA, author_role: "content_author", updated_at: "2026-12-19T09:00:00Z", stale: false };
    serve({ roles: ["clinical_approver"], texts: [text({ draft })], red: true });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    fireEvent.click(await within(drawer).findByRole("button", { name: "Taslağı onayla" }));
    const step = within(drawer).getByRole("group", { name: /İmza adımı/ });
    expect(within(step).getByRole("note").textContent).toMatch(/kırmızı bayrak sorusu/);
    fireEvent.click(within(step).getByRole("checkbox", { name: /Farkı okudum/ }));
    const sign = within(step).getByRole("button", { name: "İmzala" }) as HTMLButtonElement;
    expect(sign.disabled).toBe(true);
    fireEvent.click(within(step).getByRole("checkbox", { name: /Kırmızı bayrak uyarısını okudum/ }));
    fireEvent.click(sign);
    await waitFor(() => expect(sent("POST", "drafts/draft-7/approve")).toHaveLength(1));
    expect(sent("POST", "drafts/draft-7/approve")[0]!.body).toEqual({ text_sha256: DRAFT_SHA, red_flag_acknowledged: true });
  });

  it("a stale draft cannot be approved and can be discarded", async () => {
    const draft = { id: "draft-3", text: "Yeni metin?", text_sha256: DRAFT_SHA, author_role: "content_author", updated_at: "2026-12-19T09:00:00Z", stale: true };
    serve({ roles: ["clinical_approver"], texts: [text({ draft })] });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    expect(((await within(drawer).findByRole("button", { name: "Taslağı onayla" })) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(within(drawer).getByRole("button", { name: "Taslağı sil" }));
    await waitFor(() => expect(sent("DELETE", "drafts/draft-3")).toHaveLength(1));
  });

  it("plays the clip of a ready wording and names the plate when there is no lip-synced video", async () => {
    const option = text({ key: "item:onset:option:today", field: "option", part: "today", text: "Bugün", signed_text: "Bugün", voice: { state: "missing", clip_sha256: SIGNED }, video: { state: "plate", clip_sha256: SIGNED, plate: "speaking.neutral", eligible: false } });
    const synced = text({ key: "clarify:onset", field: "clarify", voice: { state: "stale", clip_sha256: DRAFT_SHA }, video: { state: "lip_sync", clip_sha256: DRAFT_SHA, provider: "on_prem", duration_ms: 2300 } });
    serve({ texts: [text(), option, synced] });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    const audio = await within(drawer).findByLabelText("Ses kaydı: Soru metni");
    expect(audio.getAttribute("src")).toBe(mediaUrl("voice", CLIP));
    expect(drawer.textContent).toMatch(/Konuşan: Viva · kurulumla gelen kayıt · 008b12e1/);
    expect(drawer.textContent).toMatch(/Kullanılan genel görüntü: speaking\.neutral/);
    expect(within(drawer).getByLabelText("Video: Yeniden sorma metni").getAttribute("src")).toBe(mediaUrl("video", DRAFT_SHA));
    expect(drawer.textContent).toMatch(/eldeki kayıt eski metne ait/);
    const optionSection = within(drawer).getByRole("region", { name: "Seçenek: today" });
    expect(optionSection.textContent).toMatch(/Seçenek metinleri için video üretilmez/);
    expect(within(optionSection).queryByRole("button", { name: "Videoyu yenile" })).toBeNull();
    expect(within(optionSection).getByRole("button", { name: "Sesi yenile" })).toBeTruthy();
  });

  it("regenerates a line, a department or every department at a higher quality, quote first (owner decision 110)", async () => {
    serve({ quote: quote({ quality: "studio", upgrade: true, other_speaker: 2, more: 0 }) });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    expect(drawer.textContent).toMatch(/kalite: kayıtlı değil/); // a shipped clip made before qualities were recorded
    fireEvent.click(within(drawer).getAllByRole("button", { name: "Daha yüksek kalitede yeniden üret" })[0]!);
    const dialog = await screen.findByRole("alertdialog", { name: "Yenileme onayı" });
    expect(sent("POST", "media/quote")[0]!.body).toEqual({ kind: "voice", department: "kardiyoloji", language: "tr", keys: ["item:onset:text"], upgrade: true });
    expect(dialog.textContent).toMatch(/Daha yüksek kalitede yeniden üretim: aynı metin, aynı ses; ana kopya kalitesi: stüdyo \(44,1 kHz WAV\)/);
    expect(dialog.textContent).toMatch(/Eski kopyalar, yenileri doğrulanana kadar korunur/);
    expect(dialog.textContent).toMatch(/Başka bir sağlayıcının sesiyle konuşan 2 satır dışarıda bırakıldı/);
    expect(sent("POST", "media/regenerate")).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Onayla ve başlat" }));
    await waitFor(() => expect(sent("POST", "media/regenerate")).toHaveLength(1));
    await bulk(/^Bölümü:\s*Daha yüksek kalitede yeniden üret/);
    await screen.findByRole("alertdialog");
    expect(sent("POST", "media/quote")[1]!.body).toEqual({ kind: "voice", department: "kardiyoloji", language: "tr", upgrade: true });
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Vazgeç" }));
    await bulk(/^Tüm bölümler:\s*Daha yüksek kalitede yeniden üret\s*7$/);
    await screen.findByRole("alertdialog");
    expect(sent("POST", "media/quote")[2]!.body).toEqual({ kind: "voice", language: "tr", upgrade: true });
  });

  it("flags a lip-sync video made from a voice since regenerated", async () => {
    serve({ texts: [text({ video: { state: "redo", clip_sha256: CLIP, provider: "cloud", quality: "original" } })] });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    expect(drawer.textContent).toMatch(/Video yeniden gerekli/);
    expect(drawer.textContent).toMatch(/Kiosk bu satırda dinleme duruşunu gösterir/);
    expect(drawer.querySelector("video")).toBeNull();
  });

  it("regenerates only after showing the quote and getting an explicit confirmation", async () => {
    serve();
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    fireEvent.click((await within(drawer).findAllByRole("button", { name: "Sesi yenile" }))[0]!);
    const dialog = await screen.findByRole("alertdialog", { name: "Yenileme onayı" });
    expect(sent("POST", "media/quote")[0]!.body).toEqual({ kind: "voice", department: "kardiyoloji", language: "tr", keys: ["item:onset:text"] });
    expect(dialog.textContent).toMatch(/1 ses kaydı yenilenecek \(29 karakter\)\. Sağlayıcı: Kurum içi uç nokta \(ücretsiz, kurum içi\)/);
    expect(sent("POST", "media/regenerate")).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Vazgeç" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sent("POST", "media/regenerate")).toHaveLength(0);
    fireEvent.click(within(drawer).getAllByRole("button", { name: "Sesi yenile" })[0]!);
    fireEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Onayla ve başlat" }));
    await waitFor(() => expect(sent("POST", "media/regenerate")).toHaveLength(1));
    expect(sent("POST", "media/regenerate")[0]!.body).toEqual({ confirm_token: TOKEN });
    expect(document.body.textContent).not.toContain(TOKEN);
  });

  it("keeps the lines whose render failed listed, and renders them again after the quote (on-site report)", async () => {
    const failed: FailedLines = {
      total: 3,
      groups: [{ kind: "voice", department: "kardiyoloji", language: "tr", count: 3, keys: ["item:onset:text", "item:severity:text", "item:dose:text"], reasons: { server_error: 2, timeout: 1 }, last_job_at: "2099-01-10T09:00:00Z" }],
    };
    serve({ failed });
    render(<QuestionsScreen />);
    const card = await screen.findByRole("region", { name: "Üretilemeyen satırlar" });
    await within(card).findByRole("button", { name: "Yeniden üret" });
    expect(card.textContent).toMatch(/Ses · kardiyoloji · Türkçe: 3 satır · Sağlayıcı sunucu hatası verdi \(tekrar denendi\) 2, Sağlayıcı zamanında yanıt vermedi 1/);
    expect(card.textContent).toMatch(/kurum içi sesle canlı okur/);
    fireEvent.click(within(card).getByRole("button", { name: "Yeniden üret" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(sent("POST", "media/quote")[0]!.body).toEqual({ kind: "voice", department: "kardiyoloji", language: "tr", keys: failed.groups[0]!.keys });
    fireEvent.click(within(dialog).getByRole("button", { name: "Onayla ve başlat" }));
    await waitFor(() => expect(sent("POST", "media/regenerate")).toHaveLength(1));
  });

  it("shows no failed-lines card when nothing failed or the api has no list", async () => {
    serve();
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    expect(screen.queryByRole("region", { name: "Üretilemeyen satırlar" })).toBeNull();
  });

  it("completes the department's missing videos on the pod's own video server after showing the quote", async () => {
    serve({ quote: quote({ kind: "video", item_count: 12, characters: 0, vela_lines: { count: 2, keys: ["item:onset:text", "item:dose:text"] } }) });
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    await bulk(/^Eksik videoları tamamla\s*2$/);
    const dialog = await screen.findByRole("alertdialog");
    expect(sent("POST", "media/quote")[0]!.body).toEqual({ kind: "video", department: "kardiyoloji", language: "tr", stale_only: true });
    expect(dialog.textContent).toMatch(/12 video yenilenecek\. Sağlayıcı: Kurum içi uç nokta \(ücretsiz, kurum içi\)/);
    expect(dialog.textContent).not.toMatch(/kredi/);
    // Owner decisions 103, 104: the lines that stay Vela's while the cloud voice is off are named.
    expect(dialog.textContent).toMatch(/Bulut ses sağlayıcısı kapalı kalırsa bu satırlardan 2 tanesini Vela/);
    expect(dialog.textContent).toMatch(/item:onset:text, item:dose:text/);
    fireEvent.click(within(dialog).getByRole("button", { name: "Onayla ve başlat" }));
    await waitFor(() => expect(sent("POST", "media/regenerate")).toHaveLength(1));
  });

  it("offers no confirmation over the daily cap, and explains voice-only when no video provider is connected", async () => {
    serve({ quote: quote({ within_cap: false, confirm_token: null, cap: { limit: 20, used: 20, remaining: 0 } }) });
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    await bulk(/^Eski sesleri yenile\s*1$/);
    const dialog = await screen.findByRole("alertdialog");
    expect(sent("POST", "media/quote")[0]!.body).toEqual({ kind: "voice", department: "kardiyoloji", language: "tr", stale_only: true });
    expect(within(dialog).getByRole("alert").textContent).toMatch(/günlük harcama sınırını aşıyor/);
    expect(within(dialog).queryByRole("button", { name: "Onayla ve başlat" })).toBeNull();
    cleanup();

    serve({ quote: { error: "provider_unavailable" } });
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    fireEvent.click(screen.getByRole("button", { name: "Toplu işlem" }));
    expect(within(screen.getByRole("menu")).getByRole("menuitem", { name: /^Seçilenlerin:\s*Videoyu yenile/ }).getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Toplu işlem" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Seç: Şiddet" }));
    const bar = screen.getByRole("region", { name: "Seçim" });
    expect(bar.textContent).toMatch(/1 seçili/);
    fireEvent.click(within(bar).getByRole("button", { name: "Videoyu yenile" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/yalnızca sesle, genel görüntüyle sunulur/);
    expect(sent("POST", "media/quote")[0]!.body).toEqual({ kind: "video", department: "kardiyoloji", language: "tr", keys: ["item:severity:text"] });
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("an auditor reads everything and is offered no action", async () => {
    serve({ roles: ["auditor"] });
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    expect(screen.queryByRole("button", { name: "Toplu işlem" })).toBeNull();
    const drawer = await openQuestion();
    await within(drawer).findByRole("textbox", { name: /salt okunur/ });
    for (const name of ["Taslağı kaydet", "Taslağı onayla", "Sesi yenile", "Videoyu yenile", "İmzalı metne dön"]) {
      expect(within(drawer).queryByRole("button", { name })).toBeNull();
    }
    expect((within(drawer).getByRole("checkbox", { name: /Canlı ek sorulara izin ver/ }) as HTMLInputElement).disabled).toBe(true);
  });

  it("shows the signed follow-ups read-only and switches live follow-ups for the question", async () => {
    serve({ roles: ["platform_operator"] });
    render(<QuestionsScreen />);
    const drawer = await openQuestion();
    const section = await within(drawer).findByRole("region", { name: "Ek sorular" });
    expect(section.textContent).toMatch(/İmzalı kural onset_recent: onset = today/);
    expect(section.textContent).toMatch(/Ani ağrı: Ağrı birden mi başladı\?/);
    expect(section.textContent).toMatch(/kaydı bu sürümde tutulmuyor/);
    fireEvent.click(within(section).getByRole("checkbox", { name: /Canlı ek sorulara izin ver/ }));
    await waitFor(() => expect(sent("PUT", "followups")).toHaveLength(1));
    expect(sent("PUT", "followups")[0]!.body).toEqual({ department: "kardiyoloji", item_id: "onset", allowed: false });
  });

  it("lists regeneration jobs with their state and a plain reason for what failed", async () => {
    serve({ jobs: [job, { ...job, id: "j2", status: "failed", failure_reason: "text_changed", done_count: 0, failed_count: 2 }] });
    render(<QuestionsScreen />);
    // The jobs are under "Ses ve video", with the clip kits (the merged Soru yönetimi).
    fireEvent.click(await screen.findByRole("tab", { name: "Ses ve video" }));
    const table = await screen.findByRole("table", { name: "Yenileme işleri" });
    expect(within(table).getByText("Bitti")).toBeTruthy();
    expect(within(table).getByText("Başarısız")).toBeTruthy();
    expect(table.textContent).toMatch(/1\/2 · 1 başarısız: Sağlayıcının kotası doldu/);
    expect(table.textContent).toMatch(/Metin bu arada değişti/);
    expect(table.textContent).toMatch(/Bulut sağlayıcı \(ücretli\)/);
  });
});

describe("Sorular, merged with Soru yönetimi (on-site spec C3)", () => {
  it("on-prem P0: offers no paid regeneration and says how missing lines are covered", async () => {
    serve({ media: "cloud", roles: ["platform_operator"] });
    render(<QuestionsScreen />);
    await screen.findByRole("table", { name: "Sorular" });
    expect(screen.getByLabelText("Sağlayıcı durumu").textContent).toMatch(/Eksik ses\/video satırları kurum içi seslendirmeyle karşılanıyor; tam kit birleşik paketi getirir\. Bulut üretimi bu kurulumda kapalıdır\./);
    expect(screen.queryByRole("button", { name: "Toplu işlem" })).toBeNull();
    const drawer = await openQuestion();
    await within(drawer).findByLabelText("Ses kaydı: Soru metni");
    for (const name of ["Sesi yenile", "Videoyu yenile", "Daha yüksek kalitede yeniden üret"]) expect(within(drawer).queryByRole("button", { name })).toBeNull();
    expect(document.body.textContent).not.toMatch(/kredi|Kalanları tamamla|Tümünü:/);
    expect(sent("POST", "media/quote")).toHaveLength(0);
  });

  it("has the five tabs, keeps the open one in the address, and counts what waits for a signature", async () => {
    serve();
    window.history.replaceState(null, "", "/sorular/?sekme=kirmizi");
    render(<QuestionsScreen />);
    const tabs = await screen.findByRole("tablist", { name: "Sorular bölümleri" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Sorular", "Kırmızı kurallar", "Ek bilgi kuralları", "Ses ve video", "İmza ve geçmiş"]);
    expect(within(tabs).getByRole("tab", { name: "Kırmızı kurallar" }).getAttribute("aria-selected")).toBe("true");
    await waitFor(() => expect(calls.some((c) => c.path === "catalogue/departments/kardiyoloji/tree")).toBe(true));
    fireEvent.click(within(tabs).getByRole("tab", { name: "İmza ve geçmiş" }));
    expect(window.location.search).toContain("sekme=imza");
    await waitFor(() => expect(calls.some((c) => c.path === "catalogue/departments/kardiyoloji/structure")).toBe(true));
    // The arrow keys move between the tabs.
    fireEvent.keyDown(within(tabs).getByRole("tab", { name: "İmza ve geçmiş" }), { key: "ArrowLeft" });
    expect(within(tabs).getByRole("tab", { name: "Ses ve video" }).getAttribute("aria-selected")).toBe("true");
    expect(calls.some((c) => c.path === "catalogue/alerts")).toBe(true);
    window.history.replaceState(null, "", "/");
  });
});

describe("catalogue wording helpers", () => {
  it("names every kind of wording", () => {
    expect(fieldTr({ field: "variant", part: "1" })).toBe("Koşullu metin 2");
    expect(fieldTr({ field: "option", part: "yes" })).toBe("Seçenek: yes");
    expect(fieldTr({ field: "proxy", part: "" })).toBe("Hasta yakını için");
  });

  it("writes a signed condition in one line", () => {
    expect(conditionTr({ all: [{ item: "pain", eq: "yes" }, { any: [{ item: "score", gte: 8 }, { not: { item: "site", in: ["arm", "leg"] } }] }] })).toBe(
      "pain = yes ve (score ≥ 8 veya değil: site şunlardan biri: arm, leg)",
    );
    expect(conditionTr(null)).toBe("");
  });

  it("gives a plain reason, and the code itself for one it does not know", () => {
    expect(reasonTr("no_plate")).toBe("Genel görüntü dosyası yok");
    expect(reasonTr("yeni_kod")).toBe("yeni_kod");
    expect(reasonTr(null)).toBe("");
  });
});
