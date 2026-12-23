import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetAdminApi } from "@/lib/adminApi";
import { I18nProvider, MESSAGES } from "@/onprem/i18n";
import { PANEL_PAGES } from "@/onprem/nav";
import { anchorSelector, clientEntries, searchClient } from "@/search/clientIndex";
import { fold, mayHoldTc, words } from "@/search/fold";
import { GlobalSearch, readSearchAddress, writeSearchAddress, NO_FILTERS } from "@/search/GlobalSearch";
import { PAGE_SOURCES, SEARCH_SOURCES, SOURCE_BY_ID } from "@/search/searchSources";

/** The admin panel's global search: folding, the registry every page declares, and the dialog. */
const SETTINGS = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/onprem/settings.json"), "utf8")) as { items: Array<{ key: string }> };
const CSRF = "c".repeat(64);
const SESSION = { sub: "s", username: "yonetici-a", roles: ["platform_operator"], status: "ok", csrf_token: CSRF, idle_timeout_s: 1800, expires_in_s: 28800, warnings: [] };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
type Call = { key: string; body: unknown; headers: Record<string, string> };

function api(routes: Record<string, (body: unknown) => Response>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const key = `${init.method ?? "GET"} ${url.replace("/admin/v1", "")}`;
      const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
      calls.push({ key, body, headers: (init.headers ?? {}) as Record<string, string> });
      const route = routes[key];
      return route ? route(body) : json({ error: { code: "not_found" } }, 404);
    }),
  );
  return calls;
}

const FACETS = { sources: [], patient_sources: ["record", "trace"], departments: [{ code: "kardiyoloji", name: "Kardiyoloji" }] };
const ANSWER = {
  total: 4,
  refused: null,
  audited: false,
  took_ms: 12.4,
  groups: [
    {
      source: "icd",
      count: 3,
      more: false,
      results: [
        { source: "icd", ref: "icd10:I20", title: "I20 Angina pektoris", detail: "ICD-10", href: "/icd/?hl=icd:icd10:I20" },
        { source: "icd", ref: "icd10:I20.9", title: "I20.9 Angina pektoris, tanımlanmamış", detail: "ICD-10", href: "/icd/?hl=icd:icd10:I20.9" },
        { source: "icd", ref: "icd11:BA40", title: "BA40 Angina pektoris", detail: "ICD-11", href: "/icd/?hl=icd:icd11:BA40" },
      ],
    },
    {
      source: "record",
      count: 1,
      more: false,
      results: [{ source: "record", ref: "1a2b3c4d-0000-4000-8000-000000000001", title: "1a2b3c4d", detail: "2026-12-22 · Kardiyoloji", href: "/kayitlar/?id=1a2b3c4d-0000-4000-8000-000000000001", clinical_severity: "red", completion: "incomplete" }],
    },
  ],
};

function mount(roles: string[] = ["platform_operator"]) {
  const navigate = vi.fn();
  const history = { replaceState: vi.fn((_s: unknown, _t: string, url: string) => window.history.replaceState(null, "", url)) };
  render(
    <I18nProvider initial="tr">
      <GlobalSearch roles={roles} navigate={navigate} history={history} />
    </I18nProvider>,
  );
  return { navigate, history };
}

const box = () => screen.getByRole("combobox", { name: "Aranacak sözcük, kod ya da kimlik" });
/** The result options (the filters' own <option>s are not results). */
const options = () => {
  const list = screen.queryByRole("listbox");
  return list ? within(list).queryAllByRole("option") : [];
};

beforeEach(() => {
  resetAdminApi();
  window.history.replaceState(null, "", "/ayarlar/");
  window.localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("folding", () => {
  it("folds Turkish letters as the API's SQL does", () => {
    expect(fold("Göğüs AĞRISI")).toBe("gogus agrisi");
    expect(fold("İzmir Işık ılık")).toBe("izmir isik ilik");
    expect(fold("Şeker ÇÖZÜM Âşık")).toBe("seker cozum asik");
    expect(words("  ICD I20.9  tts.wire ")).toEqual(["icd", "i20.9", "tts.wire"]);
  });

  it("recognises what may be a T.C. number, typed whole or apart", () => {
    expect(mayHoldTc("10000000146")).toBe(true);
    expect(mayHoldTc("tc 100-000-001-46")).toBe(true);
    expect(mayHoldTc("100 000 001 46")).toBe(true);
    expect(mayHoldTc("RV-12345 2026-12-22 1234567")).toBe(false);
    expect(mayHoldTc("sigara")).toBe(false);
  });
});

describe("the registry of searchable sources", () => {
  it("is declared by every admin page, with the page's own roles", () => {
    for (const page of PANEL_PAGES) {
      const declared = PAGE_SOURCES[page.id];
      expect(declared, `${page.id} declares no searchable sources`).toBeDefined();
      expect([...declared!.roles].sort()).toEqual([...page.roles].sort());
      expect(declared!.sources).toContain("page");
      if (declared!.sources.length === 1) expect(declared!.note, `${page.id}: nothing searchable and no note why`).toBeTruthy();
      for (const s of declared!.sources) expect(SOURCE_BY_ID.has(s), `${page.id}: unknown source ${s}`).toBe(true);
    }
    expect(Object.keys(PAGE_SOURCES).sort()).toEqual(PANEL_PAGES.map((p) => p.id).sort());
    for (const s of SEARCH_SOURCES) if (s.page) expect(PAGE_SOURCES[s.page]!.sources).toContain(s.id);
  });

  it("indexes every setting by its key and its Turkish and English name, and every page by both names", () => {
    const tr = clientEntries("tr");
    for (const { key } of SETTINGS.items) {
      const label = MESSAGES.tr[`setting.${key}` as keyof (typeof MESSAGES)["tr"]];
      const labelEn = MESSAGES.en[`setting.${key}` as keyof (typeof MESSAGES)["en"]];
      for (const q of [key, label, labelEn]) {
        const found = searchClient(q, ["platform_operator"], "tr", ["setting"]).get("setting") ?? [];
        expect(found.map((r) => r.ref), `${key} by "${q}"`).toContain(key);
      }
    }
    for (const page of PANEL_PAGES) {
      const entry = tr.find((e) => e.source === "page" && e.ref === page.id)!;
      expect(entry.haystack).toContain(fold(MESSAGES.tr[page.label]));
      expect(entry.haystack).toContain(fold(MESSAGES.en[page.label]));
    }
    // "tts.wire" by its key; folded words find a Turkish name.
    expect(searchClient("tts.wire", [], "tr").get("setting")?.[0]?.href).toBe("/ayarlar/?hl=setting%3Atts.wire");
    expect(searchClient("bolum formlari", [], "tr").get("page")?.[0]?.ref).toBe("formlar");
  });

  it("offers a page or an action only to a role that may open it", () => {
    const author = searchClient("kayit", ["content_author"], "tr");
    expect((author.get("page") ?? []).map((r) => r.ref)).not.toContain("kayitlar");
    const viewer = searchClient("kayit", ["records_viewer"], "tr");
    expect((viewer.get("page") ?? []).map((r) => r.ref)).toContain("kayitlar");
    expect(searchClient("baglantiyi dene", ["auditor"], "tr").get("action")).toBeUndefined();
    expect(searchClient("baglantiyi dene", ["platform_operator"], "tr").get("action")?.length).toBeGreaterThan(5);
    expect(searchClient("hesap ekle", ["auditor"], "tr").get("action")).toBeUndefined();
  });

  it("finds a settings row by its key and any other row by its mark", () => {
    expect(anchorSelector("setting:tts.wire")).toBe('[data-key="tts.wire"]');
    expect(anchorSelector("account:1-2")).toBe('[data-search-anchor="account:1-2"]');
  });
});

describe("the page address", () => {
  it("keeps the query and the filters, never a number that may be a T.C. number", () => {
    const href = writeSearchAddress("http://localhost/izler/?red=true", { q: "1a2b3c4d", filters: { ...NO_FILTERS, type: "trace", department: "kardiyoloji" } });
    expect(href).toBe("/izler/?red=true&ara=1a2b3c4d&ara_tur=trace&ara_bolum=kardiyoloji");
    expect(readSearchAddress(href.split("?")[1]!)).toEqual({ q: "1a2b3c4d", filters: { ...NO_FILTERS, type: "trace", department: "kardiyoloji" } });
    expect(writeSearchAddress("http://localhost/ayarlar/", { q: "10000000146", filters: NO_FILTERS })).toBe("/ayarlar/?ara=");
    expect(readSearchAddress("?ara=10000000146")!.q).toBe("");
    expect(writeSearchAddress("http://localhost/ayarlar/?ara=x&ara_tur=icd&k=1", null)).toBe("/ayarlar/?k=1");
    expect(readSearchAddress("?k=1")).toBeNull();
  });
});

describe("GlobalSearch", () => {
  it("opens with / and with Ctrl+K, closes with Esc and gives the focus back", async () => {
    api({ "GET /search/facets": () => json(FACETS) });
    mount();
    const trigger = screen.getByRole("button", { name: /Ara/ });
    expect(trigger).toHaveAttribute("aria-keyshortcuts", "/ Control+K Meta+K");
    fireEvent.keyDown(window, { key: "/" });
    expect(screen.getByRole("dialog", { name: "Panelde ara" })).toBeInTheDocument();
    await waitFor(() => expect(box()).toHaveFocus());
    fireEvent.keyDown(box(), { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(trigger).toHaveFocus());
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(box(), { key: "Escape" });
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("does not open on / while the admin types in a field", () => {
    api({});
    render(
      <I18nProvider initial="tr">
        <input aria-label="başka alan" />
        <GlobalSearch roles={[]} navigate={vi.fn()} />
      </I18nProvider>,
    );
    fireEvent.keyDown(screen.getByLabelText("başka alan"), { key: "/" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows grouped results with counts and moves through them by keyboard; Enter opens the deep link", async () => {
    const calls = api({ "GET /search/facets": () => json(FACETS), "GET /auth/session": () => json(SESSION), "POST /search": () => json(ANSWER) });
    const { navigate } = mount();
    fireEvent.click(screen.getByRole("button", { name: /Ara/ }));
    fireEvent.change(box(), { target: { value: "angina" } });
    await waitFor(() => expect(screen.getByRole("group", { name: /ICD kodları/ })).toBeInTheDocument());
    const icd = screen.getByRole("group", { name: /ICD kodları/ });
    expect(within(icd).getAllByRole("option")).toHaveLength(3);
    expect(icd).toHaveTextContent("3");
    const records = screen.getByRole("group", { name: /Kayıtlar/ });
    expect(within(records).getByRole("option")).toHaveTextContent("kırmızı");
    expect(within(records).getByRole("option")).toHaveTextContent("yarım");
    // The search went to the API as a POST, with the CSRF value; the query is in its body, never in an address.
    const sent = calls.find((c) => c.key === "POST /search")!;
    expect(sent.body).toMatchObject({ q: "angina", type: null });
    expect(sent.headers["X-CSRF"]).toBe(CSRF);
    // The first option is active; the arrows move, Home and End jump.
    expect(box()).toHaveAttribute("aria-activedescendant", options()[0]!.id);
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    expect(options()[1]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(box(), { key: "End" });
    expect(options()[options().length - 1]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(box(), { key: "Home" });
    fireEvent.keyDown(box(), { key: "ArrowUp" });
    expect(options()[0]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(navigate).toHaveBeenCalledWith("/icd/?hl=icd:icd10:I20.9");
    // Leaving for a result takes the search out of the address, so "back" returns to the page.
    expect(window.location.search).toBe("");
  });

  it("puts the search in the page address and opens it again after a reload", async () => {
    api({ "GET /search/facets": () => json(FACETS), "GET /auth/session": () => json(SESSION), "POST /search": () => json(ANSWER) });
    const { history } = mount();
    fireEvent.click(screen.getByRole("button", { name: /Ara/ }));
    fireEvent.change(box(), { target: { value: "angina" } });
    await waitFor(() => expect(window.location.search).toBe("?ara=angina"));
    expect(history.replaceState).toHaveBeenCalled();
    const kept = window.location.pathname + window.location.search;
    // A reload: the same address, a new page.
    document.body.innerHTML = "";
    window.history.replaceState(null, "", kept);
    mount();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(box()).toHaveValue("angina");
    await waitFor(() => expect(options().length).toBeGreaterThan(0));
  });

  it("answers settings and pages at once, without the API, and opens the settings row", async () => {
    const calls = api({ "GET /search/facets": () => json(FACETS), "GET /auth/session": () => json(SESSION), "POST /search": () => json({ ...ANSWER, groups: [] }) });
    const { navigate } = mount();
    fireEvent.keyDown(window, { key: "/" });
    fireEvent.change(box(), { target: { value: "tts.wire" } });
    const settings = await screen.findByRole("group", { name: /Ayarlar/ });
    expect(within(settings).getAllByRole("option")[0]).toHaveTextContent("tts.wire");
    // Found before the API was asked: the settings are the panel's own texts.
    expect(calls.some((c) => c.key === "POST /search")).toBe(false);
    fireEvent.click(within(settings).getAllByRole("option")[0]!);
    expect(navigate).toHaveBeenCalledWith("/ayarlar/?hl=setting%3Atts.wire");
  });

  it("refuses a T.C. number: nothing is sent and nothing is kept in the address", async () => {
    const calls = api({ "GET /search/facets": () => json(FACETS), "POST /search": () => json(ANSWER) });
    mount(["records_viewer"]);
    fireEvent.keyDown(window, { key: "/" });
    fireEvent.change(box(), { target: { value: "10000000146" } });
    expect(await screen.findByText(/T\.C\. kimlik numarasıyla arama yapılmaz/)).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 250));
    expect(calls.filter((c) => c.key === "POST /search")).toHaveLength(0);
    expect(window.location.search).not.toContain("10000000146");
    expect(options()).toHaveLength(0);
  });

  it("offers the patient filters only to a role that may open records, and says how records are found", async () => {
    api({ "GET /search/facets": () => json(FACETS) });
    mount(["content_author"]);
    fireEvent.keyDown(window, { key: "/" });
    expect(screen.queryByLabelText("Kırmızı")).toBeNull();
    expect(within(screen.getByLabelText("Tür")).queryByRole("option", { name: "Kayıtlar" })).toBeNull();
    expect(screen.queryByText(/ad ya da T\.C\. ile asla/)).toBeNull();
    fireEvent.keyDown(box(), { key: "Escape" });
    document.body.innerHTML = "";
    mount(["records_viewer"]);
    fireEvent.keyDown(window, { key: "/" });
    expect(screen.getByLabelText("Kırmızı")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Kırmızı")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Tümü", "Kırmızı", "Kırmızı değil"]);
    expect(within(screen.getByLabelText("Tür")).getByRole("option", { name: "Kayıtlar" })).toBeInTheDocument();
    expect(screen.getByText(/ad ya da T\.C\. ile asla/)).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByLabelText("Bölüm")).getByRole("option", { name: "Kardiyoloji" })).toBeInTheDocument());
  });

  it("lists records by filters alone, with nothing typed", async () => {
    const calls = api({ "GET /search/facets": () => json(FACETS), "GET /auth/session": () => json(SESSION), "POST /search": () => json({ ...ANSWER, audited: true, groups: [ANSWER.groups[1]] }) });
    mount(["records_viewer"]);
    fireEvent.keyDown(window, { key: "/" });
    fireEvent.change(screen.getByLabelText("Kırmızı"), { target: { value: "red" } });
    await waitFor(() => expect(calls.some((c) => c.key === "POST /search")).toBe(true));
    expect(calls.find((c) => c.key === "POST /search")!.body).toMatchObject({ q: "", severity: "red" });
    expect(await screen.findByText(/denetim kaydına yazıldı/)).toBeInTheDocument();
  });

  it("runs a safe action in place: the connection test", async () => {
    const calls = api({ "GET /search/facets": () => json(FACETS), "GET /auth/session": () => json(SESSION), "POST /search": () => json({ ...ANSWER, groups: [] }), "POST /probe/model": () => json({ ok: true, latency_ms: 42 }) });
    const { navigate } = mount();
    fireEvent.keyDown(window, { key: "/" });
    fireEvent.change(box(), { target: { value: "bağlantıyı dene model" } });
    const actions = await screen.findByRole("group", { name: /İşlemler/ });
    fireEvent.click(within(actions).getAllByRole("option")[0]!);
    expect(await screen.findByText(/çalışıyor · 42 ms/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /probe/model")).toBe(true);
    expect(navigate).not.toHaveBeenCalled();
  });

  it("marks the row a result opened, also when the page draws it later", async () => {
    api({});
    window.history.replaceState(null, "", "/ayarlar/?hl=setting%3Atts.wire");
    mount();
    const row = document.createElement("form");
    row.setAttribute("data-key", "tts.wire");
    await act(async () => {
      document.body.appendChild(row);
      await new Promise((r) => setTimeout(r, 0));
    });
    await waitFor(() => expect(row).toHaveClass("gs-hit"));
    expect(row).toHaveFocus();
  });
});
