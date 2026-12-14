import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TABS } from "@/components/Shell";
import { RefreshProvider } from "@/lib/useOps";
import { ResearchScreen } from "@/screens/Research";
import { OPS_ROLES, rolesFromAccessToken } from "@/server/claims";
import { roleLabel } from "@/lib/labels";
import { envelope } from "./fixtures";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/arastirma",
}));

const RID = "0b7f6a1e-4c1d-4a8e-9f3e-2d6c5b4a3f21";
type Handler = (url: URL) => Response | undefined;
let calls: string[] = [];

function serve(variant: "ops" | "ops-empty", handler: Handler = () => undefined, research?: unknown) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input, "https://ops.test");
      calls.push(url.pathname);
      const own = handler(url);
      if (own) return own;
      const path = url.pathname.replace("/bff/ops/", "");
      const body = path === "research" && research ? research : envelope(path === "research" ? "research" : "events", variant);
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

beforeEach(() => serve("ops"));
afterEach(() => vi.unstubAllGlobals());

describe("Araştırma screen", () => {
  it("is in the navigation and there is no separate researcher role (research is the admin panel)", () => {
    expect(TABS.find((t) => t.id === "arastirma")?.href).toBe("/arastirma");
    const tok = (roles: string[]) => `h.${Buffer.from(JSON.stringify({ realm_access: { roles } })).toString("base64url")}.s`;
    expect(rolesFromAccessToken(tok(["researcher"]))).toEqual([]);
    expect(rolesFromAccessToken(tok(["platform_operator", "researcher"]))).toEqual(["platform_operator"]);
    expect(OPS_ROLES).not.toContain("researcher");
    expect(roleLabel("researcher")).toBe("researcher");
  });

  it("says that only the admin role reads transcripts and clips", async () => {
    renderScreen();
    await screen.findByRole("table", { name: "Araştırma kayıtları" });
    expect(document.body.textContent).toMatch(/yalnızca platform operatörü rolüne açılır/);
    expect(document.body.textContent).not.toMatch(/araştırmacı/i);
  });

  it("shows counts, consent version, redactions and retention without identifiers", async () => {
    renderScreen();
    expect(screen.getByRole("heading", { level: 1, name: "Araştırma" })).toBeInTheDocument();
    const focal = await screen.findByRole("heading", { level: 2 });
    expect(focal.textContent).toMatch(/2 araştırma kaydı/);
    const table = await screen.findByRole("table", { name: "Araştırma kayıtları" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]!).getByText("r1")).toBeInTheDocument();
    expect(within(rows[1]!).getByText(/Ses dönüştürüldü/)).toBeInTheDocument();
    expect(within(rows[1]!).getByText(/Hasta kimliği 2/)).toBeInTheDocument();
    expect(within(rows[1]!).getByText("9 Aralık 2027")).toBeInTheDocument();
    expect(within(rows[2]!).getByText(/Ses kaydı yok/)).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Güne göre kayıtlar" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Bölüme göre kayıtlar" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Dile göre kayıtlar" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/protokol|session_id/i);
  });

  it("says honestly when there is no record", async () => {
    serve("ops-empty");
    renderScreen();
    // the focal sentence and the records card both say it
    expect((await screen.findAllByText("Henüz araştırma kaydı yok.")).length).toBe(2);
  });

  it("reports records without valid consent as errors and lists nothing", async () => {
    const base = envelope<Record<string, unknown>>("research");
    const broken = {
      ...base,
      data: {
        ...base.data,
        items: [],
        errors: [
          { code: "consent_count_mismatch", records: 3, active_consents: 2 },
          { code: "unexpected_object", research_id: RID },
        ],
      },
    };
    serve("ops", () => undefined, broken);
    renderScreen();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/3 kayıt, 2 geçerli araştırma onayı/);
    expect(alert.textContent).toMatch(/beklenmeyen dosya/);
    expect(screen.queryByRole("table", { name: "Araştırma kayıtları" })).not.toBeInTheDocument();
  });

  it("reads the anonymised transcript on request", async () => {
    serve("ops", (url) =>
      url.pathname.endsWith("/transcript")
        ? new Response(
            JSON.stringify({ research_id: RID, language: "tr", narrative: ["[AD] göğüs ağrısı"], free_text_answers: { notes: "geceleri" }, summary_text: null }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          )
        : undefined,
    );
    renderScreen();
    const table = await screen.findByRole("table", { name: "Araştırma kayıtları" });
    expect(calls.some((c) => c.endsWith("/transcript"))).toBe(false);
    fireEvent.click(within(table).getAllByRole("button", { name: /Dökümü oku/ })[0]!);
    expect(await screen.findByText("[AD] göğüs ağrısı")).toBeInTheDocument();
    expect(calls).toContain(`/bff/ops/research/${RID}/transcript`);
  });

  it("shows the refusal when the user is not the admin", async () => {
    serve("ops", (url) =>
      url.pathname.includes(`/research/${RID}/`)
        ? new Response(JSON.stringify({ error: { code: "forbidden", message_tr: "Bu işlem için yetkiniz yok.", retryable: false } }), { status: 403 })
        : undefined,
    );
    renderScreen();
    const table = await screen.findByRole("table", { name: "Araştırma kayıtları" });
    fireEvent.click(within(table).getAllByRole("button", { name: /Dinle/ })[0]!);
    expect(await screen.findByText("Bu işlem için yetkiniz yok.")).toBeInTheDocument();
  });

  it("plays a voice-converted clip only when asked", async () => {
    const createObjectURL = vi.fn(() => "blob:clip");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() }));
    serve("ops", (url) =>
      url.pathname.endsWith("/audio/1") ? new Response(new Uint8Array([73, 68, 51]), { status: 200, headers: { "Content-Type": "audio/mpeg" } }) : undefined,
    );
    renderScreen();
    const table = await screen.findByRole("table", { name: "Araştırma kayıtları" });
    expect(calls.some((c) => c.includes("/audio/"))).toBe(false);
    fireEvent.click(within(table).getAllByRole("button", { name: /Dinle/ })[0]!);
    const player = await screen.findByLabelText(/Anonimleştirilmiş ses/);
    expect(player.getAttribute("src")).toBe("blob:clip");
    expect(calls).toContain(`/bff/ops/research/${RID}/audio/1`);
  });
});
