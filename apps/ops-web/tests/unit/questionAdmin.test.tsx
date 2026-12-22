import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetAdminApi } from "@/lib/adminApi";
import { problemTr, toggled, EMPTY_CHANGES } from "@/lib/questionAdmin";
import { PANEL_PAGES } from "@/onprem/nav";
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
  it("is a page of the on-prem panel that every signed-in admin may read", () => {
    const page = PANEL_PAGES.find((p) => p.id === "soru-yonetimi");
    expect(page?.href).toBe("/soru-yonetimi/");
    expect(page?.roles).toEqual([]);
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
    const module = screen.getByRole("region", { name: /^Modül: / });
    expect(within(module).getByText(/^Açan kural:/).textContent).toContain("t_chest_pain");
    expect(within(module).getAllByText("Kırmızı bayrak").length).toBeGreaterThanOrEqual(3);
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

  it("names problems and toggles a change set", () => {
    expect(problemTr("red_flag_unreachable:coughing_blood")).toBe("P10: bu kırmızı bayrak artık sorulamaz (coughing_blood)");
    expect(toggled(EMPTY_CHANGES, "deactivate_items", "smoking").deactivate_items).toEqual(["smoking"]);
    expect(toggled({ ...EMPTY_CHANGES, deactivate_items: ["smoking"] }, "deactivate_items", "smoking").deactivate_items).toEqual([]);
  });
});
