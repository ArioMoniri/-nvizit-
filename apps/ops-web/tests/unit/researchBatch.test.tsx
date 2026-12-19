import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RefreshProvider } from "@/lib/useOps";
import { ResearchScreen } from "@/screens/Research";
import { envelope } from "./fixtures";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/arastirma",
}));

const RID = "0b7f6a1e-4c1d-4a8e-9f3e-2d6c5b4a3f21";
const RID2 = "5c2e9d4b-8a7f-4e1c-b3d2-1f0e9a8b7c6d";
const ZIP = () =>
  new Response(new Uint8Array([80, 75, 3, 4]), {
    status: 200,
    headers: { "Content-Type": "application/zip", "Content-Disposition": 'attachment; filename="onvizit-arastirma-20261219-101500.zip"' },
  });

type Post = { path: string; body: unknown };
let posts: Post[] = [];
let saved: Array<{ href: string; download: string }> = [];

/** The corpus from the recorded fixture; POSTs (the batch download) are answered by `batch`. */
function serve(batch: () => Response = ZIP, patch: Record<string, unknown> = {}) {
  posts = [];
  const base = envelope<Record<string, unknown>>("research");
  const research = { ...base, data: { ...base.data, ...patch } };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "https://ops.test");
      if (init?.method === "POST") {
        posts.push({ path: url.pathname, body: JSON.parse(String(init.body)) });
        return batch();
      }
      // the shell's event feed is fetched beside the corpus
      const body = url.pathname.endsWith("/research") ? research : envelope("events");
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
}

const renderScreen = () =>
  render(
    <RefreshProvider>
      <ResearchScreen />
    </RefreshProvider>,
  );

beforeEach(() => {
  serve();
  saved = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:arsiv"), revokeObjectURL: vi.fn() }));
  // jsdom does not navigate: record what the browser would have saved
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push({ href: this.getAttribute("href") ?? "", download: this.download });
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const table = () => screen.findByRole("table", { name: "Araştırma kayıtları" });
const selectedButton = () => screen.getByRole("button", { name: /Seçilenleri indir/ });

describe("Araştırma: toplu indirme", () => {
  it("downloads the selected records as one archive", async () => {
    renderScreen();
    const t = await table();
    expect(selectedButton()).toBeDisabled();
    expect(posts).toEqual([]);
    fireEvent.click(within(t).getByRole("checkbox", { name: `Kaydı seç ${RID}` }));
    fireEvent.click(within(t).getByRole("checkbox", { name: `Kaydı seç ${RID2}` }));
    expect(selectedButton()).toHaveTextContent("Seçilenleri indir (2)");
    fireEvent.click(selectedButton());
    expect(await screen.findByText(/Arşiv indirildi/)).toBeInTheDocument();
    expect(posts).toEqual([{ path: "/bff/ops/research/batch", body: { research_ids: [RID, RID2] } }]);
    expect(saved).toEqual([{ href: "blob:arsiv", download: "onvizit-arastirma-20261219-101500.zip" }]);
  });

  it("selects and clears every listed record at once", async () => {
    renderScreen();
    const t = await table();
    const all = within(t).getByRole("checkbox", { name: "Tüm kayıtları seç" });
    fireEvent.click(all);
    expect(selectedButton()).toHaveTextContent("Seçilenleri indir (2)");
    expect(within(t).getByRole("checkbox", { name: `Kaydı seç ${RID}` })).toBeChecked();
    fireEvent.click(all);
    expect(selectedButton()).toBeDisabled();
    expect(within(t).getByRole("checkbox", { name: `Kaydı seç ${RID2}` })).not.toBeChecked();
  });

  it("downloads a date range", async () => {
    renderScreen();
    await table();
    const range = screen.getByRole("button", { name: "Tarih aralığını indir" });
    expect(range).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Başlangıç tarihi"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("Bitiş tarihi"), { target: { value: "2026-12-09" } });
    fireEvent.click(range);
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(posts).toEqual([{ path: "/bff/ops/research/batch", body: { date_from: "2026-12-01", date_to: "2026-12-09" } }]);
  });

  it("does not ask for a range that ends before it starts", async () => {
    renderScreen();
    await table();
    fireEvent.change(screen.getByLabelText("Başlangıç tarihi"), { target: { value: "2026-12-09" } });
    fireEvent.change(screen.getByLabelText("Bitiş tarihi"), { target: { value: "2026-12-01" } });
    expect(screen.getByRole("button", { name: "Tarih aralığını indir" })).toBeDisabled();
    expect(screen.getByText(/Bitiş tarihi başlangıçtan önce olamaz/)).toBeInTheDocument();
  });

  it("says the limit and does not send a selection above it", async () => {
    serve(ZIP, { batch_max_records: 1 });
    renderScreen();
    const t = await table();
    expect(document.body.textContent).toMatch(/Tek seferde en çok 1 kayıt/);
    fireEvent.click(within(t).getByRole("checkbox", { name: "Tüm kayıtları seç" }));
    expect(selectedButton()).toBeDisabled();
    expect(screen.getByRole("status").textContent).toMatch(/2 kayıt seçildi; tek seferde en çok 1 kayıt indirilebilir/);
    expect(posts).toEqual([]);
  });

  it("shows the server's refusal (limit, empty range, not the admin)", async () => {
    const message = "Tek seferde en çok 200 kayıt indirilebilir; seçiminizde 412 kayıt var. Seçimi ya da tarih aralığını daraltın.";
    serve(() => new Response(JSON.stringify({ error: { code: "research_batch_too_large", message_tr: message, retryable: false } }), { status: 413 }));
    renderScreen();
    await table();
    fireEvent.change(screen.getByLabelText("Başlangıç tarihi"), { target: { value: "2026-01-01" } });
    fireEvent.change(screen.getByLabelText("Bitiş tarihi"), { target: { value: "2026-12-09" } });
    fireEvent.click(screen.getByRole("button", { name: "Tarih aralığını indir" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(saved).toEqual([]);
  });

  it("offers no download when there is nothing to list", async () => {
    serve(ZIP, { items: [], totals: { records: 0, with_audio: 0, with_passage: 0 } });
    renderScreen();
    expect((await screen.findAllByText("Henüz araştırma kaydı yok.")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /Seçilenleri indir/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tarih aralığını indir" })).not.toBeInTheDocument();
  });
});
