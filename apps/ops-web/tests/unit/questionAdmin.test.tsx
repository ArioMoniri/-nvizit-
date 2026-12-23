import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetAdminApi } from "@/lib/adminApi";
import { problemTr, toggled, EMPTY_CHANGES } from "@/lib/questionAdmin";
import { movedTo, PANEL_PAGES } from "@/onprem/nav";
import { QuestionAdminScreen } from "@/screens/questionAdmin/QuestionAdmin";

/**
 * Soru yönetimi against answers of the real API (tests/fixtures/qadmin, trimmed): signed pack wording and
 * hashes, made-up work aliases, no patient data.
 */
const FIXTURES = join(process.cwd(), "tests/fixtures/qadmin");
const fixture = (name: string) => JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8")) as Record<string, unknown>;

type Call = { method: string; path: string; query: URLSearchParams; body: unknown; csrf: string | null };
let calls: Call[] = [];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const refused = (code: string, status: number, extra: Record<string, string> = {}) => json({ error: { code, message_tr: `ret: ${code}`, retryable: false, ...extra } }, status);

type World = { roles: string[]; session: boolean; replies?: Record<string, Response> };
function serve(over: Partial<World> = {}) {
  const world: World = { roles: ["content_author"], session: true, ...over };
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, "https://admin.test");
      const method = init.method ?? "GET";
      const path = url.pathname.replace("/admin/v1/", "");
      calls.push({ method, path, query: url.searchParams, body: init.body ? JSON.parse(String(init.body)) : undefined, csrf: new Headers(init.headers).get("X-CSRF") });
      const reply = world.replies?.[`${method} ${path}`];
      if (reply) return reply.clone();
      if (path === "auth/session") return world.session ? json({ roles: world.roles, csrf_token: "csrf-1" }) : refused("not_found", 404);
      if (path === "catalogue/departments") return json(fixture("departments"));
      if (/^catalogue\/departments\/[a-z_]+\/tree$/.test(path)) return json(fixture("tree"));
      if (path === "catalogue/departments/dahiliye/structure") return json(fixture("structure_dahiliye"));
      if (/^catalogue\/departments\/[a-z_]+\/structure$/.test(path)) return json(fixture("structure"));
      if (path === "catalogue/alerts") return json(fixture("alerts"));
      if (path === "catalogue/clips") return json(fixture("clips"));
      if (path === "catalogue/clips/request") return json({ format: "onvizit.clip-request", version: 1, request_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d", lines: [{ line_id: "a".repeat(64) }] });
      if (path === "catalogue/clips/delta") {
        return json({ kit_id: "k1", accepted: 1, refused: 1, results: [{ line_id: "a".repeat(64), kind: "voice", key: "item:smoking:text", status: "accepted", reason: null }, { line_id: "a".repeat(64), kind: "video", key: "item:smoking:text", status: "refused", reason: "hash_mismatch" }] });
      }
      if (method !== "GET") return json({ ok: true });
      return refused("not_found", 404);
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  resetAdminApi();
});

describe("Soru yönetimi", () => {
  it("lives in Sorular now (on-site spec C3): its old address opens the matching tab there", () => {
    expect(PANEL_PAGES.find((p) => p.id === "soru-yonetimi")).toBeUndefined();
    expect(PANEL_PAGES.find((p) => p.id === "sorular")?.roles).toEqual([]);
    expect(movedTo("/soru-yonetimi/", "?view=clips")).toBe("/sorular/?sekme=medya");
    expect(movedTo("/soru-yonetimi/", "?view=tree&department=dahiliye")).toBe("/sorular/?sekme=sorular&gorunum=agac&department=dahiliye");
  });

  it("says so without an admin session and asks nothing else", async () => {
    serve({ session: false });
    render(<QuestionAdminScreen />);
    expect(await screen.findByText("Soru yönetimi bu kurulumda açık değil")).toBeTruthy();
    expect(calls.map((c) => c.path)).toEqual(["auth/session"]);
  });

  it("shows the tree: sections, modules with the rule that opens them, red flags, the signed status and hashes", async () => {
    serve();
    render(<QuestionAdminScreen />);
    const head = await screen.findByRole("region", { name: "Paket" });
    expect(within(head).getByText("İmzalı paket")).toBeTruthy();
    expect(within(head).getByText("İmzalı panel revizyonu")).toBeTruthy();
    expect(within(head).getByText(/Revizyon özeti/)).toBeTruthy();
    const warning = screen.getByRole("region", { name: "Bölüm: Önemli belirtiler" });
    expect(within(warning).getAllByText("Kırmızı bayrak").length).toBeGreaterThan(0);
    const packModule = screen.getByRole("region", { name: /^Modül: / });
    expect(within(packModule).getByText(/^Açan kural:/).textContent).toContain("t_chest_pain");
    expect(within(packModule).getAllByText("Kırmızı bayrak").length).toBeGreaterThanOrEqual(3);
    // A question switched off by a signed panel revision, a wording changed in the panel with its clip out of date.
    expect(screen.getByText("Kapalı (panel revizyonu)")).toBeTruthy();
    expect(screen.getAllByText(/Klip güncel değil/).length).toBeGreaterThan(0);
    // Decision rules are read-only, RED scripts with their words.
    const rules = screen.getByRole("region", { name: "Karar kuralları" });
    expect(within(rules).getAllByText("Kilitli")).toHaveLength(3);
    expect(within(rules).getAllByText(/Görevliye haber verildi/).length).toBeGreaterThan(0);
    // Follow-up rules: one that opens red flags is locked.
    const followups = screen.getByRole("region", { name: "Ek soru kuralları" });
    expect(within(followups).getAllByText("Kırmızı bayrak sorusu açar: değiştirilemez").length).toBeGreaterThan(0);
  });

  it("opens a question to show each line with its hashes, sign-off and clip status, and links to the wording editor", async () => {
    serve();
    render(<QuestionAdminScreen />);
    const smoking = (await screen.findAllByText("Sigara")).map((el) => el.closest("li")).find(Boolean)!;
    fireEvent.click(within(smoking).getAllByText("Sigara")[0]!);
    expect(within(smoking).getByText(/İmzalı metin:/)).toBeTruthy();
    expect(within(smoking).getByText(/onaylanan özet/)).toBeTruthy();
    expect(within(smoking).getAllByText("canlı seslendirilir").length).toBeGreaterThan(0);
    expect(within(smoking).getByRole("link", { name: "Metni düzenle (Sorular)" }).getAttribute("href")).toBe("/sorular/?department=kardiyoloji&item=smoking");
  });

  it("searches through the API and filters red flags on the page", async () => {
    serve();
    render(<QuestionAdminScreen />);
    await screen.findByRole("region", { name: "Paket" });
    fireEvent.change(screen.getByRole("searchbox", { name: "Ağaçta ara" }), { target: { value: " sigara " } });
    fireEvent.click(screen.getByRole("button", { name: "Ara" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/tree") && c.query.get("q") === "sigara")).toBe(true));
    fireEvent.click(screen.getByRole("radio", { name: "Kırmızı bayrak" }));
    expect(screen.queryByText("Kapalı (panel revizyonu)")).toBeNull();
    expect(screen.queryByRole("region", { name: "Bölüm: Sağlık bilgileriniz" })).toBeNull();
  });

  it("an author saves a structure draft; switching off is offered only for what may be switched off", async () => {
    serve();
    render(<QuestionAdminScreen />);
    await screen.findByRole("region", { name: "Paket" });
    fireEvent.click(screen.getByRole("radio", { name: "Değişiklikler ve imza" }));
    const edit = await screen.findByRole("region", { name: "Yapıyı düzenle" });
    // Red flags and locked follow-ups are not in the editor at all.
    expect(within(edit).queryByText(/Bayılma/)).toBeNull();
    expect(within(edit).queryByText("t_chest_pain")).toBeNull();
    expect(screen.queryByRole("button", { name: "İmzaya geç" })).toBeNull(); // an author cannot sign
    const smoking = within(edit).getByRole("checkbox", { name: /^Sigara/ }) as HTMLInputElement;
    expect(smoking.checked).toBe(true);
    fireEvent.click(smoking);
    fireEvent.click(within(edit).getByRole("button", { name: "Taslağı kaydet" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT" && c.path.endsWith("/structure/draft"))).toBe(true));
    const put = calls.find((c) => c.method === "PUT")!;
    expect((put.body as { changes: { deactivate_items: string[] } }).changes.deactivate_items).toEqual(["alcohol_use", "high_cholesterol", "smoking"]);
    expect(put.csrf).toBe("csrf-1");
  });

  it("a clinical approver signs exactly the change set shown, after the sign step, and can roll back", async () => {
    serve({ roles: ["clinical_approver"] });
    render(<QuestionAdminScreen />);
    await screen.findByRole("region", { name: "Paket" });
    fireEvent.click(screen.getByRole("radio", { name: "Değişiklikler ve imza" }));
    const draft = await screen.findByRole("region", { name: "Taslak" });
    expect(within(draft).getByText("Protokol denetimleri geçti")).toBeTruthy();
    fireEvent.click(within(draft).getByRole("button", { name: "İmzaya geç" }));
    const step = within(draft).getByRole("group", { name: /İmza adımı/ });
    const sha = (fixture("structure") as { draft: { revision_sha256: string } }).draft.revision_sha256;
    expect(step.textContent).toContain(sha);
    expect(step.textContent).toContain("Klinik onaylayıcı");
    expect(step.textContent).toContain("Soru kapatılıyor: Yüksek kolesterol");
    fireEvent.click(within(step).getByRole("checkbox", { name: /Farkı okudum/ }));
    fireEvent.click(within(step).getByRole("button", { name: "İmzala" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/structure/sign"))).toBe(true));
    expect(calls.find((c) => c.path.endsWith("/structure/sign"))!.body).toEqual({ revision_sha256: sha });
    fireEvent.click(await screen.findByRole("button", { name: "Önceki imzalı revizyona dön" }));
    fireEvent.click(within(screen.getByRole("group", { name: "Geri alma onayı" })).getByRole("button", { name: "Geri al" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/structure/rollback"))).toBe(true));
  });

  it("a draft that fails P10 shows why and cannot be signed", async () => {
    serve({ roles: ["clinical_approver"] });
    window.history.replaceState(null, "", "/soru-yonetimi/?department=dahiliye&view=changes");
    render(<QuestionAdminScreen />);
    const draft = await screen.findByRole("region", { name: "Taslak" });
    expect(within(draft).getByRole("alert").textContent).toContain("P10: bu kırmızı bayrak artık sorulamaz (coughing_blood)");
    expect((within(draft).getByRole("button", { name: "İmzaya geç" }) as HTMLButtonElement).disabled).toBe(true);
    window.history.replaceState(null, "", "/");
  });

  it("tracks what waits: a dashboard card with the counts, and the alert lists", async () => {
    serve();
    render(<QuestionAdminScreen />);
    const card = await screen.findByRole("region", { name: "Soru yönetimi özeti" });
    // The card stands at once with its placeholder (owner decision 190); the tiles come with the data.
    const tiles = await within(card).findByRole("list", { name: "Soru yönetimi uyarıları" });
    expect(within(tiles).getByText("İmza bekleyen taslak").closest("li")?.textContent).toMatch(/^3/);
    expect(within(tiles).getByText("Protokol denetiminden geçmeyen").closest("li")?.className).toContain("is-hot");
    fireEvent.click(screen.getByRole("radio", { name: "Uyarılar" }));
    expect(await screen.findByRole("region", { name: "Protokol denetiminden geçmeyen" })).toHaveTextContent("P10: bu kırmızı bayrak artık sorulamaz (coughing_blood)");
    expect(screen.getByRole("region", { name: "Yönlendirmesi olmayan bölüm" })).toHaveTextContent("Algoloji Polikliniği");
    expect(screen.getByRole("region", { name: "Kapatılan soru ve kural" })).toHaveTextContent("Alkol kullanımı");
  });

  it("exports the clip request as a file and imports a media delta, naming what it refused", async () => {
    serve();
    const made: string[] = [];
    URL.createObjectURL = vi.fn(() => "blob:kit") as typeof URL.createObjectURL;
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      made.push(this.download);
    });
    render(<QuestionAdminScreen />);
    await screen.findByRole("region", { name: "Paket" });
    fireEvent.click(screen.getByRole("radio", { name: "Klipler" }));
    const outdated = await screen.findByRole("region", { name: "Klibi güncel olmayan satırlar" });
    expect(within(outdated).getByText("Klip güncel değil")).toBeTruthy();
    fireEvent.click(within(outdated).getByRole("button", { name: "Klip talebi dışa aktar" }));
    await waitFor(() => expect(made).toEqual(["klip-talebi-0193d2c4.json"]));
    const input = within(screen.getByRole("region", { name: "Medya paketini içe aktar" })).getByLabelText("Medya paketi (JSON)");
    const delta = new File([JSON.stringify({ format: "onvizit.media-delta", version: 1, request_id: "x", items: [] })], "medya.json", { type: "application/json" });
    fireEvent.change(input, { target: { files: [delta] } });
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "catalogue/clips/delta")).toBe(true));
    expect(await screen.findByText(/1 dosya alındı, 1 dosya geri çevrildi/)).toBeTruthy();
    expect(screen.getByText(/dosyanın özeti tutmuyor/)).toBeTruthy();
    click.mockRestore();
  });

  it("names problems and toggles a change set", () => {
    expect(problemTr("red_flag_unreachable:coughing_blood")).toBe("P10: bu kırmızı bayrak artık sorulamaz (coughing_blood)");
    expect(toggled(EMPTY_CHANGES, "deactivate_items", "smoking").deactivate_items).toEqual(["smoking"]);
    expect(toggled({ ...EMPTY_CHANGES, deactivate_items: ["smoking"] }, "deactivate_items", "smoking").deactivate_items).toEqual([]);
  });
});
