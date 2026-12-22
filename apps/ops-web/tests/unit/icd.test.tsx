import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NavIcon } from "@/components/NavIcon";
import { TABS } from "@/components/Shell";
import { resetAdminApi } from "@/lib/adminApi";
import { checkBadge, coverageText, enableBlocker, icdSentence, importText, inferenceBadge, supplierLabel, type IcdPage, type IcdVersion } from "@/lib/icd";
import { sentenceText } from "@/lib/sentence";
import { RefreshProvider } from "@/lib/useOps";
import { IcdScreen } from "@/screens/Icd";
import { envelope } from "./fixtures";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/icd",
}));

/** What `GET /admin/v1/icd` answers: a fresh install (`icd`) and one with an imported list and map. */
const fixture = (name: "icd" | "icd-imported"): IcdPage => JSON.parse(readFileSync(join(process.cwd(), "tests", "fixtures", "admin", `${name}.json`), "utf8"));
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

type Call = { method: string; path: string; headers: Record<string, string>; body: unknown; form: FormData | null };
let calls: Call[] = [];
const changes = () => calls.filter((c) => c.method !== "GET");

function serve(page: IcdPage, answers: Record<string, () => Response> = {}) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "https://ops.test");
      const method = init?.method ?? "GET";
      const form = init?.body instanceof FormData ? init.body : null;
      calls.push({ method, path: url.pathname, headers: (init?.headers ?? {}) as Record<string, string>, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined, form });
      const key = `${method} ${url.pathname.replace("/admin/v1/", "")}`;
      if (answers[key]) return answers[key]();
      if (url.pathname === "/admin/v1/auth/session") return json({ csrf_token: "csrf-deneme" });
      if (url.pathname === "/admin/v1/icd") return json(page);
      if (url.pathname.startsWith("/bff/ops/")) return json(envelope("events"));
      return json({});
    }),
  );
}

const renderScreen = () =>
  render(
    <RefreshProvider>
      <IcdScreen />
    </RefreshProvider>,
  );

beforeEach(() => {
  resetAdminApi();
  serve(fixture("icd"));
});
afterEach(() => vi.unstubAllGlobals());

describe("ICD tabloları: a fresh install", () => {
  it("runs on the WHO ICD-11 list alone and says so", async () => {
    renderScreen();
    expect(screen.getByRole("heading", { level: 1, name: "ICD tabloları" })).toBeInTheDocument();
    const focal = await screen.findByRole("heading", { level: 2 });
    expect(focal).toHaveTextContent("Etkin tablo Yerleşik (WHO ICD-11): ICD-11 18.375 kod, ICD-10 listesi yüklenmedi. Öneriler kapalı.");
    const table = await screen.findByRole("table", { name: "Tablo sürümleri" });
    const row = within(table).getByRole("row", { name: /Yerleşik \(WHO ICD-11\)/ });
    expect(within(row).getByText("Etkin")).toBeInTheDocument();
    expect(within(row).getByText("yok")).toBeInTheDocument(); // no ICD-10 list
    expect(within(row).getByText("eşleme yok")).toBeInTheDocument();
    expect(within(row).getByText("World Health Organization · Yayıncı (doğrudan)")).toBeInTheDocument();
    // The active version offers no action (only its details); nothing is "undefined" or "null" on the page.
    expect(within(row).getAllByRole("button").map((b) => b.textContent)).toEqual(["Ayrıntıyı aç: Yerleşik (WHO ICD-11)"]);
    expect(document.body.textContent).not.toMatch(/NaN|undefined|null/);
  });

  it("shows the WHO citation and the licence link next to the ICD-11 content", async () => {
    renderScreen();
    const card = (await screen.findByRole("heading", { level: 3, name: "ICD-11 kaynağı ve lisansı" })).closest("section")!;
    expect(card).toHaveTextContent("International Classification of Diseases, Eleventh Revision (ICD-11), World Health Organization (WHO) 2019");
    expect(within(card).getByRole("link", { name: /Lisans koşulları/ })).toHaveAttribute("href", "https://icd.who.int/en/docs/icd11-license.pdf");
    expect(card).toHaveTextContent("WHO bu ürünü onaylamaz");
    expect(card.querySelector("img")).toBeNull(); // no emblem
  });

  it("keeps the switch off until the self-check has passed", async () => {
    renderScreen();
    const on = await screen.findByRole("button", { name: "Önerileri aç" });
    expect(on).toBeDisabled();
    expect(screen.getByText("Açılamaz: Etkin tablolarla öz denetim geçmeli.")).toBeInTheDocument();
    expect(screen.getByText("Öz denetim çalıştırılmadı")).toBeInTheDocument();
    expect(screen.getByText("Etkin tablolar yüklü")).toBeInTheDocument();
  });

  it("runs the self-check with the session's CSRF header and reports a failure with its reason", async () => {
    serve(fixture("icd"), { "POST icd/self-check": () => json({ self_check: { state: "failed", code: "seats_unanswered" }, inference: fixture("icd").inference }) });
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: "Öz denetimi çalıştır" }));
    expect(await screen.findByText("Öz denetim başarısız. Kurul üyelerinin yarısından azı yanıt verdi.")).toBeInTheDocument();
    const [post] = changes();
    expect(post).toMatchObject({ method: "POST", path: "/admin/v1/icd/self-check" });
    expect(post!.headers["X-CSRF"]).toBe("csrf-deneme");
  });
});

describe("ICD tabloları: importing", () => {
  const fill = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const statement = () => {
    fill("Yayıncı", "Deneme Yayıncı");
    fill("Sürüm ya da yayın tarihi", "deneme sürümü 2099");
    fill(/Lisans ya da yazılı izin/, "yazılı izin: deneme");
  };
  const choose = (name: string, content = "ICD KODU;TANI\nR05;Uydurma\n") =>
    fireEvent.change(screen.getByLabelText("Dosya"), { target: { files: [new File([content], name, { type: "text/csv" })] } });
  const created: IcdVersion = { ...fixture("icd-imported").versions[1]!, state: "ready" };

  it("uploads the ICD-10 list with its column mapping and source statement, and shows what was kept", async () => {
    serve(fixture("icd"), { "POST icd/icd10": () => json(created, 201) });
    renderScreen();
    await screen.findByRole("heading", { level: 3, name: "Liste içe aktar" });
    choose("disa-aktarim.csv");
    fill("Kod sütunu", "ICD KODU");
    fill("Türkçe başlık sütunu", "TANI");
    fill("Sürüm adı (kayıtlarda görünür)", "Deneme 10");
    statement();
    fireEvent.submit(screen.getByRole("form", { name: "Liste içe aktar" }));
    expect(await screen.findByText(/v1 oluşturuldu \(etkin değil\)\. 11\.735 kod alındı; 263 satır atlandı.*2 yinelenen satır\./)).toBeInTheDocument();
    const [post] = changes();
    expect(post).toMatchObject({ method: "POST", path: "/admin/v1/icd/icd10" });
    expect(post!.headers["X-CSRF"]).toBe("csrf-deneme");
    expect(post!.headers["Content-Type"]).toBeUndefined(); // the browser writes the multipart boundary
    const form = post!.form!;
    expect((form.get("file") as File).name).toBe("disa-aktarim.csv");
    expect(JSON.parse(String(form.get("columns")))).toEqual({ code: "ICD KODU", title_tr: "TANI" });
    expect(form.get("column:code")).toBeNull();
    expect(Object.fromEntries(["edition", "publisher", "release", "licence", "supplied_by", "base", "encoding"].map((k) => [k, form.get(k)]))).toEqual({
      edition: "Deneme 10",
      publisher: "Deneme Yayıncı",
      release: "deneme sürümü 2099",
      licence: "yazılı izin: deneme",
      supplied_by: "hospital_information_systems",
      base: "builtin",
      encoding: "utf-8-sig",
    });
  });

  it("shows why a file was refused: the importer's reason, never a title", async () => {
    serve(fixture("icd"), {
      "POST icd/icd10": () => json({ error: { code: "icd_source_refused", message_tr: "Dosya içe aktarılamadı.", retryable: false, reason: "icd10.csv: no column 'KOD'; it has: ICD KODU, TANI" } }, 422),
    });
    renderScreen();
    await screen.findByRole("heading", { level: 3, name: "Liste içe aktar" });
    choose("l.csv");
    fill("Sürüm adı (kayıtlarda görünür)", "Deneme 10");
    statement();
    fireEvent.submit(screen.getByRole("form", { name: "Liste içe aktar" }));
    expect(await screen.findByText("Dosya içe aktarılamadı.")).toBeInTheDocument();
    expect(screen.getByText("icd10.csv: no column 'KOD'; it has: ICD KODU, TANI")).toBeInTheDocument();
  });

  it("refuses a file above the limit before it is sent", async () => {
    serve({ ...fixture("icd"), limits: { upload_bytes: 8, rows: 10, versions: 20 } });
    renderScreen();
    await screen.findByRole("heading", { level: 3, name: "Liste içe aktar" });
    choose("l.csv");
    fill("Sürüm adı (kayıtlarda görünür)", "Deneme 10");
    statement();
    fireEvent.submit(screen.getByRole("form", { name: "Liste içe aktar" }));
    expect(await screen.findByText(/Dosya çok büyük/)).toBeInTheDocument();
    expect(changes()).toEqual([]);
  });

  it("offers the mapping fields of the chosen list and fetches the WHO map on request", async () => {
    const withMap = fixture("icd-imported").versions[0]!;
    serve(fixture("icd"), { "POST icd/map/fetch": () => json({ ...withMap, id: "v3", state: "ready" }, 201) });
    renderScreen();
    await screen.findByRole("heading", { level: 3, name: "Liste içe aktar" });
    expect(screen.queryByRole("button", { name: "WHO eşlemesini indir" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Ne yüklenecek"), { target: { value: "icd11" } });
    expect(screen.getByLabelText("WHO URI sütunu")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ne yüklenecek"), { target: { value: "map" } });
    expect(screen.getByLabelText("ICD-10 kodu sütunu")).toBeInTheDocument();
    expect(screen.queryByLabelText("Sürüm adı (kayıtlarda görünür)")).toBeNull();
    expect(screen.getByText(/sha256 özeti incelenen dosyayla aynı değilse reddedilir/)).toHaveTextContent("2eb158cf2a0d…");
    fireEvent.click(screen.getByRole("button", { name: "WHO eşlemesini indir" }));
    expect(await screen.findByText(/v3 oluşturuldu \(etkin değil\)\. 12\.000 bağlantı okundu\. Listelerdeki kodlar arasında 10\.774 bağlantı kuruldu; kapsama: %95,1/)).toBeInTheDocument();
    expect(changes()[0]).toMatchObject({ method: "POST", path: "/admin/v1/icd/map/fetch", body: { base: "builtin" } });
  });

  it("says so when WHO cannot be reached from the pod", async () => {
    serve(fixture("icd"), {
      "POST icd/map/fetch": () => json({ error: { code: "icd_fetch_failed", message_tr: "WHO adresine ulaşılamadı. Dosyayı başka bir bilgisayarda indirip buradan yükleyin.", retryable: true } }, 502),
    });
    renderScreen();
    await screen.findByRole("heading", { level: 3, name: "Liste içe aktar" });
    fireEvent.change(screen.getByLabelText("Ne yüklenecek"), { target: { value: "map" } });
    fireEvent.click(screen.getByRole("button", { name: "WHO eşlemesini indir" }));
    expect(await screen.findByText(/WHO adresine ulaşılamadı/)).toBeInTheDocument();
  });
});

describe("ICD tabloları: versions and the switch", () => {
  beforeEach(() => serve(fixture("icd-imported")));

  it("lists every version with its counts, coverage and source", async () => {
    renderScreen();
    const table = await screen.findByRole("table", { name: "Tablo sürümleri" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((r) => within(r).getAllByRole("rowheader")[0]!.textContent)).toEqual([
      // The row's open button is named "Ayrıntıyı aç: …" (the prefix is for screen readers only).
      expect.stringMatching(/^Ayrıntıyı aç: v2.*ICD-10 → ICD-11 eşlemesi değişti \(temel: v1\)/),
      expect.stringMatching(/^Ayrıntıyı aç: v1.*ICD-10 listesi değişti \(temel: yerleşik\)/),
      expect.stringMatching(/^Ayrıntıyı aç: Yerleşik \(WHO ICD-11\)kurulumla gelir/),
    ]);
    expect(within(rows[0]!).getByText("%95,1 (11.160/11.735 ICD-10 kodu)")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("11.735 kod")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Deneme Yayıncı · Hastane bilgi sistemleri birimi")).toBeInTheDocument();
    expect(within(rows[0]!).queryByRole("button", { name: /Etkinleştir|Sil/ })).toBeNull(); // active
    expect(within(rows[1]!).getByRole("button", { name: /Sil/ })).toBeInTheDocument();
    expect(within(rows[2]!).queryByRole("button", { name: /Sil/ })).toBeNull(); // the built-in one stays
  });

  it("activates, rolls back and deletes, and says that the suggestions were switched off", async () => {
    serve(fixture("icd-imported"), {
      "POST icd/versions/v1/activate": () => json({ active: "v1", previous: "v2", enabled_switched_off: true }),
      "POST icd/rollback": () => json({ active: "builtin", previous: "v2", enabled_switched_off: false }),
      "DELETE icd/versions/v1": () => new Response(null, { status: 204 }),
    });
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: /Etkinleştir: v1/ }));
    expect(await screen.findByText("v1 etkinleştirildi. ICD önerileri kapatıldı; öz denetimi yeniden çalıştırın.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Önceki sürüme dön" }));
    expect(await screen.findByText("Önceki sürüme dönüldü: Yerleşik (WHO ICD-11). Öz denetimi yeniden çalıştırın.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Sil: v1/ }));
    expect(await screen.findByText("v1 silindi.")).toBeInTheDocument();
    expect(changes().map((c) => `${c.method} ${c.path}`)).toEqual([
      "POST /admin/v1/icd/versions/v1/activate",
      "POST /admin/v1/icd/rollback",
      "DELETE /admin/v1/icd/versions/v1",
    ]);
    expect(changes().every((c) => c.headers["X-CSRF"] === "csrf-deneme")).toBe(true);
  });

  it("switches the suggestions with the settings version it read", async () => {
    serve({ ...fixture("icd-imported"), enabled: false }, { "PUT settings/icd.enabled": () => json({ key: "icd.enabled", value: true, version: 8 }) });
    renderScreen();
    const on = await screen.findByRole("button", { name: "Önerileri aç" });
    expect(on).toBeEnabled();
    fireEvent.click(on);
    expect(await screen.findByText("ICD önerileri açıldı.")).toBeInTheDocument();
    expect(changes()[0]).toMatchObject({ method: "PUT", path: "/admin/v1/settings/icd.enabled", body: { value: true } });
    expect(changes()[0]!.headers["If-Match"]).toBe("7");
  });

  it("shows the server's refusal when the tables are not ready after all", async () => {
    serve(
      { ...fixture("icd-imported"), enabled: false },
      { "PUT settings/icd.enabled": () => json({ error: { code: "icd_not_ready", message_tr: "ICD önerileri açılamıyor: etkin tablolar yüklenmiş ve öz denetim geçmiş olmalı (ICD sayfası).", retryable: false } }, 409) },
    );
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: "Önerileri aç" }));
    expect(await screen.findByText(/ICD önerileri açılamıyor/)).toBeInTheDocument();
  });

  it("asks for a fresh CSRF token once when the session's was renewed", async () => {
    let first = true;
    serve(fixture("icd-imported"), {
      "POST icd/rollback": () => {
        if (!first) return json({ active: "v1", previous: "v2", enabled_switched_off: false });
        first = false;
        return json({ error: { code: "csrf_failed", message_tr: "İstek doğrulanamadı. Sayfayı yenileyin.", retryable: false } }, 403);
      },
    });
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: "Önceki sürüme dön" }));
    expect(await screen.findByText(/Önceki sürüme dönüldü: v1/)).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/admin/v1/auth/session")).toHaveLength(2);
  });
});

describe("ICD tabloları: other states", () => {
  it("says that the page belongs to the on-prem panel where the API has no such route", async () => {
    serve(fixture("icd"), { "GET icd": () => json({ error: { code: "not_found", message_tr: "Kayıt bulunamadı.", retryable: false } }, 404) });
    renderScreen();
    expect(await screen.findByText(/yalnızca kurum içi kurulumun yönetim panelinden yönetilir/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 3, name: "Liste içe aktar" })).toBeNull();
  });

  it("shows the reason and a retry when the API cannot be reached", async () => {
    serve(fixture("icd"), { "GET icd": () => json({ error: { code: "internal", message_tr: "Beklenmeyen bir hata oluştu.", retryable: true } }, 500) });
    renderScreen();
    await waitFor(() => expect(screen.getAllByText("Beklenmeyen bir hata oluştu.").length).toBeGreaterThan(0));
    expect(screen.getAllByRole("button", { name: /Tekrar dene/ }).length).toBeGreaterThan(0);
  });

  it("has its place in the sidebar", () => {
    expect(TABS.find((t) => t.id === "icd")).toEqual({ id: "icd", label: "ICD tabloları", href: "/icd" });
    const { container } = render(<NavIcon id="icd" />);
    expect(container.querySelectorAll("path")).toHaveLength(4);
  });
});

describe("ICD page wording", () => {
  const fresh = fixture("icd");
  const imported = fixture("icd-imported");

  it("states the active tables in one sentence", () => {
    expect(sentenceText(icdSentence(imported))).toBe("Etkin tablo v2: ICD-11 18.375 kod, ICD-10 11.735 kod. Öneriler açık.");
    expect(sentenceText(icdSentence({ ...fresh, active: null, versions: [] }))).toBe("Etkin bir ICD tablosu yok; önce bir ICD-11 listesi yükleyin.");
  });

  it("names what blocks the switch", () => {
    expect(enableBlocker(imported)).toBe("");
    expect(enableBlocker({ ...fresh, active: null })).toBe("Etkin bir tablo sürümü yok.");
    const inference = { ...fresh.inference, can_enable: false };
    expect(enableBlocker({ ...fresh, inference: { ...inference, reachable: false } })).toBe("Çıkarım servisine ulaşılamıyor.");
    expect(enableBlocker({ ...fresh, inference: { ...inference, in_sync: false } })).toMatch(/henüz yüklenmedi/);
    expect(enableBlocker({ ...fresh, inference: { ...inference, status: { tables: "synthetic" } } })).toMatch(/deneme amaçlı/);
  });

  it("reads the inference state without guessing", () => {
    expect(inferenceBadge(fresh.inference, false)).toEqual({ status: "neutral", label: "Tablo yok" });
    expect(inferenceBadge({ ...fresh.inference, reachable: false }, true).status).toBe("alarm");
    expect(inferenceBadge({ ...fresh.inference, in_sync: false }, true).status).toBe("waiting");
    expect(checkBadge(imported.inference).label).toBe("Öz denetim geçti");
    // A self-check of other tables does not count.
    expect(checkBadge({ ...imported.inference, in_sync: false }).label).toBe("Öz denetim çalıştırılmadı");
    expect(checkBadge({ ...fresh.inference, status: { self_check: { state: "failed", code: "no_valid_code" } } }).status).toBe("alarm");
  });

  it("words coverage, imports and roles", () => {
    expect(coverageText(null)).toBe("eşleme yok");
    expect(coverageText({ ...imported.versions[0]!.map!, coverage: null, pairs: 12000 })).toBe("12.000 bağlantı bekliyor (ICD-10 listesi yok)");
    expect(importText("icd11", fresh.versions[0]!)).toBe("18.375 kod alındı; 17.289 satır atlandı (kod olmayan, başlıksız ya da ek kod).");
    expect(importText("map", fresh.versions[0]!)).toBe("");
    expect(supplierLabel("medical_officer")).toBe("Başhekimlik");
    expect(supplierLabel("something_new")).toBe("something_new");
  });
});
