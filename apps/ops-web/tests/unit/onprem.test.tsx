import { resetRuntimeConfig } from "@onvizit/ui/runtime";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AdminApiError, adminApi, lastActivityAt, onSignedOut, resetAdminApi, signInPath, type PrevisitDetail, type PrevisitIdentity, type PrevisitList, type SessionInfo, type SettingsDoc } from "@/lib/adminApi";
import { clockSkewSeconds, detectAuthMode, resetAuthMode } from "@/onprem/authMode";
import { errorText, I18nProvider, MESSAGES, translate, type MessageKey } from "@/onprem/i18n";
import { groupsFor, movedTo, NAV_GROUPS, PANEL_PAGES, pageAt, pagesFor } from "@/onprem/nav";
import { GO_KEYS } from "@/onprem/shortcuts";
import { HomeScreen } from "@/screens/onprem/Home";
import { ConsoleOrPanel, LoginOrSignIn } from "@/onprem/Panel";
import { ClockSkewNote, PanelShell } from "@/onprem/session";
import { PAGE_POLICY, pageSrcdoc, shortId, visitDate } from "@/onprem/recordsModel";
import { describeDetail, detectedSettings } from "@/onprem/probeDetail";
import { presetRange } from "@/onprem/visitFilter";
import { boundsText, groupByPage, inputKind, nullable, optionLabel, parseDraft, settingHelp, settingLabel, toDraft } from "@/onprem/settingsModel";
import { returnTarget, SignIn } from "@/onprem/SignIn";
import { AccountsScreen } from "@/screens/onprem/Accounts";
import { RecordsScreen } from "@/screens/onprem/Records";
import { PodResearchScreen } from "@/screens/onprem/Research";
import { TestPatientsScreen, validTc } from "@/screens/onprem/TestPatients";
import { BACKUP_SETTINGS_HREF, BackupsScreen } from "@/screens/onprem/Backups";
import { REVEAL_MS } from "@/screens/onprem/TestPatients";
import { TestingScreen } from "@/screens/onprem/Testing";
import { TracesScreen, turnsOf } from "@/screens/onprem/Traces";
import { ReportsScreen } from "@/screens/onprem/Reports";
import { KioskErrorsScreen } from "@/screens/onprem/KioskErrors";
import { TelemetryScreen } from "@/screens/onprem/Telemetry";
import { AccessLinksScreen, outageLength, ProbeCard, rowState, sinceChangeText, voiceNotes } from "@/screens/onprem/Connections";
import { ConnectionsScreen } from "@/screens/onprem/ConnectionsBoard";
import { alertText, PodHealthSection, seesPodHealth, type PodHealthDoc } from "@/screens/onprem/PodHealth";
import { OpsEventFeed } from "@/components/OpsEventFeed";
import { RefreshProvider } from "@/lib/useOps";
import { PromptsScreen } from "@/screens/onprem/Prompts";
import { SettingsScreen } from "@/screens/onprem/Settings";

/** The on-prem admin panel: API client, sign-in, shell, settings and accounts. Accounts and passwords are made up. */
let search = "";
let pathname = "/ayarlar/";
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search),
  usePathname: () => pathname,
}));

const SETTINGS = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/onprem/settings.json"), "utf8")) as SettingsDoc;
/** Made-up pre-visit rows: no real person, TC number or appointment. */
const PREVISIT = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/onprem/previsit.json"), "utf8")) as {
  list: PrevisitList;
  details: Record<string, PrevisitDetail>;
  identities: Record<string, PrevisitIdentity>;
};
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
    expect(await detectAuthMode()).toEqual({ mode: "local", info: { scheme: "http", warnings: [{ code: "plain_http", message_tr: "x" }], clock_skew_s: null } });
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

function renderSignIn(navigate = vi.fn(), info: typeof INFO & { clock_skew_s?: number | null } = INFO) {
  render(
    <I18nProvider initial="tr">
      <SignIn info={info} navigate={navigate} />
    </I18nProvider>,
  );
  return navigate;
}

describe("clock skew (one-time codes need the server's clock)", () => {
  it("measures the server's clock against the browser's, half the round trip allowed for", async () => {
    const t0 = Date.parse("2026-12-22T10:00:00.000Z");
    expect(clockSkewSeconds("2026-12-22T09:49:30.000Z", t0, t0 + 1000)).toBe(-630);
    expect(clockSkewSeconds("2026-12-22T10:00:01.000Z", t0, t0 + 1000)).toBe(1);
    expect(clockSkewSeconds(undefined, t0, t0)).toBeNull();
    expect(clockSkewSeconds("dün", t0, t0)).toBeNull();
    const behind = new Date(Date.now() - 630_000).toISOString();
    api({ "GET /auth/info": json({ scheme: "https", warnings: [], server_time: behind }) });
    const mode = await detectAuthMode();
    expect(mode.mode === "local" && Math.abs((mode.info.clock_skew_s ?? 0) + 630) <= 2).toBe(true);
  });

  it("shows a quiet note on the sign-in page and in the panel above 60 s only", async () => {
    api({ "GET /auth/session": refused(401, "unauthorized") });
    renderSignIn(vi.fn(), { ...INFO, clock_skew_s: -631 });
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Giriş" })).toBeTruthy());
    expect(screen.getByRole("note").textContent).toContain("yaklaşık 11 dakika geride");
    cleanup();
    for (const skew of [null, 0, 60, -60]) {
      const { container, unmount } = render(
        <I18nProvider initial="en">
          <ClockSkewNote skewS={skew} />
        </I18nProvider>,
      );
      expect(container.textContent).toBe("");
      unmount();
    }
    render(
      <I18nProvider initial="en">
        <ClockSkewNote skewS={61} />
      </I18nProvider>,
    );
    expect(screen.getByRole("note").textContent).toContain("about 1 minutes ahead");
  });

  it("reports the browser's time once from the link of `onvizitctl auth clock-offset --from-browser`", async () => {
    const token = "t".repeat(24); // test-only
    const calls = api({ "GET /auth/session": refused(401, "unauthorized"), "POST /auth/clock-probe": new Response(null, { status: 204 }) });
    search = `saat=${token}`;
    const before = Date.now();
    renderSignIn();
    await waitFor(() => expect(screen.getByText(/saati sunucuya bildirildi/)).toBeTruthy());
    const posted = calls.filter((c) => c.key === "POST /auth/clock-probe");
    expect(posted).toHaveLength(1);
    const body = posted[0]!.body as { token: string; browser_time_ms: number };
    expect(body.token).toBe(token);
    expect(body.browser_time_ms).toBeGreaterThanOrEqual(before);
    cleanup();
    resetAdminApi();
    api({ "GET /auth/session": refused(401, "unauthorized"), "POST /auth/clock-probe": refused(404, "probe_unknown") });
    renderSignIn();
    await waitFor(() => expect(screen.getByText(/Saat bildirilemedi/)).toBeTruthy());
    cleanup();
    const none = api({ "GET /auth/session": refused(401, "unauthorized") });
    search = "saat=kısa";
    renderSignIn();
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Giriş" })).toBeTruthy());
    expect(none.some((c) => c.key === "POST /auth/clock-probe")).toBe(false);
  });
});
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
    // A pasted code keeps its six digits whatever the separators, and never more than six.
    type("6 haneli kod", "654-321");
    expect(code.value).toBe("654321");
    type("6 haneli kod", "123 456 789");
    expect(code.value).toBe("123456");
    // One labelled input under six drawn boxes: the boxes are hidden from assistive technology.
    expect(code.closest(".ops-otp")!.querySelectorAll('[aria-hidden="true"] .ops-otp__cell')).toHaveLength(6);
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
    // The message is inline: the field it is about is marked and points at it; typing clears both.
    const user = screen.getByLabelText("Kullanıcı adı");
    expect(user.getAttribute("aria-invalid")).toBe("true");
    expect(user.getAttribute("aria-describedby")).toBe(screen.getByRole("alert").id);
    expect(screen.getByLabelText("Şifre").getAttribute("aria-invalid")).toBeNull();
    type("Kullanıcı adı", "yonetici-a");
    expect(user.getAttribute("aria-invalid")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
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
    fireEvent.click(screen.getByRole("button", { name: "Tek kullanımlık şifrenizle başlayın" }));
    await waitFor(() => expect(screen.getByRole("img", { name: "Doğrulama uygulaması için kare kod" })).toBeTruthy());
    expect(calls.find((c) => c.key === "POST /auth/login")!.body).toEqual({ username: "yonetici-b", password: "tek-kullanimlik-deneme-degeri" });
    expect(screen.getByText("JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP")).toBeTruthy();
    const begins = calls.filter((c) => c.key === "POST /auth/first-login/begin");
    expect(begins.map((c) => c.body)).toEqual([{}]); // once, and without asking for a new secret
    fireEvent.click(screen.getByRole("button", { name: "Yeni kare kod oluştur" }));
    await waitFor(() => expect(calls.filter((c) => c.key === "POST /auth/first-login/begin").map((c) => c.body)).toEqual([{}, { new: true }]));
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
  it("shows only the pages the roles cover, in the four groups of the side menu", async () => {
    // The train's pages (#408 kiosk errors, #325 error origin, #324 SQL explorer, decision 186 backups) in their groups.
    const today = ["genel-bakis", "baglantilar", "kiosk-hatalari"];
    const watch = ["izleme", "hizmet-hedefleri"];
    const content = ["sorular", "formlar", "bolum-eslemesi", "icd", "istemler"];
    expect(pagesFor(["platform_operator"]).map((p) => p.id)).toEqual([...today, "bildirimler", ...watch, "kayitlar", "izler", "hata-kaynagi", "katilim", "arastirma", "veritabani", ...content, "ayarlar", "adresler", "yedekler", "test-hastalari", "test-ve-kabul", "degerlendirmeler", "hesaplar", "hesabim"]);
    expect(pagesFor(["records_viewer"]).map((p) => p.id)).toEqual([...today, ...watch, "kayitlar", ...content, "ayarlar", "adresler", "yedekler", "degerlendirmeler", "hesabim"]);
    expect(pagesFor(["auditor"]).map((p) => p.id)).toEqual([...today, ...watch, "kayitlar", "veritabani", ...content, "ayarlar", "adresler", "yedekler", "test-ve-kabul", "degerlendirmeler", "hesaplar", "hesabim"]);
    expect(pagesFor(["content_author"]).map((p) => p.id)).toEqual([...today, ...watch, ...content, "ayarlar", "adresler", "yedekler", "degerlendirmeler", "hesabim"]);
    // Every page with a menu entry is in exactly one group, in the spec's order; "Hesabım" is in the user menu.
    expect(NAV_GROUPS.map((g) => g.id)).toEqual(["bugun", "gorusmeler", "icerik", "kurulum"]);
    expect(NAV_GROUPS.flatMap((g) => g.pages).sort()).toEqual(PANEL_PAGES.filter((p) => p.menu !== false).map((p) => p.id).sort());
    expect(groupsFor(["content_author"]).map((g) => g.id)).toEqual(["bugun", "icerik", "kurulum"]);
    expect(pageAt("/")?.id).toBe("genel-bakis");
    expect(pageAt("/hesaplar")?.id).toBe("hesaplar");
    expect(pageAt("/kapasite/")).toBeUndefined();

    api({
      "GET /auth/session": json({ ...SESSION, roles: ["content_author"], warnings: [{ code: "plain_http", message_tr: "x" }] }),
      "GET /telemetry/endpoints": json({ inference_reachable: true, endpoints: [{ service: "inference", endpoint: "model", state: "down" }, { service: "api", endpoint: "appointments", state: "up" }] }),
    });
    renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    const nav = screen.getByRole("navigation", { name: "Önvizit Yönetim bölümleri" });
    expect(within(nav).getByRole("link", { name: "Ayarlar" }).getAttribute("aria-current")).toBe("page");
    expect(within(nav).queryByRole("link", { name: "Hesaplar" })).toBeNull();
    expect(within(nav).queryByRole("link", { name: "Hesabım" })).toBeNull();
    // Sentence-case group labels; a group the role has no page of is not shown.
    expect(within(nav).getByRole("list", { name: "Bugün" })).toBeTruthy();
    expect(within(nav).getByRole("list", { name: "Kurulum" })).toBeTruthy();
    expect(within(nav).queryByRole("list", { name: "Görüşmeler" })).toBeNull();
    // The live count: one service down, in red, on Bağlantılar.
    await waitFor(() => expect(within(nav).getByRole("link", { name: /Bağlantılar, 1 hizmet çalışmıyor/ })).toBeTruthy());
    // The search is on top of the menu.
    expect(within(nav).getByRole("button", { name: /Ara/ })).toBeTruthy();
    // The user menu is at the top right, with the role.
    expect(screen.getByRole("button", { name: /^Kullanıcı menüsü: yonetici-a/ }).textContent).toContain("İçerik yazarı");
    // Warnings are in one place: the bell counts them and opens the list; no banner over the page.
    expect(screen.queryByRole("note", { name: "Uyarı" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Bildirimler: 1" }));
    expect(screen.getByRole("note", { name: "Uyarı" }).textContent).toContain("şifrelenmemiş bağlantı");
  });

  it("counts the line reports nobody has handled on Satır bildirimleri, for the roles that read them", async () => {
    api({ "GET /auth/session": json(SESSION), "GET /line-reports?handled=false&limit=1": json({ items: [], total: 4, offset: 0, limit: 1, counts: {} }) });
    renderShell();
    const nav = await screen.findByRole("navigation", { name: "Önvizit Yönetim bölümleri" });
    await waitFor(() => expect(within(nav).getByRole("link", { name: /Satır bildirimleri, 4 bekleyen bildirim/ })).toBeTruthy());
  });

  it("puts no banner in the chrome: a core outage is on Genel bakış and Bağlantılar, not on every page", async () => {
    const outage = { outages: [{ endpoint: "model", code: "unreachable", since: "2026-12-22T23:56:36Z", for_s: 2700 }] };
    api({ "GET /auth/session": json(SESSION), "GET /telemetry/alerts": json(outage) });
    renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    expect(screen.queryByRole("alert", { name: "Kesinti" })).toBeNull();
    cleanup();
    pathname = "/";
    api({ "GET /auth/session": json(SESSION), "GET /telemetry/alerts": json(outage) });
    renderShell(<HomeScreen />);
    expect((await screen.findByText(/Model hizmetine ulaşılamıyor/)).textContent).toContain("görüşmeler özet ve not olmadan tamamlanıyor (45 dk).");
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

  it("answers an address that is no page with 'Bu sayfa yok', never with another page", async () => {
    api({ "GET /auth/session": json(SESSION) });
    pathname = "/kapasite/";
    const navigate = renderShell();
    expect(await screen.findByRole("heading", { level: 1, name: "Bu sayfa yok" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Genel bakışa dön" }).getAttribute("href")).toBe("/");
    expect(navigate).not.toHaveBeenCalled();
    expect(screen.queryByText("ekran")).toBeNull();
  });

  it("opens an old address where its page lives now (Soru yönetimi in Sorular, the keys in Ayarlar)", async () => {
    api({ "GET /auth/session": json(SESSION) });
    pathname = "/soru-yonetimi/";
    window.history.replaceState(null, "", "/soru-yonetimi/?department=dahiliye&view=changes");
    const navigate = renderShell();
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/sorular/?sekme=imza&department=dahiliye"));
    expect(movedTo("/anahtarlar/", "")).toBe("/ayarlar/#bolum-randevu");
    expect(movedTo("/sorular/", "")).toBeNull();
    window.history.replaceState(null, "", "/");
  });

  it("signs out through the API from the user menu at the top right, which also opens Hesabım", async () => {
    const calls = api({ "GET /auth/session": json(SESSION), "POST /auth/logout": new Response(null, { status: 204 }) });
    const navigate = renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    const account = screen.getByRole("button", { name: /^Kullanıcı menüsü: yonetici-a/ });
    expect(account.textContent).toContain("Platform operatörü");
    expect(account.closest("header")).toBeTruthy();
    fireEvent.click(account);
    expect(account.getAttribute("aria-expanded")).toBe("true");
    const menu = screen.getByRole("region", { name: "Hesap: yonetici-a" });
    expect(within(menu).getByRole("link", { name: "Hesabım" }).getAttribute("href")).toBe("/hesabim/");
    // The arrow keys move between the menu's items.
    expect(document.activeElement?.textContent).toBe("Hesabım");
    fireEvent.keyDown(window, { key: "ArrowDown" });
    expect(document.activeElement?.textContent).toMatch(/Klavye kısayolları/);
    fireEvent.click(within(menu).getByRole("button", { name: "Çıkış" }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/giris/?neden=cikis"));
    const logouts = calls.filter((c) => c.key === "POST /auth/logout");
    expect(logouts).toHaveLength(1);
    expect(logouts[0]).toMatchObject({ headers: { "X-CSRF": CSRF } });
  });

  it("opens pages and the shortcut list from the keyboard, and never takes a key from a field", async () => {
    api({ "GET /auth/session": json(SESSION) });
    const navigate = renderShell(<input aria-label="alan" />);
    await waitFor(() => expect(screen.getByLabelText("alan")).toBeTruthy());
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "a" });
    expect(navigate).toHaveBeenCalledWith("/ayarlar/");
    expect(GO_KEYS.find((g) => g.key === "a")?.page).toBe("ayarlar");
    navigate.mockClear();
    fireEvent.keyDown(window, { key: "?" });
    const dialog = await screen.findByRole("dialog", { name: "Klavye kısayolları" });
    expect(within(dialog).getByText("Ayarlar")).toBeTruthy();
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    // Inside a field nothing is captured.
    const field = screen.getByLabelText("alan");
    field.focus();
    fireEvent.keyDown(field, { key: "?" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(navigate).not.toHaveBeenCalled();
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
    // No poll kept the session alive meanwhile: the menu's counts and the question alerts are read once, at load.
    expect(calls.map((c) => c.key).sort()).toEqual(["GET /auth/session", "GET /catalogue/alerts", "GET /kiosk-errors/summary", "GET /line-reports?handled=false&limit=1", "GET /telemetry/endpoints"]);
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
    // A request body template may be nested; the API checks its placeholders.
    const template = '{"sorgu": {"kimlikNo": "{tc}", "tarih": "{date_fmt:%d.%m.%Y}"}, "kanal": "kiosk", "sayfa": 1}';
    expect(parse("appointments.request_template", template)).toEqual({ ok: true, value: JSON.parse(template) });
    expect(parse("appointments.request_template", "[]")).toMatchObject({ ok: false, problem: { key: "settings.invalid.json" } });
    expect(parse("appointments.date_formats", "%d.%m.%Y\n\n%Y%m%d")).toEqual({ ok: true, value: ["%d.%m.%Y", "%Y%m%d"] });
    expect(parse("appointments.method", "GET")).toEqual({ ok: true, value: "GET" });
    expect(parse("appointments.synthesize_id", "true")).toEqual({ ok: true, value: true });
    expect(parse("colleague.name", "x".repeat(41))).toMatchObject({ ok: false, problem: { key: "settings.invalid.maxLength" } });
    expect(toDraft("list", ["a", "b"])).toBe("a\nb");
    expect(toDraft("integer", null)).toBe("");
  });

  it("checks the hospital speech services' shape fields (decision 102)", () => {
    const parse = (key: string, draft: string) => parseDraft(inputKind(item(key), limits(key)), draft, limits(key), nullable(item(key), limits(key)));
    expect(inputKind(item("tts.body_template"), limits("tts.body_template"))).toBe("object");
    expect(parse("tts.body_template", '{"text": "{text}", "speed": 1.1, "denoise": true}')).toEqual({ ok: true, value: { text: "{text}", speed: 1.1, denoise: true } });
    expect(parse("tts.body_template", '{"text": ["{text}"]}')).toMatchObject({ ok: false, problem: { key: "settings.invalid.json" } });
    expect(parse("stt.form_fields", '{"task": "transcribe"}')).toEqual({ ok: true, value: { task: "transcribe" } });
    expect(parse("stt.form_fields", '{"beam": 5}')).toMatchObject({ ok: false, problem: { key: "settings.invalid.json" } });
    expect(parse("stt.text_path", "segments[].text")).toEqual({ ok: true, value: "segments[].text" });
    expect(parse("stt.text_path", "a..b")).toMatchObject({ ok: false, problem: { key: "settings.invalid.pattern" } });
    expect(parse("tts.file_root", "relative/dir")).toMatchObject({ ok: false, problem: { key: "settings.invalid.pattern" } });
    expect(parse("tts.secondary_url", "http://127.0.0.1:9000/synthesize")).toEqual({ ok: true, value: "http://127.0.0.1:9000/synthesize" });
    expect(parse("stt.wire", "multipart")).toEqual({ ok: true, value: "multipart" });
    expect(optionLabel("tr", "research.deid_mode", "off")).toBe("Kapalı");
    expect(settingLabel("en", "tts.secondary_url")).toBe("Second speech synthesis address");
  });
});

describe("what a speech probe found", () => {
  // The settings page opens one group at a time; these checks read every group at once.
  beforeEach(() => {
    window.location.hash = "#tum";
  });
  afterEach(() => {
    window.location.hash = "";
  });
  const fmt = (n: number) => String(n);

  it("describes the request and answer shape in one line", () => {
    expect(
      describeDetail(
        { request: { wire: "multipart", file_field: "file", audio_format: "wav16k" }, configured: false, response: { status: 200, content_type: "application/json", keys: ["result", "result.text"], text_path: "result.text" } },
        fmt,
      ),
    ).toBe("İstek: multipart (file), wav16k · Yanıt 200 application/json, metin: result.text");
    expect(
      describeDetail(
        { request: { wire: "contract", fields: ["format", "text"] }, response: { status: 200, content_type: "application/json", kind: "base64", audio_path: "result.audio" }, audio: { format: "wav", duration_ms: 1000, output: "mp3" } },
        fmt,
      ),
    ).toBe("İstek: contract {format, text} · Yanıt 200 application/json, base64: result.audio · Ses: wav, 1000 ms → mp3");
    expect(describeDetail({ response: { status: 200, content_type: "application/json", keys: ["words_only"], text_path: null } }, fmt)).toBe(
      "Yanıt 200 application/json, metin bulunamadı (alanlar: words_only)",
    );
  });

  it("offers to keep only what was found", () => {
    expect(detectedSettings("stt", { request: { wire: "multipart", file_field: "audio" }, configured: false, response: { text_path: "segments[].text" } })).toEqual({
      "stt.wire": "multipart",
      "stt.file_field": "audio",
      "stt.text_path": "segments[].text",
    });
    expect(detectedSettings("stt", { request: { wire: "contract" }, configured: true, response: { text_path: "text" } })).toEqual({ "stt.text_path": "text" });
    expect(detectedSettings("stt", { response: { text_path: null } })).toBeNull();
    expect(detectedSettings("tts", { response: { kind: "base64", audio_path: "audio" } })).toEqual({ "tts.response": "base64", "tts.audio_path": "audio" });
    expect(detectedSettings("tts_secondary", { response: { kind: "url", audio_path: "url" } })).toEqual({ "tts.secondary_audio_path": "url" });
    expect(detectedSettings("deid", { request: { mode: "json" }, response: { text_path: "text" } })).toBeNull();
  });

  it("puts what the speech-to-text probe found into the page's changes; one Kaydet saves them version after version", async () => {
    const detail = { request: { wire: "multipart", file_field: "file", audio_format: "wav16k" }, configured: false, response: { status: 200, content_type: "application/json", keys: ["text"], text_path: "text" } };
    window.location.hash = "#bolum-stt";
    const calls = renderInShell(<SettingsScreen />, {}, {
      "GET /settings": json({ ...SETTINGS, version: 7 }),
      "GET /secrets": json({ items: [] }),
      "POST /probe/stt": json({ target: "stt", ok: true, latency_ms: 40, code: null, checked_at: "2026-12-20T09:00:00Z", detail }),
      "PUT /settings/stt.wire": json({ key: "stt.wire", value: "multipart", version: 8 }),
      "PUT /settings/stt.text_path": json({ key: "stt.text_path", value: "text", version: 9 }),
    });
    const probe = (await screen.findByRole("heading", { name: "Bağlantıyı dene" })).closest("section")!;
    const stt = within(probe).getByText("Konuşmayı yazıya çevirme (STT)").closest("li")!;
    fireEvent.click(within(stt).getByRole("button", { name: "Bağlantıyı dene" }));
    expect(await within(stt).findByText("İstek: multipart (file), wav16k · Yanıt 200 application/json, metin: text")).toBeTruthy();
    fireEvent.click(within(stt).getByRole("button", { name: "Bunu kullan: stt.wire, stt.file_field, stt.text_path" }));
    const bar = await screen.findByRole("region", { name: "Kaydet" });
    // The file field found is the one already set: not a change.
    expect(bar.textContent).toContain("2 değişiklik kaydedilmedi");
    fireEvent.click(within(bar).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(calls.filter((c) => c.key.startsWith("PUT /settings/")).length).toBe(2));
    const puts = calls.filter((c) => c.key.startsWith("PUT /settings/"));
    expect(puts.map((c) => [c.key, c.body, c.headers["If-Match"]])).toEqual([
      ["PUT /settings/stt.wire", { value: "multipart" }, "7"],
      ["PUT /settings/stt.text_path", { value: "text" }, "8"],
    ]);
    expect((await screen.findByRole("region", { name: "Kaydet" })).textContent).toContain("2 değişiklik kaydedildi");
    window.location.hash = "";
  });
});

function renderInShell(children: React.JSX.Element, session: Partial<SessionInfo> = {}, routes: Record<string, Route | Response> = {}) {
  const calls = api({ "GET /auth/session": json({ ...SESSION, ...session }), ...routes });
  renderShell(children);
  return calls;
}
const row = (key: string) => document.querySelector(`[data-key="${key}"]`) as HTMLElement;
/** Opens a section of Ayarlar the way its sub-navigation does: by the address fragment. */
async function openSection(id: string) {
  await act(async () => {
    window.location.hash = `#bolum-${id}`;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}
const bar = () => screen.queryByRole("region", { name: "Kaydet" });
/** The fixture with the appointment time limit applied at a restart (none of the registry's editable keys is). */
const WITH_RESTART: SettingsDoc = { ...SETTINGS, items: SETTINGS.items.map((i) => (i.key === "appointments.timeout_ms" ? { ...i, takes_effect: "api restart" } : i)) };
const SECRET_ROWS = { items: [{ name: "appointments.api_key", used_by: "api", paired: false, set: true, fingerprint: "ab12", updated_at: "2026-12-20T09:00:00Z", version: 2 }, { name: "elevenlabs.api_key", used_by: "inference", paired: false, set: false, fingerprint: null, updated_at: null, version: 0 }] };

describe("SettingsScreen (on-site spec C2)", () => {
  beforeEach(() => {
    window.location.hash = "";
    window.history.replaceState(null, "", "/ayarlar/");
  });
  afterEach(() => {
    window.location.hash = "";
  });

  it("shows one section at a time under three groups, each setting a two-column row with chips and 'Teknik ayrıntı'", async () => {
    renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS), "GET /secrets": json({ items: [] }) });
    const nav = await screen.findByRole("navigation", { name: "Ayar bölümleri" });
    for (const g of ["Hastane hizmetleri", "Kiosk", "Sistem"]) expect(within(nav).getByRole("list", { name: g })).toBeTruthy();
    expect(within(nav).getAllByRole("link").map((l) => l.textContent?.replace(/\d+ farklı$/, ""))).toEqual([
      "Randevu servisi", "Model", "Konuşmadan metne (STT)", "Metinden konuşmaya (TTS)",
      "Ses ve maskot", "Sorular ve medya", "Çocuklar", "Özellikler", "Sunucu ve ekip arkadaşı",
      "Erişim", "Veritabanı", "Yedekler", "Sınırlar",
    ]);
    // Owner decision 197: the host and colleague are under Kiosk.
    expect(within(within(nav).getByRole("list", { name: "Kiosk" })).getByRole("link", { name: /Sunucu ve ekip arkadaşı/ })).toBeTruthy();
    // The first section opens; the others' rows are not on the page.
    expect(screen.getByRole("heading", { level: 2, name: "Randevu servisi" })).toBeTruthy();
    expect(within(nav).getByRole("link", { name: "Randevu servisi" }).getAttribute("aria-current")).toBe("true");
    expect(row("appointments.timeout_ms")).toBeTruthy();
    expect(row("pen_sound.volume")).toBeNull();
    // Label and one help line on the left, the input and its limit on the right; the key under "Teknik ayrıntı".
    const timeout = row("appointments.timeout_ms");
    expect(within(timeout).getByRole("textbox", { name: "Randevu servisi süre sınırı (ms)" })).toBeTruthy();
    expect(timeout.textContent).toContain("Randevu servisinin yanıtı için en uzun süre.");
    expect(timeout.textContent).toContain("500 ile 30000 arasında bir tam sayı");
    const tech = timeout.querySelector("details")!;
    expect(tech.querySelector("summary")?.textContent).toBe("Teknik ayrıntı");
    expect(tech.querySelector("code")?.textContent).toBe("appointments.timeout_ms");
    // Every setting of every section is in one of them, with a name a screen reader can say.
    let seen = 0;
    for (const id of ["randevu", "model", "stt", "tts", "ses-maskot", "sorular-medya", "cocuklar", "ozellikler", "erisim", "veritabani", "yedekler", "sinirlar", "sunucu"]) {
      await openSection(id);
      for (const r of document.querySelectorAll<HTMLElement>("[data-key]")) {
        const key = r.getAttribute("data-key")!;
        const input = r.querySelector("input, select, textarea, [role=group]")!;
        const name = input.getAttribute("role") === "group" ? document.getElementById(input.getAttribute("aria-labelledby")!)?.textContent : r.querySelector(`label[for="${input.id}"]`)?.textContent;
        expect(name).toBe(translate("tr", `setting.${key}` as MessageKey));
        seen += 1;
      }
    }
    expect(seen).toBe(SETTINGS.items.length);
    // A setting applied at a restart, and one the panel cannot change, say so with a chip.
    await openSection("veritabani");
    expect(screen.getByRole("heading", { level: 2, name: "Veritabanı" })).toBeTruthy();
    expect(row("database.host").textContent).toContain("yeniden başlatma ister");
    expect(row("database.host").textContent).toContain("yalnızca okunur");
    expect((within(row("database.host")).getByRole("textbox") as HTMLInputElement).disabled).toBe(true);
  });

  it("collects every change in one sticky save bar: counts them and the restarts, saves them in a row with Ctrl+S", async () => {
    const calls = renderInShell(<SettingsScreen />, {}, {
      "GET /settings": json({ ...WITH_RESTART, version: 7 }),
      "GET /secrets": json({ items: [] }),
      "PUT /settings/appointments.timeout_ms": json({ key: "appointments.timeout_ms", value: 8000, version: 8 }),
      "PUT /settings/pen_sound.volume": json({ key: "pen_sound.volume", value: 0.3, version: 9 }),
    });
    await waitFor(() => expect(row("appointments.timeout_ms")).toBeTruthy());
    expect(row("appointments.timeout_ms").textContent).toContain("yeniden başlatma ister");
    expect(bar()).toBeNull();
    fireEvent.change(within(row("appointments.timeout_ms")).getByRole("textbox"), { target: { value: "8000" } });
    expect(bar()!.textContent).toContain("1 değişiklik kaydedilmedi · 1 yeniden başlatma ister");
    // Another section keeps the change; the sub-navigation marks where it is.
    await openSection("ses-maskot");
    const volume = within(row("pen_sound.volume")).getByRole("textbox");
    fireEvent.change(volume, { target: { value: "0.150" } });
    expect(bar()!.textContent).toContain("1 değişiklik kaydedilmedi"); // the same value written differently is no change
    fireEvent.change(volume, { target: { value: "0.3" } });
    expect(bar()!.textContent).toContain("2 değişiklik kaydedilmedi · 1 yeniden başlatma ister");
    // The sub-navigation marks the two sections with a change waiting.
    expect(screen.getAllByLabelText("1 değişiklik kaydedilmedi")).toHaveLength(2);
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    await waitFor(() => expect(bar()!.textContent).toContain("2 değişiklik kaydedildi; 1 tanesi yeniden başlatmadan sonra geçerli olur"));
    const puts = calls.filter((c) => c.key.startsWith("PUT"));
    expect(puts.map((c) => [c.key, c.body, c.headers["If-Match"], c.headers["X-CSRF"]])).toEqual([
      ["PUT /settings/appointments.timeout_ms", { value: 8000 }, "7", CSRF],
      ["PUT /settings/pen_sound.volume", { value: 0.3 }, "8", CSRF],
    ]);
    expect(row("pen_sound.volume").textContent).toContain("varsayılandan farklı");
  });

  it("checks every field before anything is sent, and Vazgeç takes every change back", async () => {
    const calls = renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS), "GET /secrets": json({ items: [] }) });
    await openSection("ses-maskot");
    await waitFor(() => expect(row("pen_sound.volume")).toBeTruthy());
    fireEvent.change(within(row("pen_sound.volume")).getByRole("textbox"), { target: { value: "2" } });
    fireEvent.click(within(bar()!).getByRole("button", { name: "Kaydet" }));
    expect(within(row("pen_sound.volume")).getByRole("alert").textContent).toBe("En çok 1 olmalı.");
    expect(bar()!.textContent).toContain("1 alan hatalı");
    expect(calls.some((c) => c.key.startsWith("PUT"))).toBe(false);
    fireEvent.click(within(bar()!).getByRole("button", { name: "Vazgeç" }));
    expect((within(row("pen_sound.volume")).getByRole("textbox") as HTMLInputElement).value).toBe("0.15");
    expect(bar()).toBeNull();
  });

  it("asks before leaving the page with changes not saved", async () => {
    renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS), "GET /secrets": json({ items: [] }) });
    await waitFor(() => expect(row("appointments.timeout_ms")).toBeTruthy());
    const leave = () => {
      const e = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect(leave()).toBe(false);
    fireEvent.change(within(row("appointments.timeout_ms")).getByRole("textbox"), { target: { value: "6000" } });
    expect(leave()).toBe(true);
  });

  it("on a conflict loads the current values and keeps the draft", async () => {
    let reads = 0;
    renderInShell(<SettingsScreen />, {}, {
      "GET /settings": () => {
        reads += 1;
        return json(reads === 1 ? SETTINGS : { ...SETTINGS, version: 3, values: { ...SETTINGS.values, "colleague.name": "Deniz" }, changed: ["colleague.name"] });
      },
      "GET /secrets": json({ items: [] }),
      "PUT /settings/colleague.name": refused(409, "version_conflict"),
    });
    await openSection("sunucu");
    await waitFor(() => expect(row("colleague.name")).toBeTruthy());
    fireEvent.change(within(row("colleague.name")).getByRole("textbox"), { target: { value: "Ece" } });
    fireEvent.click(within(bar()!).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(within(row("colleague.name")).getByRole("alert").textContent).toContain("başka bir oturumda değişti"));
    await waitFor(() => expect(reads).toBe(2));
    expect((within(row("colleague.name")).getByRole("textbox") as HTMLInputElement).value).toBe("Ece");
    expect(row("colleague.name").textContent).toContain("varsayılandan farklı");
  });

  it("finds a setting by words in every section ('randevu süre') and opens a search link at its field", async () => {
    renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS), "GET /secrets": json({ items: [] }) });
    await waitFor(() => expect(row("appointments.timeout_ms")).toBeTruthy());
    fireEvent.change(screen.getByRole("searchbox", { name: "Ayarlarda ara" }), { target: { value: "randevu süre" } });
    expect(screen.getByRole("heading", { level: 2, name: /Arama: \d+ ayar, tüm bölümlerde/ })).toBeTruthy();
    expect(row("appointments.timeout_ms").textContent).toContain("Randevu servisi");
    fireEvent.change(screen.getByRole("searchbox", { name: "Ayarlarda ara" }), { target: { value: "" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Yalnızca varsayılandan farklı olanlar" }));
    expect(document.querySelectorAll("[data-key]").length).toBe(0);
    cleanup();
    window.history.replaceState(null, "", "/ayarlar/?hl=setting%3Atts.wire");
    renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS), "GET /secrets": json({ items: [] }) });
    expect(await screen.findByRole("heading", { level: 2, name: "Metinden konuşmaya (TTS)" })).toBeTruthy();
    expect(row("tts.wire")).toBeTruthy();
  });

  it("never shows a key: a 'paste new' field says when it last changed; it is saved and deleted with the bar", async () => {
    const calls = renderInShell(<SettingsScreen />, {}, {
      "GET /settings": json(SETTINGS),
      "GET /secrets": json(SECRET_ROWS),
      "PUT /secrets/appointments.api_key": new Response(null, { status: 204 }),
      "DELETE /secrets/appointments.api_key": new Response(null, { status: 204 }),
    });
    await waitFor(() => expect(document.querySelector('[data-secret="appointments.api_key"]')).toBeTruthy());
    const key = document.querySelector<HTMLElement>('[data-secret="appointments.api_key"]')!;
    expect(key.textContent).toContain("Randevu hizmeti anahtarı");
    expect(key.textContent).toMatch(/Girildi · son değişiklik/);
    expect(key.textContent).not.toContain("ab12");
    const field = within(key).getByLabelText("Randevu hizmeti anahtarı") as HTMLInputElement;
    expect(field.type).toBe("password");
    expect(field.value).toBe("");
    fireEvent.change(field, { target: { value: "yeni-anahtar-0001" } });
    expect(bar()!.textContent).toContain("1 değişiklik kaydedilmedi");
    fireEvent.click(within(bar()!).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(calls.some((c) => c.key === "PUT /secrets/appointments.api_key")).toBe(true));
    expect(calls.find((c) => c.key === "PUT /secrets/appointments.api_key")!.body).toEqual({ value: "yeni-anahtar-0001" });
    await waitFor(() => expect((within(key).getByLabelText("Randevu hizmeti anahtarı") as HTMLInputElement).value).toBe(""));
    fireEvent.click(within(key).getByRole("button", { name: "Anahtarı sil" }));
    fireEvent.click(within(bar()!).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(calls.some((c) => c.key === "DELETE /secrets/appointments.api_key")).toBe(true));
    // The paid cloud providers' keys are not asked for on the pod.
    await openSection("sorular-medya");
    expect(document.querySelector('[data-secret="elevenlabs.api_key"]')).toBeNull();
    expect(screen.getByText(/Bulut ses ve video sağlayıcıları bu kurulumda kapalıdır/)).toBeTruthy();
  });

  it("is read-only for a role that cannot change settings", async () => {
    renderInShell(<SettingsScreen />, { roles: ["auditor"] }, { "GET /settings": json(SETTINGS), "GET /secrets": json(SECRET_ROWS) });
    await waitFor(() => expect(row("appointments.timeout_ms")).toBeTruthy());
    expect(screen.getByText(/ayarları değiştiremez/)).toBeTruthy();
    expect((within(row("appointments.timeout_ms")).getByRole("textbox") as HTMLInputElement).disabled).toBe(true);
    fireEvent.change(within(row("appointments.timeout_ms")).getByRole("textbox"), { target: { value: "6000" } });
    expect(bar()).toBeNull();
    expect(screen.queryByRole("button", { name: /^Kaydet/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Anahtarı sil" })).toBeNull();
  });

  it("names options and edits the welcome lines one row per line, saved with the bar", async () => {
    const calls = renderInShell(<SettingsScreen />, {}, {
      "GET /settings": json({ ...SETTINGS, version: 4 }),
      "GET /secrets": json({ items: [] }),
      "PUT /settings/host.intro_lines": (init) => json({ key: "host.intro_lines", value: JSON.parse(String(init.body)).value, version: 5 }),
    });
    await openSection("sunucu");
    await waitFor(() => expect(row("colleague.mode")).toBeTruthy());
    const mode = within(row("colleague.mode")).getByRole("combobox", { name: "Ekip arkadaşı görünümü" }) as HTMLSelectElement;
    expect([...mode.options].map((o) => o.textContent)).toEqual(["Görüntülü", "Yalnız ses", "Kapalı"]);
    expect(row("colleague.mode").textContent).toContain("Yalnız ses");
    const lines = within(row("host.intro_lines"));
    const defaults = SETTINGS.items.find((i) => i.key === "host.intro_lines")!.default as string[];
    expect(lines.getAllByRole("textbox").map((i) => (i as HTMLInputElement).value)).toEqual(defaults);
    expect(lines.getByRole("group", { name: "Karşılama cümleleri" })).toBeTruthy();
    // An empty new line is not a change; text in it is.
    fireEvent.click(lines.getByRole("button", { name: "Satır ekle: Karşılama cümleleri" }));
    expect(lines.getAllByRole("textbox").length).toBe(4);
    expect(bar()).toBeNull();
    fireEvent.change(lines.getByRole("textbox", { name: "Karşılama cümleleri, 4. satır" }), { target: { value: "Deneme cümlesi, {colleague_name} burada." } });
    fireEvent.click(lines.getByRole("button", { name: "1. satırı sil: Karşılama cümleleri" }));
    fireEvent.click(within(bar()!).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(calls.some((c) => c.key === "PUT /settings/host.intro_lines")).toBe(true));
    expect(calls.find((c) => c.key === "PUT /settings/host.intro_lines")!.body).toEqual({ value: [...defaults.slice(1), "Deneme cümlesi, {colleague_name} burada."] });
    // Six lines at most: the add button stops there.
    for (let n = 0; n < 3; n += 1) fireEvent.click(lines.getByRole("button", { name: "Satır ekle: Karşılama cümleleri" }));
    expect((lines.getByRole("button", { name: "Satır ekle: Karşılama cümleleri" }) as HTMLButtonElement).disabled).toBe(true);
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

const cleanupAll = () => cleanup();

describe("setting texts", () => {
  const t = (lang: "tr" | "en") => (key: MessageKey, vars?: Record<string, string | number>) => translate(lang, key, vars);

  it("every registry key has a name and a help line in Turkish and English, and every option a name", () => {
    for (const item of SETTINGS.items) {
      for (const lang of ["tr", "en"] as const) {
        const label = MESSAGES[lang][`setting.${item.key}` as MessageKey];
        const help = MESSAGES[lang][`setting.${item.key}.help` as MessageKey];
        expect(label, `${lang} label of ${item.key}`).toBeTruthy();
        expect(label, `${lang} label of ${item.key}`).not.toBe(item.key);
        expect(help, `${lang} help of ${item.key}`).toBeTruthy();
        for (const option of SETTINGS.limits?.[item.key]?.enum ?? []) {
          expect(MESSAGES[lang][`setting.${item.key}=${option}` as MessageKey], `${lang} option ${option} of ${item.key}`).toBeTruthy();
        }
      }
    }
    // No text for a key the registry does not have: the catalogue follows the registry.
    const keys = new Set(SETTINGS.items.map((i) => i.key));
    for (const name of Object.keys(MESSAGES.tr).filter((k) => k.startsWith("setting."))) {
      const key = name.slice("setting.".length).replace(/\.help$/, "").replace(/=.*$/, "");
      expect(keys.has(key), name).toBe(true);
    }
    expect(settingLabel("tr", "colleague.mode")).toBe("Ekip arkadaşı görünümü");
    expect(optionLabel("tr", "colleague.mode", "voice_only")).toBe("Yalnız ses");
    expect(optionLabel("en", "colleague.mode", "voice_only")).toBe("Voice only");
    expect(settingHelp("tr", "host.intro_lines")).toContain("{colleague_name}");
    // A key this build has no text for still shows: by its key.
    expect(settingLabel("tr", "yeni.ayar")).toBe("yeni.ayar");
  });

  it("states the bounds in the reader's language from the registry's limits", () => {
    const b = (lang: "tr" | "en", key: string) => boundsText(t(lang), lang, SETTINGS.items.find((i) => i.key === key)!, SETTINGS.limits![key]);
    expect(b("tr", "voice.rate_default")).toBe("0,5 ile 2 arasında bir sayı");
    expect(b("en", "voice.rate_default")).toBe("A number from 0.5 to 2");
    expect(b("tr", "access.booth_port")).toBe("1024 ile 65535 arasında bir tam sayı");
    expect(b("tr", "previsit.retention_days")).toBe("30 ile 36500 arasında bir tam sayı; boş bırakılabilir");
    expect(b("tr", "host.intro_lines")).toBe("1–6 satır; satır başına 1–400 karakter; tek satır; < > kullanılmaz");
    expect(b("tr", "colleague.name")).toBe("En çok 40 karakter; tek satır; { } < > kullanılmaz");
    expect(b("tr", "stt.url")).toBe("En çok 2048 karakter; http:// ya da https:// ile başlayan adres");
    expect(b("tr", "colleague.mode")).toBe("Listedeki seçeneklerden biri");
    expect(b("tr", "pen_sound.enabled")).toBe("Açık ya da kapalı");
    expect(b("tr", "appointments.field_map")).toBe("En çok 64 eşleme");
    // No English registry text and no backticks reach the page.
    for (const item of SETTINGS.items) expect(b("tr", item.key), item.key).not.toMatch(/chars|one of|`/);
  });
});

describe("records model", () => {
  it("shortens ids, writes visit days and locks the stored page", () => {
    expect(shortId("0b7e4a51-3c1d-4f6e-9a2b-1d2c3e4f5a61")).toBe("0b7e4a51");
    expect(visitDate("tr", "2026-12-19")).toBe("19.12.2026");
    expect(visitDate("en", "2026-12-19")).toBe("2026-12-19");
    const meta = `<meta http-equiv="Content-Security-Policy" content="${PAGE_POLICY}">`;
    expect(pageSrcdoc("<!doctype html><html><head><title>x</title></head><body>y</body></html>")).toBe(`<!doctype html><html><head>${meta}<title>x</title></head><body>y</body></html>`);
    expect(pageSrcdoc("<p>y</p>")).toBe(`<!doctype html><head>${meta}</head><p>y</p>`);
    expect(pageSrcdoc("<!DOCTYPE html><p>y</p>")).toBe(`<!DOCTYPE html><head>${meta}</head><p>y</p>`);
    expect(PAGE_POLICY).toContain("default-src 'none'");
    expect(PAGE_POLICY).not.toMatch(/script-src|unsafe-eval/);
  });
});

describe("PodResearchScreen", () => {
  const RID = "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0b";
  const LIST = { items: [{ research_id: RID, created_at: "2026-12-18", language: "tr", chunks: 2, delete_after: "2036-12-16" }], total: 1, offset: 0, limit: 50, retention_days: 3650 };
  const DETAIL = { research_id: RID, created_at: "2026-12-18", language: "tr", delete_after: "2036-12-16", chunks: [{ n: 1, text: "Üç gündür başım ağrıyor.", audio: true }, { n: 2, text: null, audio: false }] };
  beforeEach(() => {
    pathname = "/arastirma/";
  });

  it("is the admin role's page only", () => {
    expect(pageAt("/arastirma/")?.id).toBe("arastirma");
    expect(pagesFor(["records_viewer"]).map((p) => p.id)).not.toContain("arastirma");
    expect(pagesFor(["auditor"]).map((p) => p.id)).not.toContain("arastirma");
  });

  it("lists records by research id and date, with the retention period", async () => {
    search = "";
    renderInShell(<PodResearchScreen />, {}, { "GET /research": json(LIST) });
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Toplu indirme", "Araştırma kimliği", "Tarih", "Dil", "Cümle", "Silinme tarihi"]);
    const cells = within(screen.getByRole("row", { name: /0193d2c4/ })).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["", "0193d2c4", "2026-12-18", "tr", "2", "2036-12-16"]);
    expect(screen.getByRole("link", { name: "Aç 0193d2c4" }).getAttribute("href")).toBe(`/arastirma/?id=${RID}`);
    expect(screen.getByText(/Saklama süresi: 3650 gün/)).toBeTruthy();
  });

  it("downloads the ticked records, or a date range, as one zip", async () => {
    search = "";
    const zip = () => new Response("PK", { status: 200, headers: { "Content-Type": "application/zip" } });
    const created: Blob[] = [];
    vi.stubGlobal(
      "URL",
      class extends URL {
        static override createObjectURL = (b: Blob) => (created.push(b), "blob:z");
        static override revokeObjectURL = () => undefined;
      },
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const calls = renderInShell(<PodResearchScreen />, {}, { "GET /research": json(LIST), "POST /research/download": () => zip() });
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    const selected = screen.getByRole("button", { name: "Seçilenleri indir (0)" }) as HTMLButtonElement;
    expect(selected.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "0193d2c4 kaydını seç" }));
    fireEvent.click(screen.getByRole("button", { name: "Seçilenleri indir (1)" }));
    await waitFor(() => expect(created).toHaveLength(1));
    const download = screen.getByRole("heading", { name: "Toplu indirme" }).closest("section")!;
    fireEvent.change(within(download).getByLabelText("Başlangıç"), { target: { value: "2026-12-01" } });
    fireEvent.change(within(download).getByLabelText("Bitiş"), { target: { value: "2026-12-18" } });
    fireEvent.click(screen.getByRole("button", { name: "Tarih aralığını indir" }));
    await waitFor(() => expect(created).toHaveLength(2));
    expect(calls.filter((c) => c.key === "POST /research/download").map((c) => c.body)).toEqual([{ research_ids: [RID] }, { from: "2026-12-01", to: "2026-12-18" }]);
    expect(click).toHaveBeenCalledTimes(2);
    click.mockRestore();
  });

  it("shows the read-along's reading data per line and exports it as CSV", async () => {
    search = "";
    const READ = {
      readings: 4,
      participants: 2,
      drop_off: 0.25,
      retention_days: 3650,
      lines: [
        { screen: "question", wording_id: "line", text_sha256: "a".repeat(64), readings: 3, participants: 2, avg_read_ms: 5000, avg_played_ms: 3200, replays_per_reading: 1, from_here_per_reading: 0.67, pauses_per_reading: 1, drop_off: 0.333, scrolled_ahead: 0.333, sources: { provider: 2, forced: 0, estimated: 1, none: 0 } },
      ],
    };
    const created: Blob[] = [];
    vi.stubGlobal(
      "URL",
      class extends URL {
        static override createObjectURL = (b: Blob) => (created.push(b), "blob:c");
        static override revokeObjectURL = () => undefined;
      },
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const csv = () => new Response("research_id\n", { status: 200, headers: { "Content-Type": "text/csv" } });
    const calls = renderInShell(<PodResearchScreen />, {}, { "GET /research": json(LIST), "GET /research/readalong": json(READ), "GET /research/readalong.csv": () => csv() });
    const card = await screen.findByTestId("readalong");
    await waitFor(() => expect(within(card).getByRole("table")).toBeTruthy());
    expect(within(card).getByText("4 okuma, 2 katılımcı, yarıda bırakma oranı 25 %")).toBeTruthy();
    const cells = within(within(card).getAllByRole("row")[1]!).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual([`line · ${"a".repeat(12)}`, "question", "3", "5.0 s", "1.00", "0.67", "33 %", "33 %", "2 / 0 / 1 / 0"]);
    fireEvent.click(within(card).getByRole("button", { name: "CSV olarak indir" }));
    await waitFor(() => expect(created).toHaveLength(1));
    expect(calls.some((c) => c.key === "GET /research/readalong.csv")).toBe(true);
    click.mockRestore();
  });

  it("opens one record and fetches a chunk's audio only when asked", async () => {
    search = `id=${RID}`;
    const wav = new Response("RIFF", { status: 200, headers: { "Content-Type": "audio/wav" } });
    const created: Blob[] = [];
    vi.stubGlobal(
      "URL",
      class extends URL {
        static override createObjectURL = (b: Blob) => (created.push(b), "blob:x");
        static override revokeObjectURL = () => undefined;
      },
    );
    const calls = renderInShell(<PodResearchScreen />, {}, { [`GET /research/${RID}`]: json(DETAIL), [`GET /research/${RID}/chunks/1`]: wav });
    expect(await screen.findByText("Üç gündür başım ağrıyor.")).toBeTruthy();
    expect(screen.getByText("Metin okunamadı.")).toBeTruthy();
    expect(screen.getByText("Ses yok.")).toBeTruthy();
    expect(calls.some((c) => c.key.includes("/chunks/"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Dinle" }));
    await waitFor(() => expect(document.querySelector("audio")?.getAttribute("src")).toBe("blob:x"));
    expect(calls.filter((c) => c.key.includes("/chunks/")).map((c) => c.key)).toEqual([`GET /research/${RID}/chunks/1`]);
    expect(created).toHaveLength(1);
  });
});

describe("BackupsScreen (owner decision 186)", () => {
  const LAST = { status: "ok", ok_at: "2026-12-23T03:00:00Z", attempted_at: "2026-12-23T03:00:00Z", file: "onvizit-20261223T030000Z.dump", bytes: 5 * 1024 * 1024, tables: 88, kept: 7, copied: "off", copy_source: "none" };
  beforeEach(() => {
    pathname = "/yedekler/";
  });

  it("says plainly that there is no copy by default, and where the operator changes it", async () => {
    expect(pageAt("/yedekler/")?.id).toBe("yedekler");
    renderInShell(<BackupsScreen />, {}, {
      "GET /backups": json({ available: true, last: LAST, copy_to: { value: "", set: false }, copy: { result: "off", code: null, at: LAST.ok_at, source: "none" } }),
    });
    expect(await screen.findByText("kopya yok: yedekler yalnızca sunucuda")).toBeTruthy();
    expect(screen.getByText("onvizit-20261223T030000Z.dump")).toBeTruthy();
    expect(screen.getByText("5 MB")).toBeTruthy();
    expect(screen.getByText("88")).toBeTruthy();
    expect(screen.getByText("Kopya yok")).toBeTruthy();
    const change = screen.getByRole("link", { name: "Ayarlar › Yedekler'de değiştir" });
    expect(change.getAttribute("href")).toBe(BACKUP_SETTINGS_HREF);
    expect(BACKUP_SETTINGS_HREF).toBe("/ayarlar/#bolum-yedekler");
  });

  it("shows the folder and a failed copy without a way to change it for a reader", async () => {
    renderInShell(<BackupsScreen />, { roles: ["auditor"] }, {
      "GET /backups": json({ available: true, last: { ...LAST, copied: "failed:not_a_folder", copy_source: "settings" }, copy_to: { value: "/mnt/yedek/onvizit", set: true }, copy: { result: "failed", code: "not_a_folder", at: LAST.ok_at, source: "settings" } }),
    });
    expect(await screen.findByTestId("backup-folder")).toBeTruthy();
    expect(screen.getByTestId("backup-folder").textContent).toBe("/mnt/yedek/onvizit");
    expect(screen.getByText("Kopyalanamadı")).toBeTruthy();
    expect(screen.getByText(/paylaşım bağlı mı\?/)).toBeTruthy();
    expect(screen.queryByText("kopya yok: yedekler yalnızca sunucuda")).toBeNull();
    expect(screen.queryByRole("link", { name: /Ayarlar › Yedekler/ })).toBeNull();
    expect(screen.getByText("Klasörü yalnızca yönetici rolü değiştirebilir.")).toBeTruthy();
  });

  it("before the first backup, and where there is no backup folder", async () => {
    renderInShell(<BackupsScreen />, {}, { "GET /backups": json({ available: true, last: null, copy_to: { value: "", set: false }, copy: null }) });
    expect(await screen.findByText(/Henüz yedek alınmadı/)).toBeTruthy();
    expect(screen.getByText("Henüz kopya denemesi yok.")).toBeTruthy();
  });

  it("the copy folder is a field of Settings › Backups, checked like the API checks it", async () => {
    const item = SETTINGS.items.find((i) => i.key === "backup.copy_to")!;
    expect(item).toMatchObject({ page: "Settings › Backups", takes_effect: "live", applied_by: "backup", default: "" });
    const limits = SETTINGS.limits?.["backup.copy_to"];
    expect(limits?.pattern).toBeTruthy();
    for (const good of ["", "/mnt/yedek/onvizit"]) expect(parseDraft("text", good, limits, false)).toEqual({ ok: true, value: good });
    for (const bad of ["yedek", "//nas/yedek", "smb://kullanici:parola@nas/yedek", "/mnt/../etc"]) expect(parseDraft("text", bad, limits, false).ok, bad).toBe(false);
    window.location.hash = "#bolum-yedekler"; // the redesigned Ayarlar shows one section at a time
    renderInShell(<SettingsScreen />, {}, { "GET /settings": json(SETTINGS) });
    await waitFor(() => expect(row("backup.copy_to")).toBeTruthy());
    // The redesigned Ayarlar (#419): a section of its own under Sistem.
    expect(row("backup.copy_to").closest("section")?.id).toBe("bolum-yedekler");
    expect(row("backup.copy_to").textContent).toMatch(/Uygulayan:?\s*Yedekleme işi \(kurulum aracı\)/);
  });
});

describe("TestPatientsScreen", () => {
  const P = { id: "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0c", label: "kabul-1", tc_masked: "*******0146", first_name: "Test", last_name: "Hasta", sex: "F", age_years: 44, department_code: "dahiliye", department_name: "Dahiliye", doctor_name: "Test Hekim", appointment_time: "10:30", appointment_id: "TEST-kabul-1", updated_at: "2026-12-20T09:00:00Z" };
  beforeEach(() => {
    pathname = "/test-hastalari/";
  });

  it("is the admin role's page only and checks the T.C. number before sending it", async () => {
    expect(pageAt("/test-hastalari/")?.id).toBe("test-hastalari");
    expect(pagesFor(["records_viewer"]).map((p) => p.id)).not.toContain("test-hastalari");
    expect(validTc("10000000146")).toBe(true);
    expect(validTc("10000000147")).toBe(false);
    expect(validTc("01234567890")).toBe(false);
    const calls = renderInShell(<TestPatientsScreen />, {}, {
      "GET /acceptance-patients": json({ items: [P], max: 50 }),
      "POST /acceptance-patients": json(P, 201),
      [`DELETE /acceptance-patients/${P.id}`]: new Response(null, { status: 204 }),
    });
    const tpRow = await screen.findByRole("row", { name: /kabul-1/ });
    expect(within(tpRow).getByRole("rowheader").textContent).toBe("Ayrıntıyı aç: kabul-1");
    // The first cell selects the row for the bulk removal.
    const cells = within(tpRow).getAllByRole("cell").map((c) => c.textContent);
    expect(cells.slice(1, 4)).toEqual(["*******0146 Göster", "Dahiliye", "TEST-kabul-1 · 10:30"]);
    const fill = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    for (const [label, value] of [["Etiket", "kabul-2"], ["Ad", "Test"], ["Soyad", "Hasta"], ["Bölüm kodu", "kardiyoloji"], ["Bölüm adı", "Kardiyoloji"], ["Hekim", "Test Hekim"]] as const) fill(label, value);
    fill("T.C. kimlik no", "10000000147");
    fireEvent.click(screen.getByRole("button", { name: "Kaydet" }));
    expect(await screen.findByText(/geçerli değil/)).toBeTruthy();
    expect(calls.some((c) => c.key === "POST /acceptance-patients")).toBe(false);
    fill("T.C. kimlik no", "10000000146");
    fireEvent.click(screen.getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(calls.some((c) => c.key === "POST /acceptance-patients")).toBe(true));
    const sent = calls.find((c) => c.key === "POST /acceptance-patients")!.body as Record<string, unknown>;
    expect(sent).toMatchObject({ label: "kabul-2", tc: "10000000146", department_code: "kardiyoloji", sex: null, age_years: null, appointment_time: null });
    fireEvent.click(screen.getByRole("button", { name: "kabul-1 test hastasını sil" }));
    await waitFor(() => expect(calls.some((c) => c.key === `DELETE /acceptance-patients/${P.id}`)).toBe(true));
  });
});

describe("TestPatientsScreen: the T.C. number masked (on-site spec A)", () => {
  const P = { id: "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0c", label: "kabul-1", tc_masked: "*******0146", first_name: "Test", last_name: "Hasta", sex: "F", age_years: 44, department_code: "dahiliye", department_name: "Dahiliye", doctor_name: "Test Hekim", appointment_time: "10:30", appointment_id: "TEST-kabul-1", updated_at: "2026-12-20T09:00:00Z" };
  it("shows the last four digits, the whole number on Göster (asked from the API each time), and masks it again", async () => {
    pathname = "/test-hastalari/";
    const calls = renderInShell(<TestPatientsScreen />, {}, {
      "GET /acceptance-patients": json({ items: [P], max: 50 }),
      [`POST /acceptance-patients/${P.id}/reveal`]: json({ id: P.id, tc: "10000000146" }),
    });
    const tpRow = await screen.findByRole("row", { name: /kabul-1/ });
    expect(tpRow.textContent).toContain("*******0146");
    expect(tpRow.textContent).not.toContain("10000000146");
    fireEvent.click(within(tpRow).getByRole("button", { name: "T.C. numarasını göster: kabul-1" }));
    await waitFor(() => expect(tpRow.textContent).toContain("10000000146"));
    expect(calls.filter((c) => c.key === `POST /acceptance-patients/${P.id}/reveal`)).toHaveLength(1);
    expect(calls.find((c) => c.key === `POST /acceptance-patients/${P.id}/reveal`)!.headers["X-CSRF"]).toBe(CSRF);
    expect(window.location.href).not.toContain("10000000146");
    fireEvent.click(within(tpRow).getByRole("button", { name: "T.C. numarasını gizle: kabul-1" }));
    expect(tpRow.textContent).not.toContain("10000000146");
    expect(REVEAL_MS).toBe(30_000);
  });
});

describe("TestingScreen: Test ve kabul (issue 396)", () => {
  const RUNS = {
    runs: [
      { id: "r2", kind: "drill", kit: "0.1.0+r33", phase: "commissioning", passed: true, failed: 0, rows: [{ name: "drill model", ok: true, code: "ok" }], started_at: "2026-12-23T08:50:00Z", finished_at: "2026-12-23T09:00:00Z" },
      { id: "r1", kind: "acceptance", kit: "0.1.0+r33", phase: "commissioning", passed: false, failed: 1, rows: [{ name: "process.api", ok: true, code: "ok" }, { name: "interview kabul-1", ok: false, code: "lookup_failed" }], started_at: "2026-12-23T08:00:00Z", finished_at: "2026-12-23T08:04:30Z" },
    ],
    devices: [
      { id: "d1", label: "sim-kiosk", test: true, enrolled_at: "2026-12-20T09:00:00Z", last_seen_at: "2026-12-23T09:00:00Z", revoked: false },
      { id: "d2", label: "poliklinik-1", test: false, enrolled_at: "2026-12-20T09:00:00Z", last_seen_at: null, revoked: false },
    ],
  };
  it("lists the runs with their rows and marks a kiosk as a test device", async () => {
    pathname = "/test-ve-kabul/";
    const calls = renderInShell(<TestingScreen />, {}, { "GET /testing": json(RUNS), "PUT /testing/devices/d2": json({ ...RUNS.devices[1], test: true }) });
    const runs = await screen.findByRole("table", { name: /Kabul denetimleri ve kesinti tatbikatları/ });
    const failed = within(runs).getByRole("row", { name: /Kabul denetimi/ });
    expect(failed.textContent).toMatch(/Geçmedi · 1\/2 satır/);
    expect(failed.textContent).toContain("0.1.0+r33");
    fireEvent.click(within(failed).getByRole("button", { name: /^2 satır: Kabul denetimi/ }));
    expect(screen.getByRole("list", { name: /Satırlar: Kabul denetimi/ }).textContent).toMatch(/Geçmedi.*interview kabul-1.*lookup_failed/);
    const devices = screen.getByRole("table", { name: "Kayıtlı kiosklar" });
    expect(within(devices).getByRole("row", { name: /sim-kiosk/ }).textContent).toContain("Test cihazı");
    fireEvent.click(within(devices).getByRole("button", { name: "Test cihazı yap: poliklinik-1" }));
    await waitFor(() => expect(calls.some((c) => c.key === "PUT /testing/devices/d2")).toBe(true));
    expect(calls.find((c) => c.key === "PUT /testing/devices/d2")!.body).toEqual({ test: true });
  });

  it("an auditor reads it and changes nothing", async () => {
    pathname = "/test-ve-kabul/";
    renderInShell(<TestingScreen />, { roles: ["auditor"] }, { "GET /testing": json(RUNS) });
    await screen.findByRole("table", { name: "Kayıtlı kiosklar" });
    expect(screen.queryByRole("button", { name: /Test cihazı yap/ })).toBeNull();
  });
});

describe("TracesScreen (RB-50)", () => {
  const TID = "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0d";
  const ROW = { trace_id: TID, started_on: "2026-12-21", department: "dahiliye", language: "tr", red: true, closed: true, open: false, end_reason: "done", questions: 12, replies: 14, unread: 2, reasks: 1, premise_denials: 1, side_questions: 0, model_calls: 9, model_errors: 1 };
  const LIST = { items: [ROW], total: 1, offset: 0, limit: 50, enabled: true, retention_days: 90, departments: ["dahiliye"] };
  const STATS = { traces: 1, red: 1, counts: {}, most_unread: [{ item_id: "chest_pain_present", n: 2 }], most_reasked: [], most_premise_denied: [] };
  const EVENTS = [
    { seq: 1, kind: "screen", t_ms: 0, item_id: null, wording_id: null, speaker: null, data: { screen: "question" } },
    { seq: 2, kind: "question", t_ms: 1200, item_id: "chest_pain_present", wording_id: "7b8d42d9d4ab357e", speaker: "viva", data: { text: "Göğsünüzde ağrı oluyor mu?", source: "pack" } },
    { seq: 3, kind: "reply", t_ms: 5400, item_id: "chest_pain_present", wording_id: null, speaker: null, data: { text: "Ben [AD], numaram [KİMLİK]. hmm", source: "none", candidates: [], unread: true } },
    { seq: 4, kind: "model_call", t_ms: 5600, item_id: null, wording_id: null, speaker: null, data: { lane: "extraction", ok: false, outcome: "deadline", latency_ms: 2500 } },
    { seq: 5, kind: "reply", t_ms: 9100, item_id: "chest_pain_present", wording_id: null, speaker: null, data: { text: "evet sıkışıyor", source: "rules", candidates: [{ value: "yes", confidence: "confident" }], reask: true } },
    { seq: 6, kind: "answer", t_ms: 9800, item_id: "chest_pain_present", wording_id: null, speaker: null, data: { value: "yes", mode: "voice" } },
    { seq: 7, kind: "premise_check", t_ms: 12000, item_id: "pc-1", wording_id: "aa", speaker: "vela", data: { text: "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?", source: "dialogue" } },
  ];
  beforeEach(() => {
    pathname = "/izler/";
  });

  it("is the admin role's page only", () => {
    expect(pageAt("/izler/")?.id).toBe("izler");
    for (const role of ["records_viewer", "auditor"]) expect(pagesFor([role]).map((p) => p.id)).not.toContain("izler");
    expect(pagesFor(["platform_operator"]).map((p) => p.id)).toContain("izler");
  });

  it("lists traces with what went wrong, the summary and the filters in the address", async () => {
    search = "red=true&unread=1";
    const LATENCY = { from: "2026-12-08", to: "2026-12-21", days: [{ day: "2026-12-21", route: "clip", n: 5, p50: 300, p95: 4140, max: 5000 }, { day: "2026-12-21", route: "model:extraction", n: 1, p50: 800, p95: 800, max: 800 }], slowest: [{ day: "2026-12-21", route: "live_tts", ms: 5000, item_id: "onset", wording_id: null, speaker: "vela", trace_id: TID }] };
    const calls = renderInShell(<TracesScreen />, {}, { "GET /traces?red=true&unread=1": json(LIST), "GET /traces/summary?red=true&unread=1": json(STATS), "GET /traces/latency": json(LATENCY) });
    const table = await screen.findByRole("table", { name: "Görüşme izleri" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["İz", "Tarih", "Bölüm", "Kırmızı", "Soru", "Okunamayan", "Yeniden", "Öncül reddi", "Model hatası"]);
    const traceRow = screen.getByRole("row", { name: /0193d2c4/ });
    expect(within(traceRow).getByRole("rowheader").textContent).toBe("0193d2c4");
    const cells = within(traceRow).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["2026-12-21", "dahiliye", "Evet", "12", "2", "1", "1", "1"]);
    expect(screen.getByRole("link", { name: "Aç 0193d2c4" }).getAttribute("href")).toBe(`/izler/?id=${TID}`);
    expect((screen.getByRole("checkbox", { name: "Okunamayan yanıt var" }) as HTMLInputElement).checked).toBe(true);
    expect(await screen.findByText("chest_pain_present")).toBeTruthy();
    expect(screen.getByText(/Saklama süresi: 90 gün/)).toBeTruthy();
    expect(document.body.textContent).toMatch(/TC numarasına ya da ada bağlanmaz/);
    expect(calls.map((c) => c.key)).toContain("GET /traces/summary?red=true&unread=1");
    // RB-57: latency per day and route, and the slowest lines with their trace.
    const lat = await screen.findByRole("table", { name: "Gecikmeler" });
    expect(within(lat).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual([
      ["2026-12-21", "Hazır ses", "5", "300", "4140", "5000"],
      ["2026-12-21", "model:extraction", "1", "800", "800", "800"],
    ]);
    expect(within(screen.getByRole("list", { name: "En yavaş satırlar" })).getByText(/Canlı ses \(Vela\)/)).toBeTruthy();
  });

  it("downloads the filtered traces as JSON Lines", async () => {
    search = "department=dahiliye";
    const created: Blob[] = [];
    vi.stubGlobal(
      "URL",
      class extends URL {
        static override createObjectURL = (b: Blob) => (created.push(b), "blob:j");
        static override revokeObjectURL = () => undefined;
      },
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const calls = renderInShell(<TracesScreen />, {}, {
      "GET /traces?department=dahiliye": json(LIST),
      "GET /traces/summary?department=dahiliye": json(STATS),
      "POST /traces/export": new Response('{"schema":"onvizit.conversation_trace.v1"}\n', { status: 200, headers: { "Content-Type": "application/x-ndjson" } }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Süzülen izleri indir (JSONL)" }));
    await waitFor(() => expect(created).toHaveLength(1));
    expect(calls.find((c) => c.key === "POST /traces/export")?.body).toEqual({ department: "dahiliye" });
    click.mockRestore();
  });

  it("opens one trace as the conversation's flow: each question with the replies and how they were read", async () => {
    search = `id=${TID}`;
    renderInShell(<TracesScreen />, {}, { [`GET /traces/${TID}`]: json({ ...ROW, events: EVENTS }) });
    expect(await screen.findByText("Göğsünüzde ağrı oluyor mu?")).toBeTruthy();
    expect(screen.getByText("Ben [AD], numaram [KİMLİK]. hmm")).toBeTruthy();
    expect(screen.getByText("okunamadı")).toBeTruthy();
    expect(screen.getByText("yeniden yanıt")).toBeTruthy();
    expect(screen.getByText(/Okunan: yes \(confident\)/)).toBeTruthy();
    expect(screen.getByText(/extraction · yanıt yok \(deadline\)/)).toBeTruthy();
    expect(screen.getByText(/Vela · Öncül kontrolü/)).toBeTruthy();
    expect(screen.getByText(/12 soru · 14 yanıt · 2 okunamayan · 1 yeniden · 9 model çağrısı, 1 hata/)).toBeTruthy();
    const turns = turnsOf(EVENTS as Parameters<typeof turnsOf>[0]);
    expect(turns.map((t) => [t.head?.item_id ?? null, t.rest.map((e) => e.seq)])).toEqual([
      [null, [1]],
      ["chest_pain_present", [3, 4, 5, 6]],
      ["pc-1", []],
    ]);
  });
});

describe("ReportsScreen (RB-57)", () => {
  const RID = "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0e";
  const TID = "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0d";
  const R = { id: RID, trace_id: TID, reported_on: "2026-12-21", reported_at: "2026-12-21T09:41:07Z", screen: "question", app_version: "0.1.0", kit_version: "abcdef0123456789", line_key: "f".repeat(32), category: "pronunciation", department: "dahiliye", item_id: "chest_pain_present", wording_id: "7b8d42d9d4ab357e", clip_id: "a".repeat(64), live: false, speaker: "viva", language: "tr", note: "[AD] ses bozuk", handled_at: null, handled_by: null };
  const LINE = {
    line_key: "f".repeat(32),
    count: 4,
    open: 3,
    first_at: "2026-12-20T08:00:00Z",
    last_at: "2026-12-21T09:41:07Z",
    categories: { no_sound: 3, pronunciation: 1 },
    department: "dahiliye",
    item_id: "chest_pain_present",
    label: "Göğüs ağrısı",
    wording_id: "7b8d42d9d4ab357e",
    clip_id: "a".repeat(64),
    live: false,
    language: "tr",
    speaker: "viva",
    screens: ["question"],
    app_versions: ["0.1.0"],
    kit_versions: ["abcdef0123456789"],
    notes: [{ at: "2026-12-21T09:41:07Z", category: "no_sound", note: "[AD] hiç ses yok" }],
    trace_ids: [TID],
  };
  beforeEach(() => {
    pathname = "/bildirimler/";
  });

  it("is the admin role's page only", () => {
    expect(pageAt("/bildirimler/")?.id).toBe("bildirimler");
    for (const role of ["records_viewer", "auditor"]) expect(pagesFor([role]).map((p) => p.id)).not.toContain("bildirimler");
  });

  it("lists reports with the filters in the address, links the line to the catalogue and marks one handled", async () => {
    search = "view=all&category=pronunciation&clip=clip";
    const calls = renderInShell(<ReportsScreen />, {}, {
      "GET /line-reports?category=pronunciation&clip=clip": json({ items: [R], total: 1, offset: 0, limit: 50, counts: { pronunciation: 1 } }),
      [`POST /line-reports/${RID}/handled`]: json({ ...R, handled_at: "2026-12-21T10:00:00Z", handled_by: "yonetici-a" }),
    });
    const table = await screen.findByRole("table", { name: "Satır bildirimleri" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Zaman", "Tür", "Satır", "Konuşan", "Ses", "Ekran ve sürüm", "Not", "Durum"]);
    // The full time, the screen and the booth build.
    expect(within(table).getByText("21 Aralık 2026 12:41")).toBeTruthy();
    expect(within(table).getByText("question · 0.1.0")).toBeTruthy();
    expect(screen.getByText("[AD] ses bozuk")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Katalogda aç" }).getAttribute("href")).toBe("/sorular/?department=dahiliye&item=chest_pain_present");
    expect(screen.getByRole("link", { name: "İzi aç 0193d2c4" }).getAttribute("href")).toBe(`/izler/?id=${TID}`);
    expect((screen.getByLabelText("Tür") as HTMLSelectElement).value).toBe("pronunciation");
    fireEvent.click(screen.getByRole("button", { name: "Ele alındı" }));
    expect(await screen.findByRole("button", { name: "Yeniden aç" })).toBeTruthy();
    expect(calls.find((c) => c.key === `POST /line-reports/${RID}/handled`)?.body).toEqual({ handled: true });
    expect(screen.getByText("Ele alındı: 2026-12-21")).toBeTruthy();
  });

  it("lists by line (the default): the count, the reasons, the clip to play, the question in Sorular, the notes", async () => {
    search = "";
    const calls = renderInShell(<ReportsScreen />, {}, {
      "GET /line-reports/lines": json({ items: [LINE], total: 1, offset: 0, limit: 50 }),
      [`POST /line-reports/lines/${"f".repeat(32)}/handled`]: json({ line_key: "f".repeat(32), changed: 3, count: 4, open: 0 }),
    });
    const item = await screen.findByRole("heading", { name: "Göğüs ağrısı" });
    const card = item.closest("li")!;
    expect(screen.getByRole("link", { name: "Satırlara göre" }).getAttribute("aria-current")).toBe("page");
    expect(within(card).getByLabelText("4 bildirim").textContent).toBe("4");
    expect(card.textContent).toMatch(/3 bekleyen/);
    expect(within(card).getByText("Ses yok: 3")).toBeTruthy();
    expect(within(card).getByText("Telaffuz: 1")).toBeTruthy();
    expect(within(card).getByText("[AD] hiç ses yok")).toBeTruthy();
    const audio = card.querySelector("audio")!;
    expect(audio.getAttribute("src")).toContain(`/catalogue/media/file/voice/${"a".repeat(64)}`);
    expect(audio.getAttribute("aria-label")).toBe("Satırın sesi: Göğüs ağrısı");
    expect(within(card).getByRole("link", { name: "Katalogda aç" }).getAttribute("href")).toBe("/sorular/?department=dahiliye&item=chest_pain_present");
    fireEvent.click(within(card).getByRole("button", { name: "Tümü ele alındı" }));
    expect(await within(card).findByRole("button", { name: "Yeniden aç" })).toBeTruthy();
    expect(calls.find((c) => c.key === `POST /line-reports/lines/${"f".repeat(32)}/handled`)?.body).toEqual({ handled: true });
  });

  it("re-renders a line: finds its catalogue text by the clip, shows the quote, starts only on confirm", async () => {
    search = "view=lines";
    const detail = {
      department: "dahiliye",
      language: "tr",
      languages: ["tr"],
      item: { item_id: "chest_pain_present", label: "Göğüs ağrısı", kind: "yes_no", tier: "T0", section: "s", module: null, red_flag: true, options: [] },
      texts: [
        { key: "item:chest_pain_present:text", field: "text", part: "", text: "Göğsünüzde ağrı var mı?", voice: { state: "ready", clip_sha256: "b".repeat(64) } },
        { key: "item:chest_pain_present:help", field: "help", part: "", text: "Yardım", voice: { state: "ready", clip_sha256: "a".repeat(64) } },
      ],
      followups: { signed: [], live: { enabled: false, allowed: false, recent: [], records_available: false } },
    };
    const quote = { kind: "voice", provider: "cloud", paid: true, item_count: 1, characters: 6, credits: null, cap: null, within_cap: true, confirm_token: "t".repeat(32), expires_at: null };
    const calls = renderInShell(<ReportsScreen />, {}, {
      "GET /line-reports/lines": json({ items: [LINE], total: 1, offset: 0, limit: 50 }),
      "GET /catalogue/departments/dahiliye/questions/chest_pain_present?language=tr": json(detail),
      "POST /catalogue/media/quote": json(quote),
      "POST /catalogue/media/regenerate": json({ id: "j1", status: "queued" }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Bu satırı yeniden üret" }));
    expect(await screen.findByRole("alertdialog", { name: "Yenileme onayı" })).toBeTruthy();
    expect(calls.find((c) => c.key === "POST /catalogue/media/quote")?.body).toEqual({ kind: "voice", department: "dahiliye", language: "tr", keys: ["item:chest_pain_present:help"] });
    expect(calls.find((c) => c.key === "POST /catalogue/media/regenerate")).toBeUndefined();
    fireEvent.click(screen.getByRole("button", { name: "Onayla ve başlat" }));
    expect(await screen.findByText("Yenileme işi başlatıldı. Durumu Sorular sayfasından izleyebilirsiniz.")).toBeTruthy();
    expect(calls.find((c) => c.key === "POST /catalogue/media/regenerate")?.body).toEqual({ confirm_token: "t".repeat(32) });
  });
});

describe("KioskErrorsScreen (booth errors under their reference codes)", () => {
  const ERR = { id: 7, reference: "B-7K3Q", at: "2026-12-23T07:15:00Z", kiosk: "addr:192.0.2.10", kiosk_label: "192.0.2.10", error_class: "rate_limited", endpoint: "/api/v1/booth/lookup", method: "POST", code: "lookup_rate_limited", status: 429, correlation_id: "req-42", source: "server" };
  const NET = { ...ERR, id: 8, reference: "B-AB12", error_class: "network", endpoint: "/api/v1/booth/sessions", code: "network", status: 0, source: "booth", kiosk: "device:k2", kiosk_label: "Giriş kiosku 2" };
  const LIST = {
    items: [NET, ERR],
    total: 2,
    offset: 0,
    limit: 50,
    counts: { rate_limited: 1, lookup_failed: 0, start_failed: 0, network: 1, server: 0, client: 0 },
    kiosks: [{ kiosk: "addr:192.0.2.10", kiosk_label: "192.0.2.10", count: 1 }, { kiosk: "device:k2", kiosk_label: "Giriş kiosku 2", count: 1 }],
    rate_limits: [{ kiosk: "addr:192.0.2.10", kiosk_label: "192.0.2.10", hits: 3, last_at: "2026-12-23T07:15:00Z", wait_s: 41 }],
  };
  beforeEach(() => {
    pathname = "/kiosk-hatalari/";
  });

  it("is in the menu beside Bağlantılar for every admin, with today's count as its badge", async () => {
    expect(pageAt("/kiosk-hatalari/")?.id).toBe("kiosk-hatalari");
    const ids = PANEL_PAGES.map((p) => p.id);
    expect(ids.indexOf("kiosk-hatalari")).toBe(ids.indexOf("baglantilar") + 1);
    for (const role of ["records_viewer", "auditor", "platform_operator"]) expect(pagesFor([role]).map((p) => p.id)).toContain("kiosk-hatalari");
    renderInShell(<p>ekran</p>, {}, { "GET /kiosk-errors/summary": json({ day: "2026-12-23", today: 4, by_class: {}, last_24h: 5, latest_at: null, kiosks_limited_now: 1 }) });
    await waitFor(() => expect(screen.getByRole("link", { name: /^Kiosk hataları,?\s*Bugün 4 kiosk hatası$/ })).toBeTruthy());
    // The redesign's live count on the link (#419), as on Bağlantılar.
    expect(document.querySelector('[data-nav="kiosk-hatalari"] .onp-nav__count')?.textContent).toBe("4");
  });

  it("searches by code, filters by class, kiosk and window, and the operator resets one kiosk's limit", async () => {
    search = "q=b-7k3q&class=rate_limited&window=7d";
    const calls = renderInShell(<KioskErrorsScreen />, {}, {
      "GET /kiosk-errors?q=b-7k3q&class=rate_limited&window=7d": json(LIST),
      "POST /kiosk-errors/reset-limit": json({ kiosk: "addr:192.0.2.10", cleared: 3, reset_by: "yonetici-a", reset_at: "2026-12-23T07:20:00Z" }),
    });
    const table = await screen.findByRole("table", { name: "Kiosk hataları" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Kod", "Zaman", "Kiosk", "Tür", "Uç nokta", "İz kimliği"]);
    expect(within(table).getByText("B-7K3Q")).toBeTruthy();
    expect(within(table).getByText("Deneme sınırı")).toBeTruthy();
    expect(within(table).getByText(/kiosk bildirdi/)).toBeTruthy();
    expect((screen.getByLabelText("Kod ara") as HTMLInputElement).value).toBe("b-7k3q");
    expect((screen.getByLabelText("Hata türü") as HTMLSelectElement).value).toBe("rate_limited");
    expect((screen.getByLabelText("Zaman aralığı") as HTMLSelectElement).value).toBe("7d");
    expect(within(screen.getByLabelText("Kiosk")).getByRole("option", { name: "Giriş kiosku 2 (1)" })).toBeTruthy();
    expect(screen.getByText("Şu anda bekliyor (41 sn)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bu kiosk için sınırı sıfırla" }));
    await screen.findByText(/Sınır sıfırlandı: yonetici-a/);
    const reset = calls.find((c) => c.key === "POST /kiosk-errors/reset-limit")!;
    expect(reset.body).toEqual({ kiosk: "addr:192.0.2.10" });
    expect(reset.headers["X-CSRF"]).toBeTruthy();
    expect(screen.getByText("Şu anda sorgu yapabilir")).toBeTruthy();
  });

  it("an admin without the operator role reads the list but is offered no reset", async () => {
    renderInShell(<KioskErrorsScreen />, { roles: ["auditor"] }, { "GET /kiosk-errors": json(LIST) });
    await screen.findByRole("table", { name: "Kiosk hataları" });
    expect(screen.queryByRole("button", { name: "Bu kiosk için sınırı sıfırla" })).toBeNull();
    expect(screen.getByText("Sıfırlamayı yalnızca platform operatörü yapabilir.")).toBeTruthy();
  });
});

describe("TelemetryScreen (RB-65)", () => {
  const TID = "0193d2c4-7a10-4c3e-9b1a-5f2e8c4d6a0d";
  const hist = (n: number[]) => ["0-1", "1-2", "2-5", "5-10", "10-15", "15+"].map((bucket, i) => ({ bucket, n: n[i] ?? 0 }));
  const PREVISIT_T = {
    from: "2026-11-22",
    to: "2026-12-21",
    department: null,
    departments: ["dahiliye", "kardiyoloji"],
    sessions: 6,
    completed: 2,
    left: 1,
    timed_out: 2,
    in_progress: 1,
    churn_rate: 0.6,
    stopped: {
      minute_histogram: hist([1, 0, 2]),
      minute_p50: 2.5,
      asked_mean: 1.3,
      answered_mean: 0.7,
      by_item: [{ item_id: "fever", n: 2, minute_p50: 2.9, asked_mean: 1.5, answered_mean: 1, screens: { question: 2 } }, { item_id: null, n: 1, minute_p50: 0.5, asked_mean: 0, answered_mean: 0, screens: { consent: 1 } }],
      recent: [{ trace_id: TID, day: "2026-12-21", department: "dahiliye", item_id: "fever", minute: 2.5, asked: 2, answered: 1, outcome: "left" }],
    },
    completion: { minute_histogram: hist([0, 0, 1, 1]), minute_p50: 6, minute_p90: 7.6, asked_mean: 1, answered_mean: 1 },
    days: [{ day: "2026-12-21", completed: 2, left: 1, timed_out: 1, in_progress: 1 }],
  };
  const RESEARCH_T = {
    from: "2026-11-22",
    to: "2026-12-21",
    department: null,
    departments: ["dahiliye"],
    joined: 3,
    participants: 3,
    complete: 1,
    stopped: 2,
    churn_rate: 0.6667,
    recordings: 5,
    minutes: 0.5,
    words_read: 52,
    words_total: 120,
    words_per_minute: 104,
    words_per_minute_p50: 90,
    duration_p50_s: 10,
    stop_words: [{ bucket: "0-9", n: 1 }, { bucket: "10-19", n: 1 }],
    stop_share: [{ bucket: "0-10%", n: 1 }, { bucket: "30-40%", n: 1 }],
    stop_word_p50: 6,
    days: [],
  };
  beforeEach(() => {
    pathname = "/katilim/";
  });

  it("is the admin role's page only", () => {
    expect(pageAt("/katilim/")?.id).toBe("katilim");
    for (const role of ["records_viewer", "auditor", "content_author"]) expect(pagesFor([role]).map((p) => p.id)).not.toContain("katilim");
  });

  it("shows the pre-visit and research drop-off with the filters in the address", async () => {
    search = "from=2026-11-22&department=dahiliye";
    const calls = renderInShell(<TelemetryScreen />, {}, {
      "GET /telemetry/previsit?from=2026-11-22&department=dahiliye": json(PREVISIT_T),
      "GET /telemetry/research?from=2026-11-22&department=dahiliye": json(RESEARCH_T),
    });
    const table = await screen.findByRole("table", { name: "Bırakılan soru" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Soru", "Bırakan", "Dakika (ortanca)", "Sorulan (ort.)", "Yanıtlanan (ort.)"]);
    const rows = within(table).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(rows).toEqual([
      ["fever", "2", "2.9", "1.5", "1"],
      ["İlk sorudan önce", "1", "0.5", "0", "0"],
    ]);
    expect(screen.getByRole("link", { name: "fever" }).getAttribute("href")).toBe("/sorular/?item=fever");
    expect(screen.getAllByText("%60").length).toBeGreaterThan(0);
    expect(screen.getByText("Ortanca 6 dk · %90: 7.6 dk")).toBeTruthy();
    expect(screen.getByRole("link", { name: "İz 0193d2c4" }).getAttribute("href")).toBe(`/izler/?id=${TID}`);
    const research = screen.getByTestId("telemetry-research");
    expect(within(research).getByText("52 / 120")).toBeTruthy();
    expect(within(research).getByText("%67")).toBeTruthy();
    expect(within(screen.getByRole("list", { name: "Okumanın bırakıldığı kelime" })).getAllByRole("listitem")).toHaveLength(2);
    expect((screen.getByLabelText("Bölüm") as HTMLSelectElement).value).toBe("dahiliye");
    expect(document.body.textContent).toMatch(/TC numarasına ya da ada bağlanmaz/);
    expect(calls.map((c) => c.key)).toEqual(expect.arrayContaining(["GET /telemetry/previsit?from=2026-11-22&department=dahiliye", "GET /telemetry/research?from=2026-11-22&department=dahiliye"]));
  });

  it("says so when the range has nothing", async () => {
    search = "";
    renderInShell(<TelemetryScreen />, {}, {
      "GET /telemetry/previsit": json({ ...PREVISIT_T, sessions: 0, stopped: { ...PREVISIT_T.stopped, by_item: [], recent: [] } }),
      "GET /telemetry/research": json({ ...RESEARCH_T, participants: 0, joined: 0 }),
    });
    expect(await screen.findAllByText("Bu aralıkta veri yok.")).toHaveLength(2);
  });
});

describe("RecordsScreen", () => {
  const A = PREVISIT.list.items[0]!.id;
  const B = PREVISIT.list.items[1]!.id;
  beforeEach(() => {
    pathname = "/kayitlar/";
  });

  it("lists the rows with the asked columns, masked identity and no content", async () => {
    search = "red=true&department=KARD";
    // On-site spec C5: with no range in the address the list opens on the last 24 hours at once.
    const day = presetRange("24h");
    const range = `from=${day.from}&to=${day.to}`;
    const calls = renderInShell(<RecordsScreen />, { roles: ["records_viewer"] }, { [`GET /previsit?department=KARD&red=true&${range}`]: json(PREVISIT.list) });
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    expect(calls.filter((c) => c.key.startsWith("GET /previsit")).map((c) => c.key)).toEqual([`GET /previsit?department=KARD&red=true&${range}`]);
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Kayıt no", "Ziyaret tarihi", "Bölüm", "Hasta", "Durum", "Tamamlanma durumu", "Kırmızı", "Revizyon", "Güncellendi", "Hikâye onayı", "ICD"]);
    const first = screen.getByRole("row", { name: /0b7e4a51/ });
    const cells = within(first).getAllByRole("cell").map((c) => c.textContent);
    expect(cells.slice(0, 8)).toEqual(["19.12.2026", "Kardiyoloji", "*********47 · D. K.", "Dolduruldu", "—", "Evet", "2", expect.any(String)]);
    expect(cells.slice(8)).toEqual(["Evet", "Evet"]);
    // The row opens a side drawer with its fields and the way to the whole row.
    fireEvent.click(within(first).getByRole("button", { name: "Ayrıntıyı aç: 0b7e4a51" }));
    const drawer = await screen.findByRole("dialog", { name: "Kayıt 0b7e4a51" });
    expect(within(drawer).getByRole("link", { name: "Kaydı aç: 0b7e4a51" }).getAttribute("href")).toBe(
      `/kayitlar/?id=${A}&geri=${encodeURIComponent(`/kayitlar/?${range}&department=KARD&red=true`)}`,
    );
    fireEvent.keyDown(drawer, { key: "Escape" });
    expect(screen.getByRole("row", { name: /9e1f3a24/ }).textContent).toContain("Kimlik silinmiş");
    // The filters are the page address: the shared GET form of the Görüşmeler group, with the current values.
    const form = screen.getByRole("search", { name: "Görüşme süzgeci" }) as HTMLFormElement;
    expect([form.method, new URL(form.action).pathname]).toEqual(["get", "/kayitlar/"]);
    expect((screen.getByRole("combobox", { name: "Aralık" }) as HTMLSelectElement).value).toBe("24h");
    expect((screen.getByLabelText("Başlangıç") as HTMLInputElement).value).toBe(day.from);
    expect((screen.getByRole("combobox", { name: "Kırmızı" }) as HTMLSelectElement).value).toBe("true");
    expect((screen.getByRole("combobox", { name: "Bölüm" }) as HTMLSelectElement).value).toBe("KARD");
    const body = document.body.textContent ?? "";
    for (const secret of ["10000000147", "Deneme Kişi", "göğüs ağrısı", "Deneme hikâyesi"]) expect(body).not.toContain(secret);
    expect(document.querySelector(".dt-count")?.textContent).toBe("3 kayıttan 1–3");
    expect(screen.queryByRole("button", { name: /indir|dışa aktar|download|export|csv/i })).toBeNull();
  });

  it("says when a filled row's story was not approved, and keeps Dolduruldu for the approved one", async () => {
    // 12-24 review C: "filled" keeps its meaning; the patient's approval is said beside it.
    search = "from=2026-12-01&to=2026-12-19";
    const items = [PREVISIT.list.items[0]!, { ...PREVISIT.list.items[0]!, id: "7d2c9b10-1a2b-4c3d-8e9f-0a1b2c3d4e5f", story_approved: false }];
    renderInShell(<RecordsScreen />, {}, { "GET /previsit?from=2026-12-01&to=2026-12-19": json({ ...PREVISIT.list, total: 2, items }) });
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    const status = (name: RegExp) => within(screen.getByRole("row", { name })).getAllByRole("cell")[3]!.textContent;
    expect(status(/0b7e4a51/)).toBe("Dolduruldu");
    // Owner, 2026-12-26: the label says what is missing, so it is not read as the completion status.
    expect(status(/7d2c9b10/)).toBe("Hikaye onaylanmadı");
  });

  it("shows each written row's completion status in its own column (owner decision 221)", async () => {
    search = "from=2026-12-01&to=2026-12-19";
    const base = PREVISIT.list.items[0]!;
    const items = [
      { ...base, completion_status: "complete" as const },
      { ...base, id: "7d2c9b10-1a2b-4c3d-8e9f-0a1b2c3d4e5f", completion_status: "ended_early" as const },
      { ...base, id: "9e1f2a30-1a2b-4c3d-8e9f-0a1b2c3d4e5f", completion_status: "abandoned" as const },
      { ...base, id: "5a6b7c80-1a2b-4c3d-8e9f-0a1b2c3d4e5f", status: "in_progress", completion_status: null },
    ];
    renderInShell(<RecordsScreen />, {}, { "GET /previsit?from=2026-12-01&to=2026-12-19": json({ ...PREVISIT.list, total: 4, items }) });
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    expect(screen.getByRole("columnheader", { name: /Tamamlanma durumu/ })).toBeTruthy();
    const completion = (name: RegExp) => within(screen.getByRole("row", { name })).getAllByRole("cell")[4]!.textContent;
    expect(completion(/0b7e4a51/)).toBe("Tamamlandı");
    expect(completion(/7d2c9b10/)).toBe("Erken bitirildi");
    expect(completion(/9e1f2a30/)).toBe("Yarıda kaldı");
    expect(completion(/5a6b7c80/)).toBe("—");
  });

  it("pages with the filters kept and says when nothing matches", async () => {
    search = "from=2026-12-01&to=2026-12-19&status=filled&offset=25";
    renderInShell(<RecordsScreen />, {}, { "GET /previsit?from=2026-12-01&to=2026-12-19&status=filled&offset=25": json({ ...PREVISIT.list, total: 60, offset: 25, items: PREVISIT.list.items }) });
    await waitFor(() => expect(screen.getByRole("navigation", { name: "Sayfalar" })).toBeTruthy());
    const pager = within(screen.getByRole("navigation", { name: "Sayfalar" }));
    expect(pager.getByRole("link", { name: "Önceki sayfa" }).getAttribute("href")).toBe("/kayitlar/?from=2026-12-01&to=2026-12-19&status=filled");
    expect(pager.getByRole("link", { name: "Sonraki sayfa" }).getAttribute("href")).toBe("/kayitlar/?from=2026-12-01&to=2026-12-19&status=filled&offset=50");
    expect((screen.getByRole("combobox", { name: "Aralık" }) as HTMLSelectElement).value).toBe("custom");
    // Typing a date keeps the page (the value is read before the update runs).
    fireEvent.change(screen.getByLabelText("Başlangıç"), { target: { value: "2026-12-02" } });
    fireEvent.change(screen.getByLabelText("Bitiş"), { target: { value: "2026-12-20" } });
    expect((screen.getByLabelText("Başlangıç") as HTMLInputElement).value).toBe("2026-12-02");
    expect((screen.getByLabelText("Bitiş") as HTMLInputElement).value).toBe("2026-12-20");
    cleanupAll();
    search = "from=2026-12-01&to=2026-12-19&status=empty";
    renderInShell(<RecordsScreen />, {}, { "GET /previsit?from=2026-12-01&to=2026-12-19&status=empty": json({ ...PREVISIT.list, items: [], total: 0 }) });
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Bu süzgeçlere uyan kayıt yok."));
  });

  it("explains a refused filter", async () => {
    search = "from=2026-12-20&to=2026-12-19";
    renderInShell(<RecordsScreen />, {}, { "GET /previsit?from=2026-12-20&to=2026-12-19": refused(422, "invalid_filter") });
    await waitFor(() => expect(screen.getByText("Süzgeç değeri geçersiz.")).toBeTruthy());
  });

  it("opens one row: summary, tabs with the form JSON, the page in a locked frame, story, ICD, revisions", async () => {
    search = `id=${A}&geri=${encodeURIComponent("/kayitlar/?red=true")}`;
    renderInShell(<RecordsScreen />, { roles: ["records_viewer"] }, { [`GET /previsit/${A}`]: json(PREVISIT.details[A]) });
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Kayıt 0b7e4a51" })).toBeTruthy());
    await waitFor(() => expect(document.querySelector(".onp-facts")).toBeTruthy());
    expect(screen.getByRole("link", { name: "Kayıt listesine dön" }).getAttribute("href")).toBe("/kayitlar/?red=true");
    const summary = document.querySelector(".onp-facts")!.textContent!;
    expect(summary).toContain("rf_chest_pain");
    expect(summary).toContain("*********47 · D. K.");
    expect(summary).not.toContain("10000000147");
    expect(screen.getByText("Gerekli bölümlerin tümü var")).toBeTruthy();

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual(["Form JSON", "Sayfa", "Hikâye", "ICD", "Revizyonlar"]);
    expect(tabs[0]!.getAttribute("aria-selected")).toBe("true");
    const json0 = screen.getByLabelText("Form JSON (son revizyon)");
    expect(json0.textContent).toBe(JSON.stringify(PREVISIT.details[A]!.content_json, null, 2));

    fireEvent.keyDown(tabs[0]!, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Sayfa" }).getAttribute("aria-selected")).toBe("true");
    const frame = screen.getByTitle("Kayıtlı sayfa (son revizyon), betikler kapalı") as HTMLIFrameElement;
    expect(frame.getAttribute("sandbox")).toBe("");
    expect(frame.getAttribute("src")).toBeNull();
    expect(frame.getAttribute("srcdoc")).toContain(`content="${PAGE_POLICY}"`);
    expect(frame.getAttribute("srcdoc")).toContain("Ön vizit formu");

    fireEvent.click(screen.getByRole("tab", { name: "Hikâye" }));
    expect(screen.getByRole("tabpanel").textContent).toContain("Deneme hikâyesi");
    expect(screen.getByRole("tabpanel").textContent).toContain("Hasta onayı:");
    fireEvent.click(screen.getByRole("tab", { name: "ICD" }));
    expect(within(screen.getByRole("tabpanel")).getByRole("table").textContent).toContain("R07.4 · Deneme başlığı");
    fireEvent.click(screen.getByRole("tab", { name: "Revizyonlar" }));
    const revs = within(screen.getByRole("tabpanel")).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[0]!.textContent);
    expect(revs).toEqual(["Bölüm düzeltmesi", "İlk yazım"]);
  });

  it("follows only its own list address back", async () => {
    search = `id=${B}&geri=${encodeURIComponent("https://example.invalid/")}`;
    renderInShell(<RecordsScreen />, {}, { [`GET /previsit/${B}`]: json(PREVISIT.details[B]) });
    await waitFor(() => expect(screen.getByRole("link", { name: "Kayıt listesine dön" }).getAttribute("href")).toBe("/kayitlar/"));
  });

  it("opens a row the booth has not written yet without failing", async () => {
    search = `id=${B}`;
    renderInShell(<RecordsScreen />, {}, { [`GET /previsit/${B}`]: json(PREVISIT.details[B]) });
    await waitFor(() => expect(screen.getByText("Bu kayıtta henüz form içeriği yok.")).toBeTruthy());
    for (const [tab, text] of [
      ["Sayfa", "Bu kayıtta henüz sayfa yok."],
      ["Hikâye", "Bu kayıtta hasta hikâyesi yok."],
      ["ICD", "Bu kayıtta ICD önerisi yok."],
      ["Revizyonlar", "Bu kayıt için henüz revizyon yazılmadı."],
    ] as const) {
      fireEvent.click(screen.getByRole("tab", { name: tab }));
      expect(screen.getByRole("tabpanel").textContent).toBe(text);
    }
    expect(document.querySelector(".onp-parts")).toBeNull();
  });

  it("reveals the identity of this row on request, with the CSRF value, and says when the limit is reached", async () => {
    search = `id=${A}`;
    let reveals = 0;
    const calls = renderInShell(<RecordsScreen />, { roles: ["records_viewer"] }, {
      [`GET /previsit/${A}`]: json(PREVISIT.details[A]),
      [`POST /previsit/${A}/reveal`]: () => {
        reveals += 1;
        return reveals === 1 ? json(PREVISIT.identities[A]) : refused(429, "too_many_reveals", { "Retry-After": "300" });
      },
    });
    await waitFor(() => expect(screen.getByRole("button", { name: "Tam kimliği göster" })).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Tam kimliği göster" }));
    await waitFor(() => expect(document.querySelector(".onp-facts")!.textContent).toContain("TC 10000000147 · Deneme Kişi"));
    expect(calls.find((c) => c.key === `POST /previsit/${A}/reveal`)!.headers).toMatchObject({ "X-CSRF": CSRF });
    fireEvent.click(screen.getByRole("button", { name: "Kimliği gizle" }));
    expect(document.querySelector(".onp-facts")!.textContent).not.toContain("10000000147");
    fireEvent.click(screen.getByRole("button", { name: "Tam kimliği göster" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Kısa sürede çok fazla kimlik gösterildi. 5 dakika sonra yeniden deneyin."));
  });

  it("an erased row offers no reveal", async () => {
    const C = PREVISIT.list.items[2]!;
    search = `id=${C.id}`;
    renderInShell(<RecordsScreen />, {}, { [`GET /previsit/${C.id}`]: json({ ...PREVISIT.details[B], ...C }) });
    await waitFor(() => expect(document.querySelector(".onp-facts")!.textContent).toContain("Kimlik silinmiş"));
    expect(screen.queryByRole("button", { name: "Tam kimliği göster" })).toBeNull();
  });

  it("is a page only operators, records viewers and auditors see", () => {
    expect(pageAt("/kayitlar/")?.roles).toEqual(["platform_operator", "records_viewer", "auditor"]);
    expect(pagesFor(["content_author"]).map((p) => p.id)).not.toContain("kayitlar");
  });
});

describe("connections (RB-38)", () => {
  // The settings page opens one group at a time; these checks read every group at once.
  beforeEach(() => {
    window.location.hash = "#tum";
  });
  afterEach(() => {
    window.location.hash = "";
  });
  const SECRETS = {
    items: [
      { name: "elevenlabs.api_key", used_by: "inference", paired: false, set: false, fingerprint: null, updated_at: null, version: 0 },
      { name: "higgsfield.api_key", used_by: "inference", paired: true, set: true, fingerprint: "ab12cd34", updated_at: "2026-12-19T09:00:00Z", version: 2 },
    ],
  };

  it("probes a hospital service from its own section of Ayarlar", async () => {
    window.location.hash = "#bolum-tts";
    renderInShell(<SettingsScreen />, {}, {
      "GET /settings": json(SETTINGS),
      "GET /secrets": json(SECRETS),
      "POST /probe/tts": json({ target: "tts", ok: false, latency_ms: 12, code: "unauthorized", checked_at: "2026-12-19T09:00:00Z" }),
    });
    const probe = (await screen.findByRole("heading", { name: "Bağlantıyı dene" })).closest("section")!;
    const tts = within(probe).getByText("Yazıyı konuşmaya çevirme (TTS)").closest("li")!;
    fireEvent.click(within(tts).getByRole("button", { name: "Bağlantıyı dene" }));
    expect((await within(tts).findByRole("status")).textContent).toMatch(/anahtar reddedildi.*12 ms/);
    // The paid cloud providers' keys are never asked for on the pod; their probe is not on Ayarlar.
    expect(screen.queryByText(/ElevenLabs/)).toBeNull();
  });

  it("the cloud video probe says the lip-sync model path is unknown until it is set (decision 112)", async () => {
    renderInShell(<ProbeCard canWrite targets={["higgsfield"]} />, {}, {
      "POST /probe/higgsfield": json({ target: "higgsfield", ok: false, latency_ms: 30, code: "model_unknown", checked_at: "2026-12-20T09:00:00Z" }),
    });
    const probe = (await screen.findByRole("heading", { name: "Bağlantı testi" })).closest("section")!;
    const row = within(probe).getByText("Bulut video sağlayıcısı (Higgsfield)").closest("li")!;
    fireEvent.click(within(row).getByRole("button", { name: "Bağlantıyı dene" }));
    expect((await within(row).findByRole("status")).textContent).toMatch(/anahtar geçerli; dudak eşleme modelinin yolu henüz bilinmiyor/);
  });

  it("an auditor sees which keys are set but has no field to change them and no probe button", async () => {
    window.location.hash = "#bolum-randevu";
    renderInShell(<SettingsScreen />, { roles: ["auditor"] }, { "GET /settings": json(SETTINGS), "GET /secrets": json({ items: [{ ...SECRETS.items[1], name: "appointments.api_key" }] }) });
    await waitFor(() => expect(document.querySelector('[data-secret="appointments.api_key"]')).toBeTruthy());
    const key = document.querySelector<HTMLElement>('[data-secret="appointments.api_key"]')!;
    expect(key.textContent).toMatch(/Girildi/);
    expect((key.querySelector("input") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Bağlantıyı dene" })).toBeNull();
  });

  const T0 = "2026-12-23T09:50:00Z";
  const hours = (bad: number, ok = 0) =>
    Array.from({ length: 24 }, (_, i) => ({ hour: new Date(Date.parse("2026-12-22T10:00:00Z") + i * 3600_000).toISOString().replace(".000", ""), ok: i < 17 ? 20 : ok, bad: i < 17 ? 0 : bad, client_error: 0, disabled: 0 }));
  const base = { last_success_at: null, last_error_at: null, last_error_code: null, p50_ms: null, p95_ms: null, calls_1h: 0, calls_24h: 0, error_rate_1h: null, error_rate_24h: null, recent: [], state: "unknown" };
  const marked = (service: string, endpoint: string, mode: string, reason: string) => ({ ...base, service, endpoint, availability: { mode, reason } });
  /** The site on 2026-12-23: the hospital's model refuses connections since 02:56; the rest of ours is up. */
  const SITE = {
    inference_reachable: true,
    endpoints: [
      { ...base, service: "inference", endpoint: "model", state: "down", down_since: "2026-12-22T23:56:00Z", down_for_s: 24840, down_code: "denied", last_success_at: "2026-12-22T23:55:00Z", last_error_at: T0, last_error_code: "denied", calls_24h: 480, error_rate_24h: 0.29, hours: hours(40), recent: [{ at: T0, route: "POST /v1/responses", status: "denied", ms: 2 }] },
      { ...base, service: "api", endpoint: "database", state: "up", p95_ms: 4, calls_24h: 9000, hours: hours(0, 20) },
      { ...base, service: "api", endpoint: "appointments", state: "up", calls_24h: 2, hours: hours(0, 1), last_success_at: T0, recent: [{ at: T0, route: "POST /lookup", status: "404", ms: 70 }] },
      { ...base, service: "inference", endpoint: "stt", state: "up", p95_ms: 131, calls_24h: 40, hours: hours(0, 2) },
      { ...base, service: "inference", endpoint: "tts", state: "up", p95_ms: 141, calls_24h: 40, hours: hours(0, 2) },
      { ...base, service: "inference", endpoint: "tts_secondary", availability: { mode: "standby", reason: "secondary_fallback" } },
      marked("inference", "elevenlabs", "off_onprem", "paid_cloud"),
      marked("inference", "higgsfield", "off_onprem", "paid_cloud"),
      marked("api", "who_map", "off", "icd_disabled"),
      marked("api", "tsa", "not_configured", "tsa_not_set"),
    ],
  };
  const HEALTHY = { inference_reachable: true, endpoints: SITE.endpoints.slice(1) };
  const board = (doc: unknown, extra: Record<string, Route | Response> = {}, session: Partial<SessionInfo> = {}) =>
    renderInShell(<ConnectionsScreen />, session, { "GET /telemetry/endpoints": json(doc), "GET /eval-runs": json({ lanes: ["extraction"], runs: [] }), ...extra });

  it("site: the model down 6 sa 54 dk is one impact banner in the kiosk's terms, with the owner and a message for the team", async () => {
    const write = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: write } });
    board(SITE);
    const banner = (await screen.findByRole("heading", { name: "Kiosk yedek soru sırasıyla çalışıyor" })).closest("section")!;
    expect(banner.getAttribute("role")).toBe("status");
    expect(banner.textContent).toContain("Neden: hastanenin model sunucusu ~6 sa 54 dk yanıt vermiyor (sorumlu: hastane model ekibi). Bizim hizmetlerimiz çalışıyor.");
    expect(banner.textContent).toMatch(/'dan beri \(6 sa 54 dk\) bağlantıyı reddediyor\. Hastalar ve hekimler: sorular sabit sırayla, not özetsiz\./);
    expect(banner.textContent).toContain("Sorumlu: Hastane model ekibi · Bizim hizmetlerimiz çalışıyor · yeniden kurulum gerekmez");
    fireEvent.click(within(banner).getByRole("button", { name: "Ekip için mesajı kopyala" }));
    await waitFor(() => expect(write).toHaveBeenCalledTimes(1));
    const message = (write.mock.calls[0] as unknown as [string])[0];
    expect(message).toMatch(/model sunucusu .*\(6 sa 54 dk\) bağlantıyı reddediyor/);
    expect(message).toContain("Sorumlu: Hastane model ekibi");
    expect(message).not.toMatch(/https?:|\d+\.\d+\.\d+\.\d+|:\d{4,5}\b|anahtar|localhost/); // no host, address, port or key
    fireEvent.click(within(banner).getByRole("button", { name: "Ayrıntıyı aç" }));
    const detail = await screen.findByRole("complementary", { name: "Model sunucusu" });
    expect(within(detail).getByRole("note", { name: "Ne yapmalı" }).textContent).toMatch(/Hastane model ekibine haber verin/);
    expect(detail.textContent).toMatch(/Kiosk ne yapıyor.*Sorular yedek sırayla soruluyor/);
    expect(within(detail).getByRole("list", { name: "Model sunucusu: son çağrılar" }).textContent).toMatch(/denied · 2 ms/);
  });

  it("counts, sorts hata → kontrol → çalışıyor, collapses what is off on purpose, and draws 24 hourly bars (grey: no calls)", async () => {
    board(SITE);
    const counts = await screen.findByRole("list", { name: "Özet" });
    const items = within(counts).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toMatch(/Hata1Model sunucusu/);
    expect(items[2]).toMatch(/Çalışıyor5Veritabanı/);
    expect(items[3]).toMatch(/Bilerek kapalı4.*ElevenLabs/);
    const table = screen.getByRole("table", { name: "Uç noktalar" });
    const names = within(table).getAllByRole("row").slice(1).map((r) => r.querySelector(".cx-row__name")?.textContent ?? r.textContent);
    expect(names[0]).toBe("Model sunucusu");
    const group = within(table).getByRole("button", { name: /4 hizmet bilerek kapalı/ });
    expect(group.getAttribute("aria-expanded")).toBe("false");
    expect(within(table).queryByRole("button", { name: /ElevenLabs/ })).toBeNull();
    fireEvent.click(group);
    const who = within(table).getByRole("button", { name: /WHO ICD/ }).closest("tr")!;
    expect(who.textContent).toMatch(/Bilerek kapalı.*ICD önerileri kapalı/);
    expect(who.textContent).not.toContain("icd.enabled"); // the key is in the tooltip
    expect(who.querySelector("td[title]")?.getAttribute("title")).toBe("Ayar: icd.enabled");
    const model = within(table).getByRole("button", { name: /Model sunucusu/ }).closest("tr")!;
    expect(within(model).getByRole("img").getAttribute("aria-label")).toBe("Son 24 saat: 7 saat hatalı, 17 saat çalıştı");
    expect(model.querySelectorAll(".cx-bar")).toHaveLength(24);
    expect(within(table).getByRole("button", { name: /İkinci seslendirme/ }).closest("tr")!.textContent).toMatch(/Çalışıyor.*Yedek; yalnızca ilk seslendirme/);
    expect(screen.getByText(/“Test et” çağrıları istatistiğe katılmaz/)).toBeTruthy();
    expect(table.textContent).not.toMatch(/Çağrı yok/);
  });

  it("filters by chip (aria-pressed) and searches by name or owner", async () => {
    board(SITE);
    const table = await screen.findByRole("table", { name: "Uç noktalar" });
    const chip = screen.getByRole("button", { name: "Sorunlu" });
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Tümü" }).getAttribute("aria-pressed")).toBe("false");
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Tümü" }));
    fireEvent.change(screen.getByLabelText("Hizmet ya da sorumlu ara"), { target: { value: "bt · randevu" } });
    expect(within(table).getAllByRole("row").slice(1).map((r) => r.querySelector(".cx-row__name")?.textContent)).toEqual(["Randevu hizmeti"]);
  });

  it("a healthy pod is one green line; the clock is a small info line on this page, not the warning on top", async () => {
    pathname = "/baglantilar/";
    api({ "GET /auth/session": json(SESSION), "GET /telemetry/endpoints": json(HEALTHY), "GET /eval-runs": json({ lanes: [], runs: [] }) });
    render(
      <I18nProvider initial="tr">
        <PanelShell navigate={vi.fn()} clockSkewS={-630}>
          <ConnectionsScreen />
        </PanelShell>
      </I18nProvider>,
    );
    expect((await screen.findByText("Tüm hizmetler çalışıyor")).closest("[role=status]")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /Kiosk/ })).toBeNull();
    const notes = screen.getAllByRole("note").filter((n) => /saati/.test(n.textContent ?? ""));
    expect(notes).toHaveLength(1);
    expect(notes[0]!.textContent).toContain("yaklaşık 10,5 dk geride; uygulama farkı ölçüp düzeltiyor; kod reddedilirse 30 sn bekleyip yeniden deneyin; kalıcı düzeltme hastane BT'de.");
    expect(notes[0]!.textContent).not.toMatch(/NTP/);
    expect(screen.getByText(/Son güncelleme \d\d:\d\d · her 30 sn yenilenir/)).toBeTruthy();
    pathname = "/ayarlar/";
  });

  it("\"Şimdi yenile\" reads again; \"Olay kaydı\" lists the outages", async () => {
    const calls = board(SITE, { "GET /telemetry/incidents": json({ incidents: [{ service: "inference", endpoint: "model", started_at: "2026-12-22T23:56:00Z", ended_at: null, code: "denied" }, { service: "api", endpoint: "appointments", started_at: "2026-12-21T08:00:00Z", ended_at: "2026-12-21T08:45:00Z", code: "timeout" }] }) });
    await screen.findByRole("table", { name: "Uç noktalar" });
    // The side menu's count reads the endpoints once too (on-site spec B); "Şimdi yenile" reads them again.
    await waitFor(() => expect(calls.filter((c) => c.key === "GET /telemetry/endpoints")).toHaveLength(2));
    fireEvent.click(screen.getByRole("button", { name: "Şimdi yenile" }));
    await waitFor(() => expect(calls.filter((c) => c.key === "GET /telemetry/endpoints")).toHaveLength(3));
    fireEvent.click(screen.getByRole("button", { name: "Olay kaydı" }));
    const log = await screen.findByRole("list", { name: "Kesintiler" });
    expect(log.textContent).toMatch(/Model sunucusu · sürüyor · denied/);
    expect(log.textContent).toMatch(/Randevu hizmeti · 45 dk sürdü · timeout/);
  });

  it("P0: \"Test et\" says when the health path does not take the key, and is kept out of the statistics; an auditor has none", async () => {
    const calls = board(SITE, { "POST /probe/appointments": json({ target: "appointments", ok: true, latency_ms: 70, code: null, checked_at: T0, via: "lookup", health_status: 401 }) });
    const table = await screen.findByRole("table", { name: "Uç noktalar" });
    const appt = within(table).getByRole("button", { name: /Randevu hizmeti/ });
    fireEvent.click(appt);
    expect(appt.getAttribute("aria-pressed")).toBe("true");
    const detail = screen.getByRole("complementary", { name: "Randevu hizmeti" });
    expect(detail.textContent).toMatch(/Durum✓Çalışıyor/); // the real lookup's 404 "no result" is healthy
    const test = within(detail).getByRole("button", { name: "Test et: Randevu hizmeti" });
    expect(test.textContent).toBe("Test et (istatistiğe katılmaz)");
    expect(test.getAttribute("title")).toMatch(/GET \/health \(T\.C\. numarası gönderilmez\)/);
    fireEvent.click(test);
    const status = await within(detail).findByRole("status");
    expect(status.textContent).toMatch(/Çalışıyor 70 ms Sağlık adresi anahtarı kabul etmedi \(401\); gerçek sorgular ayrıca izleniyor\./);
    expect(calls.filter((c) => c.key === "POST /probe/appointments")).toHaveLength(1);
    cleanup();
    board(SITE, {}, { roles: ["auditor"] });
    fireEvent.click(within(await screen.findByRole("table", { name: "Uç noktalar" })).getByRole("button", { name: /Randevu hizmeti/ }));
    expect(screen.queryByRole("button", { name: /Test et/ })).toBeNull();
  });

  it("a row whose counts restarted with the process says \"yeniden başlatmadan beri\"; the persisted ones \"son 24 sa\"", async () => {
    const fresh = { ...SITE.endpoints[3]!, process_started_at: new Date(Date.now() - 600_000).toISOString(), history_since: null };
    const kept = { ...SITE.endpoints[4]!, process_started_at: new Date(Date.now() - 600_000).toISOString(), history_since: "2026-12-01T00:00:00Z" };
    board({ inference_reachable: true, endpoints: [fresh, kept] });
    fireEvent.click(within(await screen.findByRole("table", { name: "Uç noktalar" })).getByRole("button", { name: /STT/ }));
    expect(screen.getByRole("complementary", { name: /STT/ }).textContent).toContain("Çağrı (yeniden başlatmadan beri)");
    fireEvent.click(screen.getByRole("button", { name: /^Yazıyı konuşmaya/ }));
    expect(screen.getByRole("complementary", { name: /TTS/ }).textContent).toContain("Çağrı (son 24 sa)");
  });

  it("P0: the service objectives in plain Turkish with the cause, and the count against the minimum", async () => {
    const w = (window: string, calls: number, bad: number, burn: number | null, status: string) => ({ window, calls, bad, burn, page_at: window === "1h" ? 14.4 : 6, status });
    board(SITE, {
      "GET /telemetry/slo": json({
        status: "fail",
        min_calls: 10,
        slos: [
          { name: "ranker-fallback", kind: "availability", objective: 97, threshold_ms: null, status: "fail", windows: [w("1h", 15, 15, 33.3, "burning"), w("6h", 40, 40, 33.3, "burning")] },
          { name: "model-availability", kind: "availability", objective: 99, threshold_ms: null, status: "fail", windows: [w("1h", 327, 327, 100, "burning"), w("6h", 900, 900, 100, "burning")] },
          { name: "stt-availability", kind: "availability", objective: 98, threshold_ms: null, status: "no_data", windows: [w("1h", 4, 0, 0, "no_data"), w("6h", 4, 0, 0, "no_data")] },
        ],
      }),
    });
    const list = await screen.findByRole("list", { name: "Hizmet hedefleri" });
    const lines = within(list).getAllByRole("listitem").map((li) => li.textContent);
    expect(lines[0]).toBe("Karşılanmıyor · Soru sıralama: son 1 saatte oturumların tamamı yedek sırada (hedef %97,0). Neden: model erişilemiyor.");
    expect(lines[1]).toBe("Karşılanmıyor · Model görevleri: son 1 saatte isteklerin tamamı yanıtsız kaldı (hedef %99,0). Neden: model erişilemiyor.");
    expect(lines[2]).toBe("Henüz ölçülemiyor · STT 4/10 asgari");
    expect(list.textContent).not.toMatch(/hız|sınır|Yeterli çağrı yok/);
  });

  it("certificates show the date, the days left and \"Hastane BT'den yenilenmesini isteyin\"", async () => {
    board(SITE, {
      "GET /telemetry/certificates": json({
        warn_days: [21, 7, 1],
        endpoints: [
          { endpoint: "stt", status: "warn", code: "expires_21d", pinned: false, days_left: 18, not_after: "2027-01-09T00:00:00Z", spki_sha256: "a".repeat(64) },
          { endpoint: "appointments", status: "fail", code: "expired", pinned: false, days_left: -1, not_after: "2026-12-22T00:00:00Z", spki_sha256: "c".repeat(64) },
          { endpoint: "model", status: "ok", code: "valid", pinned: false, days_left: 300, not_after: "2027-10-19T00:00:00Z" },
        ],
      }),
    });
    const items = within(await screen.findByRole("list", { name: "Sertifikalar" })).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toMatch(/STT.*9 Ocak 2027 tarihinde bitiyor \(18 gün kaldı\)\. Hastane BT'den yenilenmesini isteyin\./);
    expect(items[1]).toMatch(/Süresi doldu \(22 Aralık 2026\); bağlantı kullanılmıyor\. Hastane BT'den yenilenmesini isteyin\..*c{64}/);
    expect(items[2]).toMatch(/Geçerli; 19 Ekim 2027 tarihinde bitiyor \(300 gün kaldı\)\./);
    expect(items.join(" ")).not.toMatch(/a{64}/);
  });

  it("P0, on-prem: the voice and video card and the banner have no credits and no generate button", async () => {
    const off = { total: 4829, credits_per_line: 18.48, credits: 89240, lines: 4829, voice: { lines: 900, characters: 60000, booth_lines: 3 }, balance: { voice_characters: null, video_credits: null }, affordable: { voice: null, video: null }, departments: [], cloud_generation: "off" };
    board(SITE, { "GET /catalogue/media/missing": json(off) });
    const card = (await screen.findByRole("heading", { name: "Ses ve video" })).closest("section")!;
    await waitFor(() => expect(card.textContent).toContain("Eksik ses/video satırları kurum içi seslendirmeyle karşılanıyor; tam kit birleşik paketi getirir. Bulut üretimi bu kurulumda kapalıdır."));
    // No banner in the chrome (on-site spec C1): the card says it, once.
    expect(screen.queryByRole("note", { name: "Eksik ses ve videolar" })).toBeNull();
    for (const where of [card]) {
      expect(where.textContent).not.toMatch(/kredi|ElevenLabs|Higgsfield/);
      expect(within(where).queryByRole("button")).toBeNull();
      expect(within(where).queryByRole("link", { name: "Kalanları tamamla" })).toBeNull();
    }
  });

  it("the model evaluation waits for the model; the backfill of visits without it shows its progress", async () => {
    board(SITE, { "GET /telemetry/backfill": json({ pending: 12, skipped: 3, done: 5, last_round_at: "2026-12-23T00:50:00Z", last_outcome: "model_unavailable" }) });
    expect(await screen.findByText(/Model erişilebilir olduğunda çalıştırılır/)).toBeTruthy();
    const card = (await screen.findByRole("heading", { name: "Model olmadan tamamlanan görüşmeler" })).closest("section")!;
    expect(within(card).getByRole("status").textContent).toMatch(/12 bekliyor · 5 tamamlandı · 3 atlandı/);
    expect(card.textContent).toMatch(/model hâlâ yanıt vermiyor/);
    expect(outageLength(7500)).toBe("2 sa 5 dk");
    expect(outageLength(20)).toBe("1 dk'dan az");
  });

  it("RB-40: shows the last model evaluation of each lane, read-only", async () => {
    board(HEALTHY, {
      "GET /eval-runs": json({
        lanes: ["extraction", "followup"],
        runs: [
          { lane: "extraction", passed: false, ran_at: "2026-12-20T09:00:00Z", metrics: [{ metric: "item_f1", value: 0.5, op: "min", bound: 0.75, passed: false }, { metric: "trap_hits", value: 0, op: "max", bound: 0, passed: true }], telemetry: { cases: 80, errors: 2 } },
          { lane: "followup", passed: true, ran_at: "2026-12-20T09:01:00Z", metrics: [{ metric: "guard_escapes", value: 0, op: "max", bound: 0, passed: true }], telemetry: { cases: 19, errors: 0 } },
        ],
      }),
    });
    const table = await screen.findByRole("table", { name: "Model değerlendirmesi" });
    const ext = within(table).getByRole("row", { name: /Bilgi çıkarma/ });
    expect(ext.textContent).toMatch(/Eşik altında/);
    expect(within(ext).getByRole("list", { name: "Bilgi çıkarma: ölçüler" }).textContent).toMatch(/✗ item_f1: 0,5 \(≥ 0,75\).*✓ trap_hits/);
    expect(ext.textContent).toMatch(/80 \/ 2/);
    expect(within(table).queryByRole("button")).toBeNull();
  });

  it("shows the booth and admin links of every address and the kiosk line", async () => {
    renderInShell(<AccessLinksScreen />, {}, {
      "GET /access": json({ links: [{ booth_url: "https://127.0.0.2:8443", admin_url: "https://127.0.0.2:8444" }, { booth_url: "https://127.0.0.3:8443", admin_url: "https://127.0.0.3:8444" }], kiosk_command: "google-chrome --kiosk https://127.0.0.2:8443" }),
    });
    expect(await screen.findByText("https://127.0.0.3:8443")).toBeTruthy();
    expect(screen.getByText("google-chrome --kiosk https://127.0.0.2:8443")).toBeTruthy();
  });

  it("on-prem P0: no paid-media reminder, credit line or generate button anywhere in the chrome", async () => {
    const missing = { total: 12, credits_per_line: 18.48, credits: 221.76, lines: 20, video_redo: 2, voice: { lines: 9, characters: 640, booth_lines: 3 }, balance: { voice_characters: 100, video_credits: null }, departments: [] };
    const calls = renderInShell(<p>ekran</p>, {}, { "GET /catalogue/media/missing": json(missing) });
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    expect(screen.queryByRole("button", { name: /Bildirimler/ })).toBeNull();
    expect(document.body.textContent).not.toMatch(/kredi|ElevenLabs|Higgsfield|Kalanları tamamla|daha yüksek kalitede yeniden üret/);
    expect(calls.map((c) => c.key)).not.toContain("GET /catalogue/media/missing");
    expect(calls.map((c) => c.key)).not.toContain("POST /catalogue/media/quote");
  });

  it("saves a prompt draft, activates it and rolls back to the shipped version", async () => {
    const detail = {
      id: "note",
      kind: "lane",
      baseline: { version: 1, text: "Doktor notu yaz." },
      active_version: 2,
      versions: [{ version: 2, status: "active", note: "kısalt", sha256: "a".repeat(64), created_at: "2026-12-19T09:00:00Z", created_by: "x", activated_at: null, text: "Kısa not yaz." }],
    };
    const calls = renderInShell(<PromptsScreen />, {}, {
      "GET /prompts": json({ items: [{ id: "note", kind: "lane", baseline_version: 1, active_version: 2, drafts: 0 }] }),
      "GET /prompts/note": json(detail),
      "POST /prompts/note/drafts": json({ version: 3, status: "draft" }, 201),
      "POST /prompts/note/activate": json({ id: "note", active_version: 1 }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Aç" }));
    const text = (await screen.findByLabelText("Metin")) as HTMLTextAreaElement;
    expect(text.value).toBe("Kısa not yaz.");
    fireEvent.change(text, { target: { value: "Daha kısa not yaz." } });
    fireEvent.click(screen.getByRole("button", { name: "Taslak olarak kaydet" }));
    await waitFor(() => expect(calls.find((c) => c.key === "POST /prompts/note/drafts")?.body).toEqual({ text: "Daha kısa not yaz.", note: "" }));
    fireEvent.click(await screen.findByRole("button", { name: "Sürümle gelene dön" }));
    await waitFor(() => expect(calls.find((c) => c.key === "POST /prompts/note/activate")?.body).toEqual({ version: 1 }));
  });
});


describe("pod health alerts", () => {
  const DOC: PodHealthDoc = {
    configured: true,
    status: "fail",
    generated_at: "2026-12-22T11:50:00Z",
    stale: false,
    alerts: [
      { kind: "migration_pending", check: "database", status: "fail", required: true, code: "schema_differs", expected: "0028_y" },
      { kind: "clock", check: "host_clock", status: "warn", required: false, code: "skew", skew_s: 634, note: "this machine's clock is 634 s behind" },
      { kind: "backup", check: "backup", status: "warn", required: false, code: "stale", age_h: 40.5 },
      { kind: "certificate", check: "certificate.stt", status: "warn", required: false, code: "expires_21d", days_left: 18 },
      { kind: "disk", check: "disk", status: "warn", required: false, code: "low_space", free_percent: 7 },
      { kind: "service_down", check: "process.inference", status: "fail", required: true, code: "unreachable" },
    ],
  };

  it("names each alert with its telling number", () => {
    const texts = DOC.alerts.map(alertText);
    expect(texts[0]).toBe("Veritabanı güncellemesi bekliyor (database): beklenen sürüm 0028_y; sunucuda onvizitctl migrate");
    expect(texts[1]).toContain("634 sn geride");
    expect(texts[2]).toContain("son yedek 40.5 saat önce");
    expect(texts[3]).toContain("18 gün kaldı");
    expect(texts[4]).toContain("%7 boş");
    expect(texts[5]).toBe("Hizmet çalışmıyor (process.inference): unreachable");
  });

  it("is on Genel bakış (no banner in the chrome), read once, with the full list on Bağlantılar", async () => {
    pathname = "/";
    const calls = api({ "GET /auth/session": json(SESSION), "GET /telemetry/pod-health": json(DOC) });
    renderShell(<HomeScreen />);
    const list = await screen.findByRole("list", { name: "Sunucu durumu" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
    expect(list.textContent).toContain("Veritabanı güncellemesi bekliyor");
    expect(screen.queryByRole("complementary", { name: "Sunucu durumu uyarısı" })).toBeNull();
    expect(calls.filter((c) => c.key === "GET /telemetry/pod-health")).toHaveLength(1); // read once, never polled
  });

  it("is an operator's concern: other roles neither ask for it nor see it", async () => {
    expect(seesPodHealth(["platform_operator"]) && seesPodHealth(["auditor"])).toBe(true);
    expect(seesPodHealth(["records_viewer", "content_author", "clinical_approver"])).toBe(false);
    const calls = api({ "GET /auth/session": json({ ...SESSION, roles: ["records_viewer"] }), "GET /telemetry/pod-health": json(DOC) });
    renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    expect(screen.queryByRole("complementary", { name: "Sunucu durumu uyarısı" })).toBeNull();
    expect(calls.some((c) => c.key === "GET /telemetry/pod-health")).toBe(false);
    cleanup();
    const none = api({ "GET /telemetry/pod-health": json(DOC) });
    const { container } = render(<PodHealthSection roles={["records_viewer"]} />);
    await waitFor(() => expect(container.innerHTML).toBe(""));
    expect(none).toEqual([]);
  });

  it("shows nothing when all is well or off the pod, and the full list on Bağlantılar", async () => {
    api({ "GET /auth/session": json(SESSION), "GET /telemetry/pod-health": json({ ...DOC, alerts: [] }) });
    renderShell();
    await waitFor(() => expect(screen.getByText("ekran")).toBeTruthy());
    expect(screen.queryByRole("complementary", { name: "Sunucu durumu uyarısı" })).toBeNull();
    cleanup();
    api({ "GET /telemetry/pod-health": json(DOC) });
    render(<PodHealthSection roles={["auditor"]} />);
    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(6);
    expect(items[0]?.textContent).toContain("Acil");
    cleanup();
    api({ "GET /telemetry/pod-health": json({ configured: false, alerts: [] }) });
    const { container } = render(<PodHealthSection roles={["platform_operator"]} />);
    await waitFor(() => expect(container.innerHTML).toBe(""));
  });
  it("lists every retention round's last run, and an overdue one is an alert", async () => {
    const overdue = { kind: "retention", check: "retention.traces", status: "warn" as const, required: false, code: "overdue", hours_since: 5.5, last_ok_at: "2026-12-22T06:20:00Z" };
    expect(alertText(overdue)).toBe("Saklama süresi (silme işi) (Konuşma izleri ve satır bildirimleri): gecikti: son hatasız çalışma 5.5 saat önce");
    expect(alertText({ ...overdue, check: "retention.research", status: "fail", code: "never_ran" })).toBe("Saklama süresi (silme işi) (Araştırma kayıtları): hiç çalışmadı");
    const doc: PodHealthDoc = {
      ...DOC,
      alerts: [overdue],
      jobs: [
        { job: "research", status: "ok", code: "ran", hours_since: 1.2, last_ok_at: "2026-12-22T10:40:00Z", interval_s: 21600, deleted: 0 },
        { job: "session_clips", status: "skipped", code: "not_scheduled", reason: "previsit_off" },
        { job: "traces", status: "warn", code: "overdue", hours_since: 5.5, last_ok_at: "2026-12-22T06:20:00Z", interval_s: 3600 },
      ],
    };
    api({ "GET /telemetry/pod-health": json(doc) });
    render(<PodHealthSection roles={["platform_operator"]} />);
    await screen.findByText("Saklama süresi işleri");
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toHaveLength(4);
    expect(items[1]).toBe("Araştırma kayıtları: son hatasız çalışma 1.2 saat önce (2026-12-22T10:40:00Z)");
    expect(items[2]).toBe("Oturum için üretilen ses klipleri: bu kurulumda çalışmıyor");
    expect(items[3]).toContain("Konuşma izleri ve satır bildirimleri: gecikti");
  });
});

describe("Olay akışı on the pod", () => {
  it("reads the api's audit feed, never the cloud console's metrics path (on-site report: http_404)", async () => {
    const events = {
      source: "audit",
      updated_at: "2099-01-10T09:00:00Z",
      data: [
        { at: "2099-01-10T08:59:00Z", event: "forms.activate", level: "info", text_tr: "Bölüm formu etkinleştirildi", department: "kardiyoloji", service: "api", ref: {} },
        { at: "2099-01-10T08:58:00Z", event: "action.expired", level: "warning", text_tr: "Dört göz onayı süresi doldu", department: null, service: "api", ref: { action_id: "0193b0d2-aaaa-7bbb-8ccc-1234567890ab" } },
      ],
    };
    const calls = renderInShell(
      <RefreshProvider>
        <OpsEventFeed topic="forms" />
      </RefreshProvider>,
      {},
      { "GET /events?limit=12&topic=forms": json(events) },
    );
    expect(await screen.findByText("Bölüm formu etkinleştirildi")).toBeTruthy();
    expect(screen.getByText("Dört göz onayı süresi doldu")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/http_404|Veri alınamadı/);
    expect(calls.map((c) => c.key)).toContain("GET /events?limit=12&topic=forms");
    expect(calls.some((c) => c.key.includes("/bff/ops"))).toBe(false);
  });

  it("an api without the route shows the card's own error, not a crash", async () => {
    renderInShell(
      <RefreshProvider>
        <OpsEventFeed />
      </RefreshProvider>,
    );
    expect(await screen.findByText(/Kod: not_found/)).toBeTruthy();
    expect(screen.getByText(/Kaynak: API/)).toBeTruthy();
  });
});

describe("Bağlantılar: since the last settings change", () => {
  it("says when the endpoint was set again and what its calls since then did", () => {
    expect(sinceChangeText({ changed_at: null, since_change: null })).toBeNull();
    const none = sinceChangeText({ changed_at: "2099-01-10T09:00:00Z", since_change: { calls: 0, error_rate: null, last_success_at: null, last_error_at: null } });
    expect(none).toMatch(/^Ayar değişikliği: .* · sonra 0 çağrı$/);
    const ok = sinceChangeText({ changed_at: "2099-01-10T09:00:00Z", since_change: { calls: 3, error_rate: 0, last_success_at: "2099-01-10T09:01:00Z", last_error_at: null } });
    expect(ok).toMatch(/sonra 3 çağrı · hata oranı %0,0 · son başarılı /);
    expect(ok).not.toMatch(/son hata/);
  });

  it("shows a changed endpoint as waiting for its next call, not as failing", async () => {
    const row = {
      service: "inference",
      endpoint: "tts",
      state: "changed",
      changed_at: "2099-01-10T09:00:00Z",
      since_change: { calls: 0, error_rate: null, last_success_at: null, last_error_at: null },
      last_success_at: null,
      last_error_at: "2099-01-10T08:59:00Z",
      last_error_code: "400",
      p50_ms: 40,
      p95_ms: 60,
      calls_1h: 9,
      calls_24h: 9,
      error_rate_1h: 1,
      error_rate_24h: 1,
      recent: [],
    };
    window.history.replaceState(null, "", "/baglantilar/"); // an earlier test left another tab in the address
    renderInShell(<ConnectionsScreen />, {}, { "GET /telemetry/endpoints": json({ inference_reachable: true, endpoints: [row] }) });
    expect(await screen.findByText("Ayar değişti · çağrı bekleniyor")).toBeTruthy();
    expect(screen.getByText(/Ayar değişikliği: .* · sonra 0 çağrı/)).toBeTruthy();
  });
});

describe("Bağlantılar: the model guard's marks (#414)", () => {
  it("a model name off the allow list reads \"Model izinli değil\" whatever its earlier calls; no name reads Yapılandırılmadı", () => {
    expect(rowState({ state: "up", availability: { mode: "not_allowed", reason: "model_not_allowed" } })).toEqual(["alarm", "Model izinli değil"]);
    expect(rowState({ state: "unknown", availability: { mode: "not_configured", reason: "model_name_not_set" } })).toEqual(["neutral", "Yapılandırılmadı"]);
    expect(rowState({ state: "up", availability: null })).toEqual(["ok", "Çalışıyor"]);
  });
});

describe("text-to-speech voices per booth language", () => {
  it("notes every booth language with no voice of its own, and nothing when each has one", () => {
    const own = (v: boolean) => ({ voice: v ? "v" : "default", own_voice: v, language: "x" });
    expect(voiceNotes({ tr: own(true), en: own(true), ar: own(false), ru: own(false) })).toBe(
      "Arapça, Rusça: kendi sesi yok (Dile göre ses adı), Ses adı ile okunur.",
    );
    expect(voiceNotes({ tr: own(true), ar: own(true) })).toBeNull();
    // A Turkish-only booth needs no voice per language.
    expect(voiceNotes({ tr: own(false) })).toBeNull();
    expect(voiceNotes(undefined)).toBeNull();
  });
});
