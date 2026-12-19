import { loadRuntimeConfig, resetRuntimeConfig } from "@onvizit/ui/runtime";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoginCard, LoginScreen } from "@/components/LoginCard";
import { SessionShell } from "@/components/SessionShell";
import { opsUrl } from "@/lib/useOps";

/** Static build (no Node server): session, login reason and API base are all resolved in the browser. */
let search = "";
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => "/",
}));

const HERE = { protocol: "http:", hostname: "ops.test", origin: "http://ops.test:8444" };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const configure = (cfg: unknown) => loadRuntimeConfig((async () => json(cfg)) as unknown as typeof fetch, HERE);

afterEach(() => {
  cleanup();
  resetRuntimeConfig();
  vi.unstubAllGlobals();
  search = "";
});

describe("opsUrl", () => {
  it("stays a same-origin path without a runtime config", () => {
    expect(opsUrl("health")).toBe("/bff/ops/health");
  });

  it("follows the configured API base", async () => {
    await configure({ api_port: 18081 });
    expect(opsUrl("overview", { range: "day" })).toBe("http://ops.test:18081/bff/ops/overview?range=day");
  });
});

describe("SessionShell", () => {
  it("asks the gateway who is signed in and shows the console", async () => {
    const f = vi.fn(async () => json({ name: "Operatör Deneme", roles: ["platform_operator"] }));
    vi.stubGlobal("fetch", f);
    render(
      <SessionShell>
        <p>ekran</p>
      </SessionShell>,
    );
    expect(screen.queryByText("ekran")).toBeNull();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    expect(screen.getByText("Operatör Deneme")).toBeTruthy();
    expect(screen.getByText("Platform operatörü")).toBeTruthy();
    expect(f).toHaveBeenCalledWith("/bff/session", expect.objectContaining({ cache: "no-store", credentials: "same-origin" }));
  });

  it("sends a visitor without a session to the login page and renders nothing of the console", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ error: { code: "unauthorized" } }, 401)));
    const assign = vi.fn();
    render(
      <SessionShell navigate={assign}>
        <p>ekran</p>
      </SessionShell>,
    );
    await waitFor(() => expect(assign).toHaveBeenCalledTimes(1));
    expect(String(assign.mock.calls[0]?.[0])).toMatch(/^\/giris\/\?neden=sure&geri=/);
    expect(screen.queryByText("ekran")).toBeNull();
  });

  it.each([
    ["a server error", async () => json({}, 503)],
    ["an unreachable gateway", async () => Promise.reject(new TypeError("down"))],
    ["a body without a name", async () => json({ roles: [] })],
  ])("shows a retry message on %s, never the console", async (_n, f) => {
    vi.stubGlobal("fetch", vi.fn(f));
    render(
      <SessionShell>
        <p>ekran</p>
      </SessionShell>,
    );
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByRole("button", { name: "Yeniden dene" })).toBeTruthy();
    expect(screen.queryByText("ekran")).toBeNull();
  });
});

describe("login page", () => {
  it("LoginCard links to the BFF login with the return path", () => {
    render(<LoginCard reason={undefined} back="/kapasite" />);
    expect(screen.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" }).getAttribute("href")).toBe("/bff/auth/login?geri=%2Fkapasite");
  });

  it("LoginScreen reads the reason and a safe return path from the address", async () => {
    await configure({ api_base: "/admin" });
    search = "neden=sure&geri=https://evil.test/";
    render(<LoginScreen />);
    expect(screen.getByRole("alert").textContent).toContain("Oturumunuz sona erdi");
    expect(screen.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" }).getAttribute("href")).toBe("/admin/bff/auth/login?geri=%2F");
  });
});
