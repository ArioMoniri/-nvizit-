import { resetRuntimeConfig } from "@onvizit/ui/runtime";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AdminApiError, adminApi, lastActivityAt, onSignedOut, resetAdminApi, signInPath, type SessionInfo, type SettingsDoc } from "@/lib/adminApi";
import { detectAuthMode, resetAuthMode } from "@/onprem/authMode";
import { errorText, I18nProvider, MESSAGES, translate, type MessageKey } from "@/onprem/i18n";
import { pageAt, pagesFor } from "@/onprem/nav";
import { ConsoleOrPanel, LoginOrSignIn } from "@/onprem/Panel";
import { PanelShell } from "@/onprem/session";
import { groupByPage, inputKind, nullable, parseDraft, toDraft } from "@/onprem/settingsModel";
import { returnTarget, SignIn } from "@/onprem/SignIn";
import { AccountsScreen } from "@/screens/onprem/Accounts";
import { SettingsScreen } from "@/screens/onprem/Settings";

/** The on-prem admin panel: API client, sign-in, shell, settings and accounts. Accounts and passwords are made up. */
let search = "";
let pathname = "/ayarlar/";
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => pathname,
}));

const SETTINGS = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/onprem/settings.json"), "utf8")) as SettingsDoc;
const PASSWORD = "deneme parolasi bir iki";
const CSRF = "c".repeat(64);
const SESSION: SessionInfo = {
  sub: "11111111-1111-4111-8111-111111111111",
  username: "yonetici-a",
  roles: ["platform_operator"],
  status: "ok",
  csrf_token: CSRF,
  idle_expires_at: "2026-12-19T09:30:00+00:00",
  expires_at: "2026-12-19T17:00:00+00:00",
  idle_timeout_s: 1800,
  expires_in_s: 28800,
  two_person_approval: false,
  scheme: "https",
  warnings: [],
};
const INFO = { scheme: "https" as const, warnings: [] };

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
const refused = (status: number, code: string, headers: Record<string, string> = {}) => json({ error: { code, message_tr: `sunucu: ${code}`, retryable: false } }, status, headers);
type Route = (init: RequestInit & { headers: Record<string, string> }, url: string) => Response | Promise<Response>;

/** A fetch that answers by "METHOD /path" and records every call. */
function api(routes: Record<string, Route | Response>) {
  const calls: Array<{ key: string; headers: Record<string, string>; body: unknown }> = [];
  const f = vi.fn(async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace("/admin/v1", "")}`;
    const headers = (init.headers ?? {}) as Record<string, string>;
    calls.push({ key, headers, body: typeof init.body === "string" ? JSON.parse(init.body) : undefined });
    const route = routes[key];
    if (!route) return refused(404, "not_found");
    return route instanceof Response ? route.clone() : route({ ...init, headers }, url);
  });
  vi.stubGlobal("fetch", f);
  return calls;
}

beforeEach(() => {
  resetAdminApi();
  resetAuthMode();
  search = "";
  pathname = "/ayarlar/";
  window.localStorage.clear();
});
afterEach(() => {
  resetRuntimeConfig();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("adminApi", () => {
  it("sends the session's CSRF value on every state change and never stores a token", async () => {
    const calls = api({
      "POST /auth/login": json({ status: "ok", csrf_token: CSRF }),
      "PUT /settings/voice.rate_default": json({ key: "voice.rate_default", value: 1.4, version: 8 }),
      "GET /settings": json(SETTINGS),
    });
    await adminApi.signIn("yonetici-a", PASSWORD, "123456");
    expect(calls[0]).toMatchObject({ key: "POST /auth/login", body: { username: "yonetici-a", password: PASSWORD, code: "123456" } });
    expect(calls[0]!.headers["X-CSRF"]).toBeUndefined();
    await adminApi.settings.write("voice.rate_default", 1.4, 7);
    expect(calls[1]!.headers).toMatchObject({ "X-CSRF": CSRF, "If-Match": "7", "Content-Type": "application/json" });
    await adminApi.settings.read();
    expect(calls[2]!.headers["X-CSRF"]).toBeUndefined();
    expect(JSON.stringify([Object.entries(window.localStorage), Object.entries(window.sessionStorage), document.cookie])).not.toContain(CSRF);
    expect(lastActivityAt()).toBeGreaterThan(0);
  });

  it("reads the CSRF value again after a reload before the first state change", async () => {
    const calls = api({ "GET /auth/session": json(SESSION), "POST /accounts": json({ status: "applied", account: {} }, 201) });
    await adminApi.accounts.create("denetci-a", ["auditor"]);
    expect(calls.map((c) => c.key)).toEqual(["GET /auth/session", "POST /accounts"]);
    expect(calls[1]!.headers["X-CSRF"]).toBe(CSRF);
  });

  it("takes the new CSRF value and tries once more when the session was replaced in another tab", async () => {
    let n = 0;
    const calls = api({
      "GET /auth/session": () => json({ ...SESSION, csrf_token: n === 0 ? "a".repeat(64) : CSRF }),
      "POST /accounts": (init) => {
        n += 1;
        return init.headers["X-CSRF"] === CSRF ? json({ status: "applied", account: {} }, 201) : refused(403, "csrf_failed");
      },
    });
    await adminApi.accounts.create("denetci-a", ["auditor"]);
    expect(calls.map((c) => c.key)).toEqual(["GET /auth/session", "POST /accounts", "GET /auth/session", "POST /accounts"]);
  });

  it("runs the signed-out handler on a 401 and rejects with the API's code", async () => {
    api({ "GET /settings": refused(401, "session_expired") });
    const handler = vi.fn();
    onSignedOut(handler);
    await expect(adminApi.settings.read()).rejects.toMatchObject({ status: 401, code: "session_expired" });
    expect(handler).toHaveBeenCalledWith("expired");
  });

  it("does not treat a refused sign-in as a lost session", async () => {
    api({ "POST /auth/login": refused(401, "invalid_credentials"), "GET /auth/session": refused(401, "unauthorized") });
    const handler = vi.fn();
    onSignedOut(handler);
    await expect(adminApi.signIn("yonetici-a", "yanlis-bir-deneme-parolasi")).rejects.toMatchObject({ code: "invalid_credentials" });
    expect(await adminApi.currentSession()).toBeNull();
    expect(handler).not.toHaveBeenCalled();
  });

  it("maps failures to closed codes: throttle with its wait, a gateway page, no network", async () => {
    api({
      "POST /auth/login": refused(429, "too_many_attempts", { "Retry-After": "900" }),
      "GET /accounts": new Response("<html>bad gateway</html>", { status: 502 }),
    });
    await expect(adminApi.signIn("a", "b")).rejects.toMatchObject({ code: "too_many_attempts", retryAfterS: 900 });
    await expect(adminApi.accounts.list()).rejects.toMatchObject({ code: "http_502", retryable: true });
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("down"))));
    await expect(adminApi.authInfo()).rejects.toMatchObject({ status: 0, code: "network" });
  });

  it("signs out with the CSRF value even after a reload, and a missing session is not an error", async () => {
    const calls = api({ "GET /auth/session": json(SESSION), "POST /auth/logout": new Response(null, { status: 204 }) });
    await adminApi.signOut();
    expect(calls.map((c) => c.key)).toEqual(["GET /auth/session", "POST /auth/logout"]);
    expect(calls[1]!.headers["X-CSRF"]).toBe(CSRF);
    api({ "GET /auth/session": refused(401, "unauthorized") });
    await expect(adminApi.signOut()).resolves.toBeUndefined();
  });

  it("builds the sign-in address that remembers the page", () => {
    expect(signInPath("sure", "/hesaplar/?x=1")).toBe("/giris/?neden=sure&geri=%2Fhesaplar%2F%3Fx%3D1");
    expect(signInPath("cikis")).toBe("/giris/?neden=cikis");
    expect(signInPath("sure", "/giris/")).toBe("/giris/?neden=sure");
    expect(returnTarget("/hesaplar/")).toBe("/hesaplar/");
    for (const bad of ["//baska.example", "https://baska.example", "/giris/?geri=/", "/admin/v1/auth/logout", null]) expect(returnTarget(bad)).toBe("/");
  });
});

describe("i18n", () => {
  it("has every text in both languages with the same variables", () => {
    for (const key of Object.keys(MESSAGES.tr) as MessageKey[]) {
      const vars = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      expect(MESSAGES.en[key], key).toBeTruthy();
      expect(vars(MESSAGES.en[key]), key).toEqual(vars(MESSAGES.tr[key]));
    }
  });

  it("explains a refused sign-in from the closed code, in the chosen language", () => {
    const t = (lang: "tr" | "en") => (key: MessageKey, vars?: Record<string, string | number>) => translate(lang, key, vars);
    expect(errorText(t("tr"), "tr", new AdminApiError(401, "invalid_credentials"))).toContain("15 dakika kilitlenir");
    expect(errorText(t("en"), "en", new AdminApiError(429, "too_many_attempts", { retryAfterS: 840 }))).toBe("Too many wrong attempts. Sign-in is held back for 14 minutes; try again after that.");
    expect(errorText(t("tr"), "tr", new AdminApiError(429, "too_many_attempts"))).toContain("biraz sonra");
    // A code this build does not know: the API's sentence in Turkish, the code in English.
    const unknown = new AdminApiError(409, "new_rule", { serverMessage: "Sunucunun cümlesi." });
    expect(errorText(t("tr"), "tr", unknown)).toBe("Sunucunun cümlesi.");
    expect(errorText(t("en"), "en", unknown)).toBe("The action could not be completed (new_rule).");
  });
});

describe("sign-in mode", () => {
  it("is local only when the API answers the info question well", async () => {
    api({ "GET /auth/info": json({ scheme: "http", warnings: [{ code: "plain_http", message_tr: "x" }] }) });
    expect(await detectAuthMode()).toEqual({ mode: "local", info: { scheme: "http", warnings: [{ code: "plain_http", message_tr: "x" }] } });
    for (const answer of [json({ name: "x", roles: [] }), refused(404, "not_found"), refused(401, "unauthorized"), new Response("<html>", { status: 404 })]) {
      resetAuthMode();
      api({ "GET /auth/info": answer });
      expect(await detectAuthMode()).toEqual({ mode: "bff" });
    }
  });

  it("keeps the console's identity-server flow where there are no local accounts", async () => {
    const f = vi.fn(async (url: string) => {
      if (url === "/runtime-config.json") return json({ api_base: "", api_port: null });
      if (url === "/bff/session") return json({ name: "Operatör Deneme", roles: ["platform_operator"] });
      return new Response("<html>", { status: 404 });
    });
    vi.stubGlobal("fetch", f);
    pathname = "/";
    render(
      <ConsoleOrPanel>
        <p>ekran</p>
      </ConsoleOrPanel>,
    );
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    expect(screen.getByText("Operatör Deneme")).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "İzleme merkezi bölümleri" })).toBeTruthy();
  });

  it("shows the sign-in form on the pod and the security-key link elsewhere", async () => {
    api({ "GET /auth/info": json(INFO), "GET /auth/session": refused(401, "unauthorized") });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => (url === "/runtime-config.json" ? json({}) : url.endsWith("/auth/info") ? json(INFO) : refused(401, "unauthorized"))),
    );
    const { unmount } = render(<LoginOrSignIn />);
    await waitFor(() => expect(screen.getByLabelText("Kullanıcı adı")).toBeTruthy());
    expect(screen.queryByRole("link", { name: "Güvenlik anahtarıyla giriş yap" })).toBeNull();
    unmount();
    resetAuthMode();
    resetRuntimeConfig();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (url === "/runtime-config.json" ? json({}) : new Response("<html>", { status: 404 }))));
    render(<LoginOrSignIn />);
    await waitFor(() => expect(screen.getByRole("link", { name: "Güvenlik anahtarıyla giriş yap" })).toBeTruthy());
  });
});

function renderSignIn(navigate = vi.fn()) {
  render(
    <I18nProvider initial="tr">
      <SignIn info={INFO} navigate={navigate} />
    </I18nProvider>,
  );
  return navigate;
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("SignIn", () => {
  it("asks for the password, then the code, and sends both in one request", async () => {
    const calls = api({ "GET /auth/session": refused(401, "unauthorized"), "POST /auth/login": json({ status: "ok", csrf_token: CSRF }) });
    search = "geri=%2Fhesaplar%2F&neden=sure";
    const navigate = renderSignIn();
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Giriş" })).toBeTruthy());
    expect(screen.getByRole("status").textContent).toContain("Oturumunuz sona erdi");
    type("Kullanıcı adı", " Yonetici-A ");
    type("Şifre", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Devam" }));
    expect(screen.getByRole("heading", { level: 1, name: "Tek kullanımlık kod" })).toBeTruthy();
    expect(calls.some((c) => c.key === "POST /auth/login")).toBe(false);
    const code = screen.getByLabelText("6 haneli kod") as HTMLInputElement;
    expect(code.getAttribute("autocomplete")).toBe("one-time-code");
    expect(code.getAttribute("inputmode")).toBe("numeric");
    type("6 haneli kod", "12a3 456");
    expect(code.value).toBe("123456");
    fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/hesaplar/"));
    expect(calls.find((c) => c.key === "POST /auth/login")!.body).toEqual({ username: "Yonetici-A", password: PASSWORD, code: "123456" });
  });

  it("gives one answer to every refusal, clears the password and announces it", async () => {
    api({ "GET /auth/session": refused(401, "unauthorized"), "POST /auth/login": refused(401, "invalid_credentials") });
    renderSignIn();
    await waitFor(() => expect(screen.getByLabelText("Kullanıcı adı")).toBeTruthy());
    type("Kullanıcı adı", "olmayan-hesap");
    type("Şifre", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Devam" }));
    // The code step is shown for any username: the page does not know which accounts exist.
    type("6 haneli kod", "123456");
    fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(MESSAGES.tr["err.invalid_credentials"]);
    await waitFor(() => expect(document.activeElement).toBe(alert));
    expect((screen.getByLabelText("Şifre") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("Kullanıcı adı") as HTMLInputElement).value).toBe("olmayan-hesap");
  });

  it("says how long sign-in is held back", async () => {
    api({ "GET /auth/session": refused(401, "unauthorized"), "POST /auth/login": refused(429, "too_many_attempts", { "Retry-After": "900" }) });
    renderSignIn();
    await waitFor(() => expect(screen.getByLabelText("Kullanıcı adı")).toBeTruthy());
    type("Kullanıcı adı", "yonetici-a");
    type("Şifre", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Devam" }));
    type("6 haneli kod", "123456");
    fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
    expect((await screen.findByRole("alert")).textContent).toContain("15 dakika süreyle durduruldu");
  });

  it("checks the fields before anything is sent", async () => {
    const calls = api({ "GET /auth/session": refused(401, "unauthorized") });
    renderSignIn();
    await waitFor(() => expect(screen.getByLabelText("Kullanıcı adı")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Devam" }));
    expect(screen.getByRole("alert").textContent).toBe("Kullanıcı adınızı yazın.");
    type("Kullanıcı adı", "yonetici-a");
    type("Şifre", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Devam" }));
    type("6 haneli kod", "123");
    fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
    expect(screen.getByRole("alert").textContent).toBe("Kod 6 rakamdan oluşur.");
    expect(calls.map((c) => c.key)).toEqual(["GET /auth/session"]);
  });

  it("first sign-in: shows the setup key as a QR code and saves the new password with a code", async () => {
    const secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";
    const calls = api({
      "GET /auth/session": refused(401, "unauthorized"),
      "POST /auth/login": json({ status: "password_change_required", csrf_token: CSRF }),
      "POST /auth/first-login/begin": json({ totp_secret: secret, otpauth_uri: `otpauth://totp/x?secret=${secret}` }),
      "POST /auth/first-login/complete": json({ status: "ok", csrf_token: "d".repeat(64) }),
    });
    const navigate = renderSignIn();
    await waitFor(() => expect(screen.getByLabelText("Kullanıcı adı")).toBeTruthy());
    type("Kullanıcı adı", "yonetici-b");
    type("Şifre", "tek-kullanimlik-deneme-degeri");
    fireEvent.click(screen.getByRole("button", { name: "Devam" }));
    fireEvent.click(screen.getByRole("button", { name: /İlk girişim/ }));
    await waitFor(() => expect(screen.getByRole("img", { name: "Doğrulama uygulaması için kare kod" })).toBeTruthy());
    expect(calls.find((c) => c.key === "POST /auth/login")!.body).toEqual({ username: "yonetici-b", password: "tek-kullanimlik-deneme-degeri" });
    expect(screen.getByText("JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP")).toBeTruthy();
    type("Yeni şifre", PASSWORD);
    type("Yeni şifre (tekrar)", `${PASSWORD}x`);
    type("6 haneli kod", "654321");
    fireEvent.click(screen.getByRole("button", { name: "Kaydet ve paneli aç" }));
    expect(screen.getByRole("alert").textContent).toBe("İki şifre aynı olmalı.");
    type("Yeni şifre (tekrar)", PASSWORD);
    fireEvent.click(screen.getByRole("button", { name: "Kaydet ve paneli aç" }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/"));
    const done = calls.find((c) => c.key === "POST /auth/first-login/complete")!;
    expect(done.body).toEqual({ new_password: PASSWORD, code: "654321" });
    expect(done.headers["X-CSRF"]).toBe(CSRF);
  });

  it("goes straight on when a session is already open", async () => {
    api({ "GET /auth/session": json(SESSION) });
    search = "geri=%2Fayarlar%2F";
    const navigate = renderSignIn();
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/ayarlar/"));
  });
});

function renderShell(children = <p>ekran</p>, navigate = vi.fn(), now?: () => number) {
  render(
    <I18nProvider initial="tr">
      <PanelShell navigate={navigate} now={now}>
        {children}
      </PanelShell>
    </I18nProvider>,
  );
  return navigate;
}

describe("PanelShell", () => {
  it("shows only the pages the roles cover", async () => {
    expect(pagesFor(["platform_operator"]).map((p) => p.id)).toEqual(["ayarlar", "hesaplar", "hesabim"]);
    expect(pagesFor(["auditor"]).map((p) => p.id)).toEqual(["ayarlar", "hesaplar", "hesabim"]);
    expect(pagesFor(["content_author"]).map((p) => p.id)).toEqual(["ayarlar", "hesabim"]);
    expect(pageAt("/hesaplar")?.id).toBe("hesaplar");
    expect(pageAt("/kapasite/")).toBeUndefined();

    api({ "GET /auth/session": json({ ...SESSION, roles: ["content_author"], warnings: [{ code: "plain_http", message_tr: "x" }] }) });
    renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    const nav = screen.getByRole("navigation", { name: "Yönetim paneli bölümleri" });
    expect(within(nav).getByRole("link", { name: "Ayarlar" }).getAttribute("aria-current")).toBe("page");
    expect(within(nav).queryByRole("link", { name: "Hesaplar" })).toBeNull();
    expect(screen.getByText("İçerik yazarı")).toBeTruthy();
    expect(screen.getByRole("note", { name: "Uyarı" }).textContent).toContain("şifrelenmemiş bağlantı");
  });

  it("does not render a page the role does not cover, even by its address", async () => {
    api({ "GET /auth/session": json({ ...SESSION, roles: ["content_author"] }) });
    pathname = "/hesaplar/";
    renderShell();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Bu sayfa için yetkiniz yok"));
    expect(screen.queryByText("ekran")).toBeNull();
  });

  it("sends a visitor without a session to the sign-in page and renders nothing", async () => {
    api({ "GET /auth/session": refused(401, "unauthorized") });
    pathname = "/hesaplar/";
    window.history.replaceState(null, "", "/hesaplar/");
    const navigate = renderShell();
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/giris/?neden=sure&geri=%2Fhesaplar%2F"));
    expect(screen.queryByText("ekran")).toBeNull();
    window.history.replaceState(null, "", "/");
  });

  it("sends a one-time-password session back to finish the first sign-in", async () => {
    api({ "GET /auth/session": json({ ...SESSION, status: "password_change_required" }) });
    const navigate = renderShell();
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/giris/"));
    expect(screen.queryByText("ekran")).toBeNull();
  });

  it("leaves the console's cloud screens for the first page of the panel", async () => {
    api({ "GET /auth/session": json(SESSION) });
    pathname = "/kapasite/";
    const navigate = renderShell();
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/ayarlar/"));
    expect(screen.queryByText("ekran")).toBeNull();
  });

  it("signs out through the API and ends on the sign-in page", async () => {
    const calls = api({ "GET /auth/session": json(SESSION), "POST /auth/logout": new Response(null, { status: 204 }) });
    const navigate = renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Çıkış" }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/giris/?neden=cikis"));
    expect(calls.at(-1)).toMatchObject({ key: "POST /auth/logout", headers: { "X-CSRF": CSRF } });
  });

  it("leaves by itself when the idle time has passed, without asking the API", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const calls = api({ "GET /auth/session": json({ ...SESSION, idle_timeout_s: 60 }) });
    let clock = Date.now();
    window.history.replaceState(null, "", "/ayarlar/");
    const navigate = renderShell(<p>ekran</p>, vi.fn(), () => clock);
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    await act(() => vi.advanceTimersByTimeAsync(0)); // the shell's effects, held back by the fake timers
    clock += 45_000;
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(navigate).not.toHaveBeenCalled();
    clock += 30_000;
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(navigate.mock.calls).toEqual([["/giris/?neden=sure&geri=%2Fayarlar%2F"]]);
    // No poll kept the session alive meanwhile.
    expect(calls.map((c) => c.key)).toEqual(["GET /auth/session"]);
    window.history.replaceState(null, "", "/");
  });

  it("offers a retry when the session cannot be read", async () => {
    api({ "GET /auth/session": refused(503, "upstream_unreachable") });
    renderShell();
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Oturum bilgisi alınamadı"));
    expect(screen.getByRole("button", { name: "Yeniden dene" })).toBeTruthy();
  });
});

describe("settings model", () => {
  const item = (key: string) => SETTINGS.items.find((i) => i.key === key)!;
  const limits = (key: string) => SETTINGS.limits![key];

  it("chooses the input from the registry entry", () => {
    const kinds = Object.fromEntries(SETTINGS.items.map((i) => [i.key, inputKind(i, limits(i.key))]));
    expect(kinds["voice.rate_default"]).toBe("number");
    expect(kinds["model.max_parallel"]).toBe("integer");
    expect(kinds["colleague.mode"]).toBe("enum");
    expect(kinds["guard.judge_votes"]).toBe("enum");
    expect(kinds["pen_sound.enabled"]).toBe("boolean");
    expect(kinds["host.intro_lines"]).toBe("list");
    expect(kinds["appointments.field_map"]).toBe("object");
    expect(kinds["colleague.name"]).toBe("text");
    expect(nullable(item("previsit.retention_days"), limits("previsit.retention_days"))).toBe(true);
    expect(nullable(item("model.max_parallel"), limits("model.max_parallel"))).toBe(false);
    // Every key of the registry gets an input and a group, with no key named in the app.
    expect(groupByPage(SETTINGS).flatMap((g) => g.items).length).toBe(SETTINGS.items.length);
  });

  it("checks a value against the registry's limits and keeps its type", () => {
    const parse = (key: string, draft: string) => parseDraft(inputKind(item(key), limits(key)), draft, limits(key), nullable(item(key), limits(key)));
    expect(parse("voice.rate_default", "1,4")).toEqual({ ok: true, value: 1.4 });
    expect(parse("voice.rate_default", "3")).toMatchObject({ ok: false, problem: { key: "settings.invalid.max", vars: { max: 2 } } });
    expect(parse("model.max_parallel", "0")).toMatchObject({ ok: false, problem: { key: "settings.invalid.min" } });
    expect(parse("model.max_parallel", "1.5")).toMatchObject({ ok: false, problem: { key: "settings.invalid.integer" } });
    expect(parse("model.max_parallel", "")).toMatchObject({ ok: false });
    expect(parse("previsit.retention_days", "")).toEqual({ ok: true, value: null });
    expect(parse("guard.judge_votes", "5")).toEqual({ ok: true, value: 5 });
    expect(parse("colleague.mode", "hologram")).toMatchObject({ ok: false });
    expect(parse("pen_sound.enabled", "false")).toEqual({ ok: true, value: false });
    expect(parse("host.intro_lines", "Bir.\n\n  İki.  ")).toEqual({ ok: true, value: ["Bir.", "İki."] });
    expect(parse("host.intro_lines", "")).toMatchObject({ ok: false, problem: { key: "settings.invalid.minItems" } });
    expect(parse("host.intro_lines", "<b>x</b>")).toMatchObject({ ok: false, problem: { key: "settings.invalid.pattern" } });
    expect(parse("appointments.field_map", '{"a": "b"}')).toEqual({ ok: true, value: { a: "b" } });
    expect(parse("appointments.field_map", '{"a": 1}')).toMatchObject({ ok: false, problem: { key: "settings.invalid.json" } });
    expect(parse("colleague.name", "x".repeat(41))).toMatchObject({ ok: false, problem: { key: "settings.invalid.maxLength" } });
    expect(toDraft("list", ["a", "b"])).toBe("a\nb");
    expect(toDraft("integer", null)).toBe("");
  });
});

function renderInShell(children: React.JSX.Element, session: Partial<SessionInfo> = {}, routes: Record<string, Route | Response> = {}) {
  const calls = api({ "GET /auth/session": json({ ...SESSION, ...session }), ...routes });
  renderShell(children);
  return calls;
}
const row = (key: string) => document.querySelector(`form[data-key="${key}"]`) as HTMLElement;

describe("SettingsScreen", () => {
  it("builds every group and field from the registry, with bounds and when a value applies", async () => {
    renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS) });
    await waitFor(() => expect(row("voice.rate_default")).toBeTruthy());
    expect(document.querySelectorAll("form[data-key]").length).toBe(SETTINGS.items.length);
    for (const name of ["Model", "Ses", "Sunucu ve ekip arkadaşı", "Maskot ve ses efektleri", "Erişim", "Veritabanı"]) expect(screen.getByRole("heading", { level: 2, name })).toBeTruthy();
    const rate = within(row("voice.rate_default")).getByRole("spinbutton") as HTMLInputElement;
    expect([rate.min, rate.max, rate.value]).toEqual(["0.5", "2", "1.2"]);
    expect(row("voice.rate_default").textContent).toContain("Uygulanma: Anında");
    expect(row("database.host").textContent).toContain("Uygulanma: Yeniden başlatmada");
    expect((within(row("database.host")).getByRole("textbox") as HTMLInputElement).disabled).toBe(true);
    expect(within(row("database.host")).queryByRole("button")).toBeNull();
    expect(screen.getByText(/Her değişiklik denetim kaydına yazılır/)).toBeTruthy();
    // Every input has a name a screen reader can say: its key.
    for (const form of document.querySelectorAll("form[data-key]")) {
      const input = form.querySelector("input, select, textarea")!;
      expect(form.querySelector(`label[for="${input.id}"]`)?.textContent).toBe(form.getAttribute("data-key"));
    }
  });

  it("saves one key on the version it was read at and shows the result", async () => {
    const calls = renderInShell(<SettingsScreen />, {}, { "GET /settings": json({ ...SETTINGS, version: 7 }), "PUT /settings/pen_sound.volume": json({ key: "pen_sound.volume", value: 0.3, version: 8 }) });
    await waitFor(() => expect(row("pen_sound.volume")).toBeTruthy());
    const save = within(row("pen_sound.volume")).getByRole("button", { name: "Kaydet: pen_sound.volume" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(row("pen_sound.volume")).getByRole("spinbutton"), { target: { value: "0.3" } });
    fireEvent.click(save);
    await waitFor(() => expect(within(row("pen_sound.volume")).getByRole("status").textContent).toBe("pen_sound.volume kaydedildi."));
    const put = calls.find((c) => c.key.startsWith("PUT"))!;
    expect(put.body).toEqual({ value: 0.3 });
    expect(put.headers).toMatchObject({ "If-Match": "7", "X-CSRF": CSRF });
    expect(screen.getByText("Çalışma zamanı ayarları · sürüm 8")).toBeTruthy();
    expect(row("pen_sound.volume").textContent).toContain("Değiştirildi");
  });

  it("keeps an out-of-bounds value on the page", async () => {
    const calls = renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS) });
    await waitFor(() => expect(row("pen_sound.volume")).toBeTruthy());
    fireEvent.change(within(row("pen_sound.volume")).getByRole("spinbutton"), { target: { value: "2" } });
    fireEvent.click(within(row("pen_sound.volume")).getByRole("button", { name: "Kaydet: pen_sound.volume" }));
    expect(within(row("pen_sound.volume")).getByRole("alert").textContent).toBe("En çok 1 olmalı.");
    expect(calls.some((c) => c.key.startsWith("PUT"))).toBe(false);
  });

  it("on a conflict loads the current values and keeps the draft", async () => {
    let reads = 0;
    renderInShell(
      <SettingsScreen />,
      {},
      {
        "GET /settings": () => {
          reads += 1;
          return json(reads === 1 ? SETTINGS : { ...SETTINGS, version: 3, values: { ...SETTINGS.values, "colleague.name": "Deniz" }, changed: ["colleague.name"] });
        },
        "PUT /settings/pen_sound.volume": refused(409, "version_conflict"),
      },
    );
    await waitFor(() => expect(row("pen_sound.volume")).toBeTruthy());
    fireEvent.change(within(row("pen_sound.volume")).getByRole("spinbutton"), { target: { value: "0.4" } });
    fireEvent.click(within(row("pen_sound.volume")).getByRole("button", { name: "Kaydet: pen_sound.volume" }));
    await waitFor(() => expect(within(row("pen_sound.volume")).getByRole("alert").textContent).toContain("başka bir oturumda değişti"));
    await waitFor(() => expect((within(row("colleague.name")).getByRole("textbox") as HTMLInputElement).value).toBe("Deniz"));
    expect((within(row("pen_sound.volume")).getByRole("spinbutton") as HTMLInputElement).value).toBe("0.4");
    expect(screen.getByText("Çalışma zamanı ayarları · sürüm 3")).toBeTruthy();
  });

  it("is read-only for a role that cannot change settings", async () => {
    renderInShell(<SettingsScreen />, { roles: ["auditor"] }, { "GET /settings": json(SETTINGS) });
    await waitFor(() => expect(row("pen_sound.volume")).toBeTruthy());
    expect(screen.getByText(/ayarları değiştiremez/)).toBeTruthy();
    expect((within(row("pen_sound.volume")).getByRole("spinbutton") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: /^Kaydet/ })).toBeNull();
  });
});

describe("AccountsScreen", () => {
  const account = (over: Record<string, unknown>) => ({ id: "22222222-2222-4222-8222-222222222222", username: "denetci-a", roles: ["auditor"], status: "active", code_enrolled: true, locked_until: null, one_time_password_expires_at: null, last_login_at: null, created_at: "2026-12-19T09:00:00+00:00", open_sessions: 0, ...over });
  const list = (over: Record<string, unknown> = {}) => ({ accounts: [account({ id: SESSION.sub, username: "yonetici-a", roles: ["platform_operator"], open_sessions: 1 }), account({})], pending: [], roles: ["platform_operator", "content_author", "content_reviewer", "auditor"], two_person_approval: false, ...over });

  it("shows a new account's one-time password once", async () => {
    const calls = renderInShell(<AccountsScreen />, {}, {
      "GET /accounts": json(list()),
      "POST /accounts": json({ status: "applied", account: account({ username: "denetci-b", status: "first_login" }), one_time_password: "tek-kullanimlik-deneme-degeri", one_time_password_expires_at: "2026-12-22T09:00:00+00:00" }, 201),
    });
    pathname = "/hesaplar/";
    await waitFor(() => expect(screen.getByRole("rowheader", { name: /yonetici-a/ })).toBeTruthy());
    fireEvent.change(screen.getByLabelText("Kullanıcı adı"), { target: { value: "denetci-b" } });
    fireEvent.click(screen.getByRole("button", { name: "Hesap ekle" }));
    await waitFor(() => expect(screen.getByTestId("one-time-password").textContent).toBe("tek-kullanimlik-deneme-degeri"));
    expect(calls.find((c) => c.key === "POST /accounts")!.body).toEqual({ username: "denetci-b", roles: ["platform_operator"] });
    fireEvent.click(screen.getByRole("button", { name: "Şifreyi teslim ettim, kapat" }));
    expect(document.body.textContent).not.toContain("tek-kullanimlik-deneme-degeri");
  });

  it("asks before a reset, and offers no way to close or demote one's own account", async () => {
    const calls = renderInShell(<AccountsScreen />, {}, { "GET /accounts": json(list()), "POST /accounts/22222222-2222-4222-8222-222222222222/lock": json({ status: "applied", account: account({ status: "closed" }) }) });
    pathname = "/hesaplar/";
    await waitFor(() => expect(screen.getByRole("button", { name: "Kapat: denetci-a" })).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Kapat: yonetici-a" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Rolleri değiştir: yonetici-a" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Kapat: denetci-a" }));
    expect(calls.some((c) => c.key.endsWith("/lock"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Evet, uygula" }));
    await waitFor(() => expect(screen.getByText("denetci-a hesabı kapatıldı.")).toBeTruthy());
  });

  it("with two-person approval shows what waits, and only another account may approve", async () => {
    const pending = (by: string) => ({ action_id: "33333333-3333-4333-8333-333333333333", kind: "account.create", account_id: null, payload: { username: "denetci-c", roles: ["auditor"] }, status: "pending", requested_by: by, created_at: "2026-12-19T09:00:00+00:00", expires_at: "2026-12-19T10:00:00+00:00" });
    renderInShell(<AccountsScreen />, {}, { "GET /accounts": json(list({ two_person_approval: true, pending: [pending(SESSION.sub)] })) });
    pathname = "/hesaplar/";
    await waitFor(() => expect(screen.getByText(/Hesap ekle: denetci-c/)).toBeTruthy());
    expect(screen.getByText(/İki kişi onayı açık/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Onayla/ })).toBeNull();
    expect(screen.getByRole("button", { name: /^Geri çek/ })).toBeTruthy();
  });

  it("is a plain list for an auditor", async () => {
    renderInShell(<AccountsScreen />, { roles: ["auditor"] }, { "GET /accounts": json(list()) });
    pathname = "/hesaplar/";
    await waitFor(() => expect(screen.getByRole("rowheader", { name: /denetci-a/ })).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Hesap ekle" })).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "İşlemler" })).toBeNull();
  });
});
