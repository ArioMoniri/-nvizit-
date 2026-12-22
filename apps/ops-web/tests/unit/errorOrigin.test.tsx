import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetAdminApi, type SessionInfo } from "@/lib/adminApi";
import { I18nProvider, MESSAGES } from "@/onprem/i18n";
import { pageAt, pagesFor } from "@/onprem/nav";
import { PanelShell } from "@/onprem/session";
import { ErrorOriginScreen } from "@/screens/onprem/ErrorOrigin";

/** "Hata kaynağı": error groups by origin step and one trace's waterfall. Made-up spans, no patient data. */
let search = "";
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(search), usePathname: () => "/hata-kaynagi/" }));

const TRACE = "0af7651916cd43dd8448eb211c80319c";
const SESSION: SessionInfo = {
  sub: "11111111-1111-4111-8111-111111111111",
  username: "yonetici-a",
  roles: ["platform_operator"],
  status: "ok",
  csrf_token: "c".repeat(64),
  idle_expires_at: "2026-12-19T09:30:00+00:00",
  expires_at: "2026-12-19T17:00:00+00:00",
  idle_timeout_s: 1800,
  expires_in_s: 28800,
  two_person_approval: false,
  scheme: "https",
  warnings: [],
};
const GROUPS = {
  days: 7,
  retention_days: 14,
  steps: {},
  checks: {},
  groups: [
    {
      fingerprint: "a1b2c3d4e5f60718",
      origin_step: "adapter.tts",
      origin_label: "Bağdaştırıcı: seslendirme",
      check: "wire.fields_allowed",
      check_label: "Bağdaştırıcının gövdesinde bu bağlantının kabul etmediği alanlar var",
      error_class: null,
      error_code: null,
      count: 5,
      first_seen: "2026-12-20T08:00:00Z",
      last_seen: "2026-12-21T09:30:00Z",
      example_trace_id: TRACE,
      timeline: [
        { day: "2026-12-20", count: 2 },
        { day: "2026-12-21", count: 3 },
      ],
    },
  ],
};
const EXPLAINED = {
  trace_id: TRACE,
  status: "failed",
  origin_step: "adapter.tts",
  origin_label: "Bağdaştırıcı: seslendirme",
  surfaced_step: "adapter.tts",
  check: "wire.fields_allowed",
  check_label: "Bağdaştırıcının gövdesinde bu bağlantının kabul etmediği alanlar var",
  error_class: null,
  error_code: "http_N",
  fingerprint: "a1b2c3d4e5f60718",
  chain: ["api.route", "call.tts", "lane.tts", "adapter.tts"],
  downstream: ["lane.tts", "call.tts"],
  waterfall: [
    { span_id: "0000000000000001", parent_id: null, service: "api", step: "api.route", label: "API: istek", depth: 0, offset_ms: 0, duration_ms: 40, status: "ok", check: null, error_class: null, error_code: null, origin: false, links: [], attrs: {} },
    { span_id: "0000000000000002", parent_id: "0000000000000001", service: "api", step: "call.tts", label: "Servis çağrısı: tts", depth: 1, offset_ms: 2, duration_ms: 35, status: "error", check: null, error_class: null, error_code: "http_N", origin: false, links: ["0000000000000004"], attrs: { endpoint: "inference" } },
    { span_id: "0000000000000003", parent_id: "0000000000000002", service: "inference", step: "lane.tts", label: "Çıkarım hattı: tts", depth: 2, offset_ms: 4, duration_ms: 30, status: "error", check: null, error_class: "AdapterError", error_code: "http_Nxx", origin: false, links: ["0000000000000004"], attrs: {} },
    { span_id: "0000000000000004", parent_id: "0000000000000003", service: "inference", step: "adapter.tts", label: "Bağdaştırıcı: seslendirme", depth: 3, offset_ms: 6, duration_ms: 20, status: "error", check: "wire.fields_allowed", error_class: null, error_code: "http_N", origin: true, links: [], attrs: { endpoint: "tts", wire: "tts.contract" } },
  ],
};

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function serve(routes: Record<string, Response>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const key = `${init.method ?? "GET"} ${url.replace("/admin/v1", "")}`;
      calls.push(key);
      const r = routes[key];
      return r ? r.clone() : json({ error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
    }),
  );
  return calls;
}

function show() {
  render(
    <I18nProvider initial="tr">
      <PanelShell navigate={vi.fn()}>
        <ErrorOriginScreen />
      </PanelShell>
    </I18nProvider>,
  );
}

beforeEach(() => {
  resetAdminApi();
  search = "";
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ErrorOriginScreen (Hata kaynağı)", () => {
  it("is the admin role's page, with its words in both languages", () => {
    expect(pageAt("/hata-kaynagi/")?.id).toBe("hata-kaynagi");
    for (const role of ["records_viewer", "auditor", "content_author"]) expect(pagesFor([role]).map((p) => p.id)).not.toContain("hata-kaynagi");
    const keys = Object.keys(MESSAGES.tr).filter((k) => k.startsWith("origin.") || k === "nav.errorOrigin");
    expect(keys.length).toBeGreaterThan(20);
    for (const k of keys) expect(MESSAGES.en[k as keyof typeof MESSAGES.en]).toBeTruthy();
  });

  it("lists the groups by origin step with the failing check, counts, days and the example trace", async () => {
    const calls = serve({ "GET /auth/session": json(SESSION), "GET /steps/groups?days=7": json(GROUPS) });
    show();
    const table = await screen.findByRole("table", { name: "Hata grupları" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Kaynak adım", "Başarısız denetim", "Hata", "Sayı", "İlk – son", "Günlere göre", "Örnek iz"]);
    const row = within(table).getAllByRole("row")[1]!;
    expect(within(row).getByRole("rowheader").textContent).toContain("adapter.tts");
    expect(row.textContent).toContain("wire.fields_allowed");
    expect(row.textContent).toContain("5");
    expect(within(row).getByRole("list", { name: "adapter.tts: günlere göre" }).querySelectorAll("li")).toHaveLength(2);
    expect(within(row).getByRole("link", { name: "İzi aç 0af76519" }).getAttribute("href")).toBe(`/hata-kaynagi/?days=7&trace=${TRACE}`);
    expect(screen.getByRole("link", { name: "Son 7 gün" }).getAttribute("aria-current")).toBe("page");
    expect(calls).toContain("GET /steps/groups?days=7");
  });

  it("opens a trace: origin, failing check, chain, waterfall and the connection link", async () => {
    search = `days=14&trace=${TRACE}`;
    serve({ "GET /auth/session": json(SESSION), "GET /steps/groups?days=14": json({ ...GROUPS, days: 14 }), [`GET /steps/traces/${TRACE}`]: json(EXPLAINED) });
    show();
    const steps = await screen.findByRole("list", { name: "Adımlar" });
    const rows = within(steps).getAllByRole("listitem");
    expect(rows.map((r) => r.querySelector("code")?.textContent)).toEqual(["api.route", "call.tts", "lane.tts", "adapter.tts"]);
    expect(rows[3]!.className).toContain("onp-waterfall__row--origin");
    expect(rows[3]!.textContent).toContain("Kaynak");
    expect(within(rows[3]!).getByRole("link", { name: "Bağlantı: tts" }).getAttribute("href")).toBe("/baglantilar/?endpoint=tts");
    expect(within(screen.getByRole("list", { name: "Adım zinciri" })).getAllByRole("listitem").map((li) => li.textContent)).toEqual(EXPLAINED.chain);
    expect(screen.getByText(`onvizitctl trace explain ${TRACE}`)).toBeTruthy();
    expect(screen.getByText(/Bağdaştırıcının gövdesinde/, { selector: "dd" })).toBeTruthy();
  });

  it("says when nothing failed and refuses a malformed trace id without asking", async () => {
    search = "days=99&trace=not-a-trace";
    const calls = serve({ "GET /auth/session": json(SESSION), "GET /steps/groups?days=7": json({ ...GROUPS, groups: [] }) });
    show();
    expect(await screen.findByText("Son 7 günde başarısız adım yok.")).toBeTruthy();
    expect(calls.some((c) => c.includes("/steps/traces/"))).toBe(false);
  });
});
