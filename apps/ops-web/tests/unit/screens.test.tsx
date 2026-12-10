import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RefreshProvider } from "@/lib/useOps";
import { AccessScreen } from "@/screens/Access";
import { CapacityScreen } from "@/screens/Capacity";
import { LoadScreen } from "@/screens/Load";
import { MedlogScreen } from "@/screens/Medlog";
import { ModelsScreen } from "@/screens/Models";
import { OverviewScreen } from "@/screens/Overview";
import { PacksScreen } from "@/screens/Packs";
import { SafetyScreen } from "@/screens/Safety";
import { VoiceScreen } from "@/screens/Voice";
import { envelope } from "./fixtures";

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
  return range ? `${path}-${range}` : path.replace("/", "-");
}

let calls: Array<{ url: string; method: string }> = [];

function serve(variant: Variant, overrides: Record<string, () => Response> = {}) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "https://ops.test");
      const method = init?.method ?? "GET";
      calls.push({ url: url.pathname + url.search, method });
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
    expect(screen.getByRole("button", { name: "Başlat" })).toBeDisabled();
    const stop = screen.getByRole("button", { name: "Kapat" });
    expect(stop).toBeEnabled();
    fireEvent.click(stop);
    expect(await screen.findByText("GPU kapatma isteği gönderildi.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url === "/bff/ops/gpu/terminate")).toBe(true);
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
