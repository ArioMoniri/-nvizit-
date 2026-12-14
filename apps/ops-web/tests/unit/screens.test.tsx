import { cleanup as cleanupScreen, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RefreshProvider } from "@/lib/useOps";
import { AccessScreen } from "@/screens/Access";
import { ApiSettingsScreen } from "@/screens/ApiSettings";
import { CapacityScreen } from "@/screens/Capacity";
import { LoadScreen } from "@/screens/Load";
import { MedlogScreen } from "@/screens/Medlog";
import { ModelsScreen } from "@/screens/Models";
import { OverviewScreen } from "@/screens/Overview";
import { PacksScreen } from "@/screens/Packs";
import { SafetyScreen } from "@/screens/Safety";
import { VoiceScreen } from "@/screens/Voice";
import { ErrorsScreen } from "@/screens/Errors";
import { envelope } from "./fixtures";
import { toFeed } from "@/components/OpsEventFeed";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/",
}));

type Variant = "ops" | "ops-empty";

/** Maps a BFF URL to the recorded fixture name. */
function fixtureName(url: URL): string {
  const path = url.pathname.replace("/bff/ops/", "");
  if (path.endsWith("/diff")) return "pack-diff";
  if (url.searchParams.get("run_id")) return "medlog-run";
  const range = url.searchParams.get("range");
  const panel = url.searchParams.get("panel");
  if (panel) return `${path}-${panel}-${range ?? "24h"}`;
  return range ? `${path}-${range}` : path.replace("/", "-");
}

let calls: Array<{ url: string; method: string; body?: unknown }> = [];

function serve(variant: Variant, overrides: Record<string, () => Response> = {}) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "https://ops.test");
      const method = init?.method ?? "GET";
      calls.push({ url: url.pathname + url.search, method, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      const name = method === "GET" ? fixtureName(url) : `${method} ${url.pathname.replace("/bff/ops/", "")}`;
      if (overrides[name]) return overrides[name]();
      if (method !== "GET") return new Response(JSON.stringify({ source: "event_store", updated_at: "2026-12-09T11:20:05Z", data: {} }), { status: 202 });
      return new Response(JSON.stringify(envelope(name, variant)), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
}

const renderScreen = (C: () => React.JSX.Element) =>
  render(
    <RefreshProvider>
      <C />
    </RefreshProvider>,
  );

beforeEach(() => serve("ops"));
afterEach(() => vi.unstubAllGlobals());

const SCREENS: Array<[string, () => React.JSX.Element, string]> = [
  ["A1", OverviewScreen, "İzleme merkezi"],
  ["A2", CapacityScreen, "Kapasite ve SLO"],
  ["A3", LoadScreen, "Hasta yükü ve tamamlama"],
  ["A4", SafetyScreen, "Güvenlik ve triyaj"],
  ["A5", MedlogScreen, "Yapay zekâ kayıtları"],
  ["A6", PacksScreen, "İçerik sürümleri"],
  ["A7", VoiceScreen, "Ses"],
  ["A8", ModelsScreen, "Modeller"],
  ["A9", AccessScreen, "Erişim"],
  ["A10", ApiSettingsScreen, "API ayarları"],
  ["A10", ErrorsScreen, "Hatalar"],
];

describe.each(SCREENS)("%s page anatomy", (_id, C, title) => {
  it("renders meta, title, focal sentence, feed and source with data", async () => {
    renderScreen(C);
    expect(screen.getByRole("heading", { level: 1, name: title })).toBeInTheDocument();
    const focal = await screen.findByRole("heading", { level: 2 });
    expect(focal.textContent?.length).toBeGreaterThan(10);
    expect(focal.textContent).toMatch(/[.]$/);
    await screen.findByRole("heading", { level: 3, name: "Olay akışı" });
    await waitFor(() => expect(screen.getAllByText(/Kaynak|Prometheus|Olay deposu|MEDLOG|Loki/).length).toBeGreaterThan(0));
    expect(document.body.textContent).toMatch(/(Pazartesi|Salı|Çarşamba|Perşembe|Cuma|Cumartesi|Pazar), 9 Aralık/);
  });

  it("stays honest with empty data", async () => {
    serve("ops-empty");
    renderScreen(C);
    const focal = await screen.findByRole("heading", { level: 2 });
    expect(focal.textContent).not.toMatch(/NaN|undefined|null/);
    expect(document.body.textContent).not.toMatch(/NaN|undefined/);
  });
});

describe("A1 İzleme merkezi", () => {
  it("states the conclusion and summarises monitors", async () => {
    renderScreen(OverviewScreen);
    await waitFor(() => expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent(/Bugün 42 önvizit tamamlandı/));
    await screen.findByText(/^\d+ OK$/, { selector: "span" });
    expect(screen.getAllByText("Alarm").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Yenile" })).toBeInTheDocument();
  });

  it("shows the empty sentence", async () => {
    serve("ops-empty");
    renderScreen(OverviewScreen);
    expect(await screen.findByRole("heading", { level: 2, name: "Bugün henüz tamamlanan önvizit yok." })).toBeInTheDocument();
  });

  it("shows the reason and retries on error", async () => {
    serve("ops", {
      "overview-day": () =>
        new Response(JSON.stringify({ error: { code: "prometheus_unreachable", message_tr: "prometheus kaynağına ulaşılamadı.", retryable: true } }), { status: 502 }),
    });
    renderScreen(OverviewScreen);
    const reasons = await screen.findAllByText("prometheus kaynağına ulaşılamadı.");
    expect(reasons.length).toBeGreaterThan(0);
    const before = calls.filter((c) => c.url.startsWith("/bff/ops/overview")).length;
    fireEvent.click(screen.getAllByRole("button", { name: "Tekrar dene" })[0]!);
    await waitFor(() => expect(calls.filter((c) => c.url.startsWith("/bff/ops/overview")).length).toBeGreaterThan(before));
  });

  it("reloads everything with the primary button", async () => {
    renderScreen(OverviewScreen);
    await waitFor(() => expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent(/Bugün 42/));
    const before = calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Yenile" }));
    await waitFor(() => expect(calls.length).toBeGreaterThan(before + 2));
  });
});

describe("A9 Erişim four-eyes", () => {
  it("approves through the BFF and shows the server's refusal", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date("2026-12-09T11:20:05Z") });
    serve("ops", {
      "POST actions/act-0193-1/approve": () =>
        new Response(JSON.stringify({ error: { code: "same_person", message_tr: "İşlemi isteyen kişi onaylayamaz.", retryable: false } }), { status: 403 }),
    });
    renderScreen(AccessScreen);
    const table = await screen.findByRole("table", { name: "Bekleyen işlemler" });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]!).getByText("06:55")).toBeInTheDocument();
    expect(within(rows[2]!).getByRole("button", { name: "Onayla" })).toBeDisabled();
    fireEvent.click(within(rows[1]!).getByRole("button", { name: "Onayla" }));
    expect(await screen.findByText("İşlemi isteyen kişi onaylayamaz.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/actions/act-0193-1/approve")).toBe(true);
    vi.useRealTimers();
  });

  it("links the quarterly CSV export", async () => {
    renderScreen(AccessScreen);
    expect(screen.getByRole("link", { name: "Gözden geçirme CSV" })).toHaveAttribute("href", "/bff/ops/access/review.csv");
  });
});

describe("A8 GPU card", () => {
  it("shows state and allows only valid actions", async () => {
    renderScreen(ModelsScreen);
    expect(await screen.findByText("GPU hazır")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Şimdi başlat" })).toBeDisabled();
    const stop = screen.getByRole("button", { name: "Şimdi kapat" });
    expect(stop).toBeEnabled();
    // One click only asks; nothing is sent until the operator confirms.
    fireEvent.click(stop);
    const confirm = screen.getByRole("group", { name: "GPU kapatılsın mı?" });
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/gpu/terminate")).toBe(false);
    fireEvent.click(within(confirm).getByRole("button", { name: "Vazgeç" }));
    expect(screen.queryByRole("group", { name: "GPU kapatılsın mı?" })).toBeNull();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Şimdi kapat" }));
    fireEvent.click(within(screen.getByRole("group", { name: "GPU kapatılsın mı?" })).getByRole("button", { name: "Evet, kapat" }));
    expect(await screen.findByText(/GPU kapatma isteği gönderildi/)).toBeInTheDocument();
    expect(screen.queryByText(/onaya gönderildi/)).toBeNull();
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/gpu/terminate")).toBe(true);
  });

  it("describes p95 headroom as a margin to the timeout, not a change over time", async () => {
    renderScreen(ModelsScreen);
    const table = await screen.findByRole("table", { name: /p95 gecikme/ });
    const sr = [...table.querySelectorAll(".ov-sr-only")].map((n) => n.textContent ?? "").join(" | ");
    expect(sr).toMatch(/zaman aşımının [\d.]+ ms altında/);
    expect(sr).not.toMatch(/azaldı|arttı/);
  });

  it("keeps the model registry table inside a scrollable region of its card", async () => {
    renderScreen(ModelsScreen);
    const region = await screen.findByRole("region", { name: "Model kaydı tablosu" });
    expect(region).toHaveClass("ops-table-scroll");
    expect(within(region).getByRole("table")).toBeInTheDocument();
  });
});

describe("A8 model registry from the server configuration", () => {
  it("shows provider, host only, model, timeout, status, usage windows and last use", async () => {
    renderScreen(ModelsScreen);
    const region = await screen.findByRole("region", { name: "Model kaydı tablosu" });
    const rows = within(region).getAllByRole("row");
    const ext = rows.find((r) => r.textContent?.includes("Çıkarım"))!;
    expect(ext.textContent).toContain("lambda_managed");
    expect(ext.textContent).toContain("managed:lambda");
    expect(ext.textContent).toContain("20.000 ms");
    expect(ext.textContent).toContain("42 / 1");
    expect(ext.textContent).toContain("2.100 / 31");
    expect(ext.textContent).toContain("2.210 ms");
    const ranker = rows.find((r) => r.textContent?.includes("Sıralayıcı"))!;
    expect(within(ranker).getByText("Hata var")).toBeInTheDocument();
    expect(ranker.textContent).toContain("panelden");
    expect(region.textContent).not.toMatch(/https?:\/\//);
    const card = region.closest("section")!;
    expect(within(card).getByText(/Son sıfırlama: .*1 Aralık.*u-ops-1 · onay u-ops-2/)).toBeInTheDocument();
  });

  it("says honestly that nothing is registered when the registry is empty", async () => {
    serve("ops-empty");
    renderScreen(ModelsScreen);
    expect(await screen.findByText(/Model kaydında hat yok/)).toBeInTheDocument();
    expect(screen.getAllByText("Son sıfırlama: hiç sıfırlanmadı").length).toBeGreaterThan(0);
  });

  it("asks for a four-eyes stats reset only after confirmation", async () => {
    renderScreen(ModelsScreen);
    const card = (await screen.findByRole("region", { name: "Model kaydı tablosu" })).closest("section")!;
    fireEvent.click(within(card).getByRole("button", { name: "İstatistikleri sıfırla" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    fireEvent.click(within(card).getByRole("button", { name: "Evet, sıfırla" }));
    expect(await within(card).findByText(/onaya gönderildi/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/stats/models/reset")).toBe(true);
  });
});

describe("A8 GPU start by one admin", () => {
  const cold = () => {
    const env = envelope("gpu") as { data: { status: Record<string, unknown> } };
    return { ...env, data: { ...env.data, status: { ...env.data.status, state: "cold", idle_terminate_at: null } } };
  };

  it("starts without a second approver and shows the audited cost estimate", async () => {
    serve("ops", {
      gpu: () => new Response(JSON.stringify(cold()), { status: 200 }),
      "POST gpu/warm": () =>
        new Response(
          JSON.stringify({
            source: "event_store",
            updated_at: "2026-12-09T11:20:05Z",
            data: { command_id: "c1", kind: "start", estimate: { usd_per_hour: 1.29, today_cost_usd: 3.48, daily_cost_cap_usd: 15 } },
          }),
          { status: 202 },
        ),
    });
    renderScreen(ModelsScreen);
    const start = await screen.findByRole("button", { name: "Şimdi başlat" });
    await waitFor(() => expect(start).toBeEnabled());
    fireEvent.click(start);
    await waitFor(() => expect(screen.getAllByRole("status").map((n) => n.textContent).join("|")).toMatch(/GPU başlatma isteği gönderildi.*\$1,29\/sa.*\$3,48.*\$15,00/));
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/gpu/warm")).toBe(true);
    expect(document.getElementById("gpu")?.textContent).not.toMatch(/dört göz|onay/);
  });

  it("does not offer a start once the daily cost cap is reached", async () => {
    const env = cold();
    (env.data.status as Record<string, unknown>).cost_cap_reached = true;
    serve("ops", { gpu: () => new Response(JSON.stringify(env), { status: 200 }) });
    renderScreen(ModelsScreen);
    expect(await screen.findByText(/Günlük maliyet sınırına ulaşıldı/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Şimdi başlat" })).toBeDisabled();
  });

  it("shows the server's cap refusal", async () => {
    serve("ops", {
      gpu: () => new Response(JSON.stringify(cold()), { status: 200 }),
      "POST gpu/warm": () =>
        new Response(JSON.stringify({ error: { code: "daily_cost_cap_reached", message_tr: "Günlük maliyet sınırına ulaşıldı; GPU bugün başlatılamaz." } }), { status: 409 }),
    });
    renderScreen(ModelsScreen);
    const start = await screen.findByRole("button", { name: "Şimdi başlat" });
    await waitFor(() => expect(start).toBeEnabled());
    fireEvent.click(start);
    expect(await screen.findByText("Günlük maliyet sınırına ulaşıldı; GPU bugün başlatılamaz.")).toBeInTheDocument();
  });
});

describe("A8 GPU schedule", () => {
  it("shows the current schedule, previews the cost and sends a four-eyes policy", async () => {
    renderScreen(ModelsScreen);
    const card = (await screen.findByRole("heading", { name: "GPU takvimi" })).closest("section")!;
    expect(within(card).getByText("Pzt, Sal, Çar, Per, Cum 08:00–17:30")).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Takvimi düzenle" }));
    expect(within(card).getByText(/47,5 sa\/hafta/)).toBeInTheDocument();
    expect(within(card).getByText(/\$61,27/)).toBeInTheDocument();
    fireEvent.change(within(card).getByLabelText("Boşta kapanma (dk)"), { target: { value: "20" } });
    fireEvent.click(within(card).getByRole("button", { name: "Onaya gönder" }));
    expect(await within(card).findByText(/onaya gönderildi/)).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT" && c.url === "/bff/ops/gpu/policy");
    expect(put?.body).toEqual({
      schedule: [{ days: ["mon", "tue", "wed", "thu", "fri"], start: "08:00", end: "17:30" }],
      idle_minutes: 20,
      daily_cost_cap_usd: 15,
    });
  });

  it("refuses a window that ends before it starts without sending", async () => {
    renderScreen(ModelsScreen);
    const card = (await screen.findByRole("heading", { name: "GPU takvimi" })).closest("section")!;
    fireEvent.click(within(card).getByRole("button", { name: "Takvimi düzenle" }));
    fireEvent.change(within(card).getByLabelText("1. pencere bitiş"), { target: { value: "07:00" } });
    fireEvent.click(within(card).getByRole("button", { name: "Onaya gönder" }));
    expect(await within(card).findByText(/bitiş saati başlangıçtan sonra olmalı/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("says there is no schedule when none is set", async () => {
    serve("ops-empty");
    renderScreen(ModelsScreen);
    const card = (await screen.findByRole("heading", { name: "GPU takvimi" })).closest("section")!;
    expect(await within(card).findByText("Takvim yok (isteğe bağlı açılır)")).toBeInTheDocument();
  });
});

describe("A7 Ses (ElevenLabs)", () => {
  it("shows the subscription usage, reset date, tier and our own counts by day", async () => {
    renderScreen(VoiceScreen);
    const card = (await screen.findByRole("heading", { name: "Ses (ElevenLabs)" })).closest("section")!;
    await within(card).findByText(/41\.250 \/ 100\.000 karakter/);
    expect(card.textContent).toContain("creator");
    expect(card.textContent).toMatch(/28 Aralık/);
    expect(card.textContent).toContain("30.305");
    expect(card.textContent).toContain("361");
    expect(within(card).getAllByRole("row").length).toBe(4);
  });

  it("keeps our records when the subscription cannot be read", async () => {
    serve("ops", {
      "voice-elevenlabs": () =>
        new Response(
          JSON.stringify({
            ...envelope("voice-elevenlabs"),
            data: { ...(envelope("voice-elevenlabs").data as object), subscription: null, subscription_error: "inference_http_503" },
          }),
          { status: 200 },
        ),
    });
    renderScreen(VoiceScreen);
    const card = (await screen.findByRole("heading", { name: "Ses (ElevenLabs)" })).closest("section")!;
    expect(await within(card).findByText(/ElevenLabs kullanım bilgisi alınamadı/)).toBeInTheDocument();
    expect(card.textContent).toContain("30.305");
  });

  it("is honest when there are no records", async () => {
    serve("ops-empty");
    renderScreen(VoiceScreen);
    const card = (await screen.findByRole("heading", { name: "Ses (ElevenLabs)" })).closest("section")!;
    expect(await within(card).findByText(/Henüz seslendirme kaydı yok/)).toBeInTheDocument();
  });
});

describe("A10 API ayarları", () => {
  it("shows only set / not set, fingerprint and who; never a key", async () => {
    renderScreen(ApiSettingsScreen);
    const table = await screen.findByRole("table", { name: /Sağlayıcı anahtarları/ });
    const el = within(table).getAllByRole("row").find((r) => r.textContent?.includes("ElevenLabs"))!;
    expect(el.textContent).toContain("Ayarlı");
    expect(el.textContent).toContain("3f9a01c2");
    expect(el.textContent).toContain("u-ops-1");
    const llm = within(table).getAllByRole("row").find((r) => r.textContent?.includes("LLM"))!;
    expect(llm.textContent).toContain("Ayarlı değil");
  });

  it("sends a write-only four-eyes key change and clears the field", async () => {
    renderScreen(ApiSettingsScreen);
    await screen.findByRole("table", { name: /Sağlayıcı anahtarları/ });
    const change = screen.getByRole("button", { name: /^Değiştir: ElevenLabs anahtarı$/ });
    // The accessible name starts with the visible word (WCAG 2.5.3, axe label-content-name-mismatch).
    expect(change.getAttribute("aria-label")).toBeNull();
    expect(change.textContent).toMatch(/^Değiştir/);
    fireEvent.click(change);
    const input = screen.getByLabelText("Yeni anahtar") as HTMLInputElement;
    expect(input.type).toBe("password");
    expect(input.getAttribute("autocomplete")).toBe("off");
    const fake = ["fake", "provider", "value", "cccc"].join("-"); // low entropy, never a real key
    fireEvent.change(input, { target: { value: fake } });
    fireEvent.click(screen.getByRole("button", { name: "Onaya gönder" }));
    expect(await screen.findByText(/onaya gönderildi/)).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT" && c.url === "/bff/ops/secrets/elevenlabs");
    expect(put?.body).toEqual({ value: fake });
    expect(document.body.textContent).not.toContain(fake);
    expect((screen.queryByLabelText("Yeni anahtar") as HTMLInputElement | null)?.value ?? "").toBe("");
  });

  it("is honest when the key store cannot be read", async () => {
    serve("ops-empty");
    renderScreen(ApiSettingsScreen);
    expect(await screen.findByText(/Anahtar deposundan bilgi yok/)).toBeInTheDocument();
  });
});

describe("short session ids", () => {
  it("shows the first 8 characters with the full id as title", async () => {
    renderScreen(SafetyScreen);
    const full = "0193a1b2-0000-7000-8000-000000000002";
    const cells = await screen.findAllByTitle(full);
    expect(cells.length).toBeGreaterThan(0);
    for (const c of cells) expect(c.textContent).toBe("0193a1b2");
    expect(document.body.textContent).not.toContain(full);
  });

  it("in the event feed", () => {
    const [ev] = toFeed([{ at: "2026-12-09T11:16:02Z", event: "red", level: "alarm", text_tr: "KIRMIZI", department: "kardiyoloji", ref: { session_id: "0193a1b2-0000-7000-8000-000000000002" } } as never]);
    const { container } = render(<div>{ev!.detail}</div>);
    expect(container.textContent).toBe("Kardiyoloji · 0193a1b2");
    expect(container.querySelector("code")).toHaveAttribute("title", "0193a1b2-0000-7000-8000-000000000002");
  });
});

describe("A4 Güvenlik: failed property and incomplete coverage", () => {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- fixture surgery on recorded JSON
  type Loose = Record<string, any>;
  function withSafety(mut: (d: Loose) => void) {
    const env = envelope<Loose>("safety-day");
    mut(env.data);
    serve("ops", { "safety-day": () => new Response(JSON.stringify(env), { status: 200, headers: { "Content-Type": "application/json" } }) });
  }

  it("a failed P-property turns the headline and card critical and closes the gate (recorded data: P15 failed, CI gate passed)", async () => {
    renderScreen(SafetyScreen);
    const h = await screen.findByRole("heading", { level: 2 });
    await waitFor(() => expect(h).toHaveTextContent(/^1 güvenlik özelliği kaldı \(P15\)\./));
    expect(document.querySelector(".ops-focal .ov-card__label")).toHaveAttribute("data-tone", "red");
    expect(screen.queryByText("Kapı açık")).toBeNull();
  });

  it("several failed properties are all named", async () => {
    withSafety((d) => {
      d.build.properties.find((p: { id: string }) => p.id === "P6").status = "fail";
    });
    renderScreen(SafetyScreen);
    const h = await screen.findByRole("heading", { level: 2 });
    await waitFor(() => expect(h).toHaveTextContent(/2 güvenlik özelliği kaldı \(P6, P15\)/));
    expect(document.querySelector(".ops-focal .ov-card__label")).toHaveAttribute("data-tone", "red");
    expect(screen.queryByText("Kapı açık")).toBeNull();
    expect(screen.getAllByText("Kapı kapalı").length).toBeGreaterThan(0);
  });

  it("lists every department from the data and does not claim 100% when one is missing", async () => {
    withSafety((d) => {
      d.under_triage.push({ session_id: "0193a1b2-0000-7000-8000-000000000010", at: "2026-12-09T10:00:00Z", rules_level: "GREEN", ek4_grade: "YELLOW", department: "noroloji" });
    });
    renderScreen(SafetyScreen);
    const table = await screen.findByRole("table", { name: "Bölümlere göre kırmızı bayrak kapsamı" });
    const rows = within(table).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toHaveLength(3);
    expect(rows.find((r) => r?.includes("Nöroloji"))).toMatch(/Ölçülmedi/);
    const h = await screen.findByRole("heading", { level: 2 });
    expect(h.textContent).toMatch(/Kırmızı bayrak kapsamı %100 değil; 1 bölüm ölçülmedi\./);
    expect(screen.queryByText("Kapı açık")).toBeNull();
  });
});

describe("A1 monitor list", () => {
  it("shows tr-TR thresholds with human labels, never PromQL or placeholders", async () => {
    renderScreen(OverviewScreen);
    const list = await screen.findByRole("list", { name: /Monitörler/ });
    const text = list.textContent ?? "";
    expect(text).toContain("eşik ≥ %99,5");
    expect(text).not.toMatch(/histogram_quantile|x > 1|y > 60|>= 99\.50%/);
    // A value is never paired with "24 saatlik veri yok".
    for (const row of within(list).getAllByRole("listitem")) {
      const t = row.textContent ?? "";
      if (/24 saatlik veri yok/.test(t)) expect(t).toMatch(/veri yok$/);
    }
    expect(text).not.toContain("24 saatlik veri yok");
  });
});

describe("A7 Ses", () => {
  it("shows the HB-C10 empty state", async () => {
    serve("ops-empty");
    renderScreen(VoiceScreen);
    expect(await screen.findByText("Henüz değerlendirme yok")).toBeInTheDocument();
  });
});

describe("A5 MEDLOG", () => {
  it("validates and opens a run_id record with ids only", async () => {
    renderScreen(MedlogScreen);
    const input = await screen.findByLabelText("run_id");
    fireEvent.change(input, { target: { value: "../x" } });
    fireEvent.click(screen.getByRole("button", { name: "Aç" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("run_id");
    fireEvent.change(input, { target: { value: "0193a1b2-0000-7000-8000-0000000000aa" } });
    fireEvent.click(screen.getByRole("button", { name: "Aç" }));
    expect((await screen.findAllByText("kardiyo.gogus_agrisi.sure", { selector: "code" })).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toContain("Hasta göğüs");
    expect(document.body.textContent).not.toMatch(/klinisyen/i);
  });
});

describe("A6 İçerik", () => {
  it("shows the diff and requests a four-eyes promotion", async () => {
    renderScreen(PacksScreen);
    expect(await screen.findByText("Çarpıntı ne kadar sürüyor?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Onay iste" }));
    expect(await screen.findByText(/Onay isteği oluşturuldu/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/packs/kardiyoloji%402.5.0/promote")).toBe(true);
  });
});

const jsonError = (status: number, error: Record<string, unknown>) => () => new Response(JSON.stringify({ error }), { status });

describe("Veri alınamadı boxes name the failing source and the reason", () => {
  it("shows the source label, a plain reason and the API error code", async () => {
    serve("ops", {
      monitors: jsonError(502, { code: "prometheus_unreachable", message_tr: "Prometheus kaynağına ulaşılamadı.", retryable: true, source: "prometheus", reason: "unreachable" }),
    });
    renderScreen(OverviewScreen);
    const card = (await screen.findByRole("heading", { level: 3, name: "Monitörler" })).closest("section")!;
    await waitFor(() => expect(within(card).getByText("Veri alınamadı")).toBeInTheDocument());
    expect(within(card).getByText("Prometheus kaynağına ulaşılamadı.")).toBeInTheDocument();
    expect(card.textContent).toContain("Kaynak: Prometheus");
    expect(card.textContent).toContain("Neden: bağlantı kurulamadı");
    expect(card.textContent).toContain("Kod: prometheus_unreachable");
  });

  it("names an internal service and its HTTP status", async () => {
    serve("ops", {
      access: jsonError(503, { code: "auth_unavailable", message_tr: "Kimlik sağlayıcısının yönetim arayüzü yanıt vermedi.", retryable: true, source: "keycloak_admin", reason: "http_404" }),
    });
    renderScreen(AccessScreen);
    await waitFor(() => expect(document.body.textContent).toContain("Kaynak: Keycloak yönetim arayüzü"));
    expect(document.body.textContent).toContain("Neden: HTTP 404 yanıtı");
    expect(document.body.textContent).toContain("Kod: auth_unavailable");
  });
});

describe("A1 system health", () => {
  it("gives every component a state, a plain reason, since-when and what to do", async () => {
    renderScreen(OverviewScreen);
    const card = (await screen.findByRole("heading", { level: 3, name: "Sistem durumu" })).closest("section")!;
    await within(card).findByText("İzleme merkezi");
    expect(card.textContent).toContain("9 çalışıyor · 2 uyarı · 1 hata");
    expect(within(card).getAllByText("Çalışıyor").length).toBeGreaterThan(0);
    expect(within(card).getAllByText("Uyarı").length).toBeGreaterThan(0);
    expect(within(card).getAllByText("Hata").length).toBeGreaterThan(0);
    const row = within(card).getByText("İzleme merkezi").closest("li")!;
    expect(row.textContent).toContain("Prometheus, İzleme merkezi servisinin ölçümlerini okuyamıyor");
    expect(row.textContent).toContain("Ne yapmalı: Servisin /metrics yolunun yanıt verdiğini");
    expect(row.textContent).toMatch(/9 Aralık 11:10'dan beri/);
    // A component whose state did not change in the whole window says "at least since".
    const api = within(card).getByText("API (hasta ve personel servisi)").closest("li")!;
    expect(api.textContent).toMatch(/en az 8 Aralık 14:20'den beri/);
  });

  it("lists firing Prometheus alerts by name with human text", async () => {
    renderScreen(OverviewScreen);
    const card = (await screen.findByRole("heading", { level: 3, name: "Etkin alarmlar" })).closest("section")!;
    await within(card).findByText("ScrapeTargetDown");
    expect(card.textContent).toContain("Prometheus, İzleme merkezi servisinin ölçümlerini okuyamıyor");
    expect(card.textContent).toContain("PlatformIdentityErrorBudgetBurnSlow");
    const pending = within(card).getByText("KeycloakAdminApiFailing").closest("li")!;
    expect(pending.textContent).toContain("Bekliyor");
    expect(card.textContent).not.toMatch(/increase\(|probe_success|\{/);
  });

  it("says honestly when nothing is known and nothing fires", async () => {
    serve("ops-empty");
    renderScreen(OverviewScreen);
    const health = (await screen.findByRole("heading", { level: 3, name: "Sistem durumu" })).closest("section")!;
    await waitFor(() => expect(health.textContent).toContain("12 bilinmiyor"));
    expect(within(health).getAllByText("Bilinmiyor").length).toBe(12);
    const alerts = (await screen.findByRole("heading", { level: 3, name: "Etkin alarmlar" })).closest("section")!;
    await waitFor(() => expect(alerts.textContent).toContain("Şu anda tetiklenmiş alarm yok."));
  });
});

describe("time-series panels", () => {
  it("draws latency, error rate and sessions with a 1 saat / 24 saat / 7 gün selector", async () => {
    renderScreen(OverviewScreen);
    await screen.findByRole("heading", { level: 3, name: "API gecikmesi" });
    await screen.findByRole("heading", { level: 3, name: "Hata oranı" });
    await screen.findByRole("heading", { level: 3, name: "Oturumlar" });
    const group = screen.getByRole("radiogroup", { name: "Grafik aralığı" });
    expect(within(group).getByRole("radio", { name: "24 saat" })).toHaveAttribute("aria-checked", "true");
    await waitFor(() => expect(calls.some((c) => c.url === "/bff/ops/timeseries?panel=api_latency&range=24h")).toBe(true));
    fireEvent.click(within(group).getByRole("radio", { name: "7 gün" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/bff/ops/timeseries?panel=api_latency&range=7d")).toBe(true));
    expect(calls.some((c) => c.url === "/bff/ops/timeseries?panel=sessions&range=7d")).toBe(true);
    await waitFor(() => expect(screen.getAllByText("p95").length).toBeGreaterThan(0));
  });

  it("shows capacity latency/error panels and load session panel", async () => {
    renderScreen(CapacityScreen);
    await screen.findByRole("heading", { level: 3, name: "API gecikmesi" });
    await screen.findByRole("heading", { level: 3, name: "Hata oranı" });
    cleanupScreen();
    renderScreen(LoadScreen);
    await screen.findByRole("heading", { level: 3, name: "Oturumlar" });
    expect(screen.getByRole("radiogroup", { name: "Grafik aralığı" })).toBeInTheDocument();
  });

  it("has honest empty states", async () => {
    serve("ops-empty");
    renderScreen(OverviewScreen);
    await waitFor(() => expect(document.body.textContent).toContain("Bu aralıkta API isteği ölçülmedi"));
    expect(document.body.textContent).toContain("Bu aralıkta oturum ölçümü yok");
  });
});

describe("A10 Hatalar", () => {
  it("lists recent issues with count, first/last seen, level, service, release and a link out", async () => {
    renderScreen(ErrorsScreen);
    const table = await screen.findByRole("table", { name: "Son hatalar" });
    const rows = within(table).getAllByRole("row");
    expect(rows.length).toBe(3);
    expect(rows[1]!.textContent).toContain("KeyError");
    expect(rows[1]!.textContent).toContain("14");
    expect(rows[1]!.textContent).toContain("api");
    expect(rows[1]!.textContent).toContain("6934160");
    expect(rows[1]!.textContent).toContain("Hata");
    expect(rows[2]!.textContent).toContain("Uyarı");
    expect(within(rows[1]!).getByRole("link", { name: /KeyError/ })).toHaveAttribute("href", "https://glitchtip.example.test/onvizit/issues/101");
    expect(screen.getByRole("link", { name: "GlitchTip'te aç" })).toHaveAttribute("href", "https://glitchtip.example.test/onvizit/issues");
  });

  it("says there are no errors when the list is empty", async () => {
    serve("ops-empty");
    renderScreen(ErrorsScreen);
    expect(await screen.findByRole("heading", { level: 2, name: "Son kayıtlarda hata yok." })).toBeInTheDocument();
  });

  it("says when GlitchTip is not configured", async () => {
    serve("ops", {
      errors: () => new Response(JSON.stringify({ source: "glitchtip", updated_at: "2026-12-09T11:20:05Z", data: { configured: false, issues: [], link: null } }), { status: 200 }),
    });
    renderScreen(ErrorsScreen);
    expect(await screen.findByRole("heading", { level: 2, name: "Hata izleme bağlantısı kurulmamış." })).toBeInTheDocument();
    expect(document.body.textContent).toContain("GLITCHTIP_API_TOKEN");
  });
});
