import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TABS } from "@/components/Shell";
import { resetAdminApi } from "@/lib/adminApi";
import { autoRouted, departmentLabel, mediaLine, newDepartments, suggestionText, versionLine, type Discovered, type FormsPage, type MediaPlan } from "@/lib/forms";
import { RefreshProvider } from "@/lib/useOps";
import { FormsScreen } from "@/screens/Forms";
import { envelope } from "./fixtures";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/formlar",
}));

const VERSION = {
  version: "form-33-1",
  created_at: "2099-01-10T09:00:00Z",
  created_by: "op",
  form_sha256: "a".repeat(64),
  summary: { fields: 24, own_fields: 7, history_fields: 2, diagnosis: "list" as const, skipped: {} },
};
const PAGE: FormsPage = {
  services: [
    { service_code: "33", service_name: "Kardiyoloji", department: "kardiyoloji", active: "form-33-1", versions: [VERSION] },
    { service_code: "35", service_name: "Üroloji", department: "genel", active: null, versions: [{ ...VERSION, version: "form-35-1" }] },
  ],
  packs: [
    { code: "genel", name: "Genel" },
    { code: "kardiyoloji", name: "Kardiyoloji" },
    { code: "uroloji", name: "Üroloji" },
  ],
  last_import: { at: "2099-01-10T09:00:00Z", by: "op", summary: { departments: 2, fields: 48 } },
};
const PLAN: MediaPlan = {
  department: "uroloji",
  kind: "voice",
  state: "needs_confirm",
  quote: { provider: "cloud", paid: true, item_count: 12, characters: 640, confirm_token: "t".repeat(32) },
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

type Call = { method: string; path: string; body: unknown };
let calls: Call[] = [];

beforeEach(() => {
  resetAdminApi();
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "https://ops.test");
      const method = init?.method ?? "GET";
      calls.push({ method, path: url.pathname, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      if (url.pathname === "/admin/v1/auth/session") return json({ csrf_token: "csrf-deneme" });
      if (url.pathname === "/admin/v1/forms") return json(PAGE);
      if (url.pathname === "/admin/v1/forms/35/activate") return json({ service_code: "35", active: "form-35-1", previous: null, changed: true, media: [PLAN] });
      if (url.pathname.startsWith("/bff/ops/")) return json(envelope("events"));
      return json({});
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

const renderScreen = (part: "forms" | "routes" = "forms") =>
  render(
    <RefreshProvider>
      <FormsScreen part={part} />
    </RefreshProvider>,
  );
/** "Bölüm eşlemesi": the routing part of the page (its own page of the panel). */
const renderRoutes = () => renderScreen("routes");

describe("Bölüm formları", () => {
  it("is a configuration tab of the panel", () => {
    expect(TABS.find((t) => t.id === "formlar")).toEqual({ id: "formlar", label: "Bölüm formları", href: "/formlar" });
  });

  it("lists each service code with its pack and form, and says what a version holds", async () => {
    renderScreen();
    const table = await screen.findByRole("table", { name: "Hizmet kodları" });
    const cardio = within(table).getByRole("row", { name: /Kardiyoloji/ });
    expect(within(cardio).getByText("form-33-1")).toBeInTheDocument();
    expect(cardio).toHaveTextContent("24 alan (7 bölüme özel, 2 öykü alanı); tanı listesi (ICD-10 + ICD-11 öneri)");
    expect(within(cardio).getByRole("button", { name: "Geri al" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/NaN|undefined|null/);
  });

  it("activates a version, then shows the clips it needs and confirms a paid one only on click", async () => {
    renderScreen();
    const table = await screen.findByRole("table", { name: "Hizmet kodları" });
    fireEvent.click(within(table).getByRole("button", { name: "form-35-1 etkinleştir" }));
    const card = (await screen.findByRole("heading", { level: 3, name: "Yeni formların sesleri ve videoları" })).closest("section")!;
    expect(card).toHaveTextContent("Ses (uroloji): fiyat alındı; üretim için onayınız gerekiyor — 12 satır, 640 karakter");
    expect(calls.some((c) => c.path === "/admin/v1/catalogue/media/regenerate")).toBe(false);
    fireEvent.click(within(card).getByRole("button", { name: "Onayla ve üret" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/admin/v1/catalogue/media/regenerate")?.body).toEqual({ confirm_token: "t".repeat(32) }));
  });

  it("changes a service code's pack from its row", async () => {
    renderScreen();
    fireEvent.change(await screen.findByRole("combobox", { name: "35 soru seti" }), { target: { value: "uroloji" } });
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")).toEqual({ method: "PUT", path: "/admin/v1/forms/35/route", body: { department: "uroloji" } }));
  });

  it("lists the departments that reached the general pack and maps a code, a name or an alias", async () => {
    PAGE.unmapped = [
      { match_key: "4401", code: "4401", name: "Nükleer Tıp Polikliniği", count: 3, last_seen: "2099-01-10" },
      { match_key: "goz", code: "", name: "Göz", count: 1, last_seen: "2099-01-09" },
    ];
    PAGE.aliases = [{ match_key: "kalp damar", label: "Kalp Damar Polikliniği", department: "kardiyoloji", updated_at: "2099-01-10T09:00:00Z" }];
    try {
      renderRoutes();
      const warning = await screen.findByRole("note", { name: "Eşlenmemiş bölümler" });
      expect(warning).toHaveTextContent("4401 (Nükleer Tıp Polikliniği): 3 kez");
      expect(warning).toHaveTextContent("Göz: 1 kez");
      fireEvent.change(within(warning).getByRole("combobox", { name: "4401 (Nükleer Tıp Polikliniği) soru seti" }), { target: { value: "genel" } });
      await waitFor(() => expect(calls.find((c) => c.path === "/admin/v1/forms/aliases")?.body).toEqual({ label: "4401", department: "genel" }));
      const aliases = screen.getByRole("table", { name: "Bölüm eşlemeleri" });
      expect(within(aliases).getByRole("row", { name: /Kalp Damar Polikliniği/ })).toHaveTextContent("Kardiyoloji");
      fireEvent.click(within(aliases).getByRole("button", { name: "Kaldır" }));
      await waitFor(() => expect(calls.find((c) => c.path === "/admin/v1/forms/aliases/remove")?.body).toEqual({ label: "Kalp Damar Polikliniği" }));
      fireEvent.change(screen.getByLabelText("Kod ya da ad"), { target: { value: "ÜROLOJİ POLİKLİNİĞİ" } });
      fireEvent.change(screen.getByLabelText("Soru seti"), { target: { value: "uroloji" } });
      fireEvent.click(screen.getByRole("button", { name: "Eşle" }));
      await waitFor(() => expect(calls.filter((c) => c.path === "/admin/v1/forms/aliases").map((c) => c.body)).toContainEqual({ label: "ÜROLOJİ POLİKLİNİĞİ", department: "uroloji" }));
    } finally {
      delete PAGE.unmapped;
      delete PAGE.aliases;
    }
  });

  it("shows the last import of the appointment service's department list: with a form, without one, without a pack", async () => {
    const line = (code: string, id: string, name: string, pack: string | null, via: string, form: string | null) => ({ code, id, name, pack, via, form, form_by: form ? "code" : null });
    PAGE.service_import = {
      at: "2099-01-11T09:00:00Z",
      by: "installer",
      summary: {
        rows: 4,
        inactive: 1,
        routes: 3,
        aliases: 2,
        id_overlaps: 1,
        by_pack: { kardiyoloji: 1, uroloji: 1, "-": 1 },
        matched: [line("33", "7140", "Örnek Kalp Bölümü", "kardiyoloji", "given", "33")],
        without_form: [line("35", "7141", "Örnek Bölüm", "uroloji", "exact", null), line("Z9", "", "Örnek Birim", null, "none", null)],
        without_pack: [line("Z9", "", "Örnek Birim", null, "none", null)],
        forms_without_service: [{ code: "A5", name: "Uydurma Nakil" }],
      },
    };
    try {
      renderRoutes();
      const card = (await screen.findByRole("heading", { level: 3, name: "Randevu servisinin bölüm listesi" })).closest("section")!;
      expect(card).toHaveTextContent("4 bölümden 3 tanesi kullanımda; 3 yönlendirme, 2 ad eşlemesi yazıldı.");
      expect(within(card).getByRole("list", { name: "Formu bulunan bölümler" })).toHaveTextContent("33 / 7140 Örnek Kalp Bölümü: Kardiyoloji (listede); form 33");
      expect(within(card).getByRole("list", { name: "Formu olmayan bölümler" })).toHaveTextContent("35 / 7141 Örnek Bölüm: Üroloji (adı)");
      expect(within(card).getByRole("list", { name: "Soru seti olmayan bölümler" })).toHaveTextContent("Z9 Örnek Birim: soru seti yok");
      expect(card).toHaveTextContent("Listede adı geçmeyen formlar: A5 Uydurma Nakil");
      expect(within(card).getByRole("note")).toHaveTextContent("appointments[].department.id");
      expect(document.body.textContent).not.toMatch(/NaN|undefined/);
    } finally {
      delete PAGE.service_import;
    }
  });

  it("says how to import the department list before the first import", async () => {
    renderRoutes();
    const card = (await screen.findByRole("heading", { level: 3, name: "Randevu servisinin bölüm listesi" })).closest("section")!;
    expect(card).toHaveTextContent("onvizitctl department-route import");
  });

  it("words versions and plans in counts only", () => {
    expect(versionLine({ ...VERSION, summary: { ...VERSION.summary, history_fields: 0, diagnosis: "popup" } })).toBe("24 alan (7 bölüme özel); genel tanı bloğu");
    expect(mediaLine({ department: "genel", kind: "video", state: "provider_unavailable" })).toBe("Video (genel): bağlı sağlayıcı yok");
  });
});

describe("Yeni görülen bölümler", () => {
  const seen = (over: Partial<Discovered>): Discovered => ({
    match_key: "k",
    code: "",
    name: "",
    first_seen: "2099-01-08",
    last_seen: "2099-01-10",
    count: 1,
    suggested: null,
    suggestion: "none",
    state: "new",
    routed_to: null,
    via: "fallback",
    ...over,
  });

  it("shows departments learnt from lookups with their suggestion, maps one in one click and takes an automatic one back", async () => {
    PAGE.discovered = [
      seen({ match_key: "4401", code: "4401", name: "Üroloji Polikliniği Ek", count: 5, suggested: "uroloji", suggestion: "partial" }),
      seen({ match_key: "uyku", name: "Uyku Laboratuvarı" }),
      seen({ match_key: "101", code: "0101", name: "Kalp Hastalıkları", suggested: "kardiyoloji", suggestion: "alias", state: "auto", routed_to: "kardiyoloji", via: "alias" }),
      seen({ match_key: "33", code: "33", name: "Kardiyoloji", state: "routed", routed_to: "kardiyoloji", via: "pack" }),
    ];
    try {
      renderRoutes();
      const card = (await screen.findByRole("heading", { level: 3, name: "Yeni görülen bölümler" })).closest("section")!;
      const fresh = within(card).getByRole("list", { name: "Eşlenmemiş yeni bölümler" });
      expect(within(fresh).getAllByRole("listitem")).toHaveLength(2);
      expect(fresh).toHaveTextContent("4401 (Üroloji Polikliniği Ek) — 5 aramada görüldü, son 2099-01-10; şimdilik genel soru seti. Öneri: Üroloji — adında geçiyor.");
      expect(fresh).toHaveTextContent("Uyku Laboratuvarı — 1 aramada görüldü");
      expect(within(fresh).getAllByRole("button")).toHaveLength(1);
      fireEvent.click(within(fresh).getByRole("button", { name: "Üroloji ile eşle" }));
      await waitFor(() => expect(calls.find((c) => c.path === "/admin/v1/forms/discovered/map")?.body).toEqual({ match_key: "4401", department: "uroloji" }));
      fireEvent.change(within(fresh).getByRole("combobox", { name: "Uyku Laboratuvarı soru seti" }), { target: { value: "genel" } });
      await waitFor(() => expect(calls.filter((c) => c.path === "/admin/v1/forms/discovered/map").map((c) => c.body)).toContainEqual({ match_key: "uyku", department: "genel" }));
      const auto = within(card).getByRole("table", { name: "Otomatik eşlenen bölümler" });
      expect(within(auto).getAllByRole("row")).toHaveLength(2);
      expect(within(auto).getByRole("row", { name: /0101/ })).toHaveTextContent("Kardiyoloji (otomatik)");
      fireEvent.click(within(auto).getByRole("button", { name: "Geri al" }));
      await waitFor(() => expect(calls.find((c) => c.path === "/admin/v1/forms/discovered/revert")?.body).toEqual({ match_key: "101" }));
      expect(card.textContent).not.toMatch(/NaN|undefined|null/);
    } finally {
      delete PAGE.discovered;
    }
  });

  it("is not shown before any lookup, and words a suggestion only when there is one", async () => {
    renderRoutes();
    await screen.findByRole("heading", { level: 1, name: "Bölüm eşlemesi" });
    await waitFor(() => expect(screen.queryByRole("table", { name: "Hizmet kodları" })).toBeNull()); // on Bölüm formları
    expect(screen.queryByRole("heading", { name: "Yeni görülen bölümler" })).toBeNull();
    expect(suggestionText(seen({}), PAGE.packs)).toBe("");
    expect(suggestionText(seen({ suggested: "kardiyoloji", suggestion: "exact" }), PAGE.packs)).toBe("Öneri: Kardiyoloji — adı aynı");
    expect(departmentLabel({ code: "12", name: "" })).toBe("12");
    expect(newDepartments({ ...PAGE, discovered: [seen({ routed_to: "genel" })] })).toEqual([]);
    expect(autoRouted({ ...PAGE, discovered: [seen({ state: "auto", routed_to: "kardiyoloji" })] })).toHaveLength(1);
  });
});
