import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { BoothApp, SessionRunner } from "@/booth/BoothApp";
import { BOOT_CSS, BOOT_PAGE, BootSplash } from "@/booth/Boot";
import { tr } from "@/i18n/tr";
import type { BoothContext } from "@/lib/schemas";
import { Presentation } from "@/lib/presentation";

/**
 * The boot gate ("the old UI for a moment, then the new one"): until the presentation settings say which
 * view runs, the booth shows only its splash, never the chat view's frame or a loading card drawn with
 * the defaults.
 */
const STAGE = { ui: { mode: "stage" }, host: { intro_lines: [] }, mascot: { enabled: false, clips_enabled: false } };
const SIGNED_OUT = JSON.parse(readFileSync(join(process.cwd(), "tests/fixtures/context_signed_out.json"), "utf8")) as unknown;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const notFound = () => json({ error: { code: "not_found", message_tr: "x", retryable: false } }, 404);

/** fetch with the settings answer held until `release()`; `/bff/context` answers at once. */
function holdPresentation(answer: () => Response, context: () => Response = notFound) {
  let release: () => void = () => undefined;
  const held = new Promise<void>((r) => (release = r));
  const calls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    calls.push(url.replace(/^.*?(\/api\/v1|\/bff)/, "$1"));
    if (url.includes("/booth/presentation")) {
      await held;
      return answer();
    }
    if (url.includes("/bff/context")) return context();
    return notFound();
  });
  return { release: () => release(), calls };
}

const chatFrame = (c: HTMLElement) => c.querySelector(".pw-shell");
const loadingCard = (c: HTMLElement) => c.querySelector(".ov-skeleton");

// The first render of a file loads the screens' chunks (cold transform): allow it more than the default.
const SLOW = 30_000;

describe("boot gate", () => {
  it("pod: the splash until the settings arrive, then the T.C. screen, with no chat frame in between", async () => {
    const api = holdPresentation(() => json(STAGE));
    const { container } = render(<BoothApp />);
    // The context call is already answered (no BFF on the pod); the settings are not.
    await waitFor(() => expect(api.calls).toContain("/bff/context"));
    expect(container.querySelector('[data-boot="splash"]')).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(tr.common.loading);
    expect(chatFrame(container)).toBeNull();
    expect(loadingCard(container)).toBeNull();

    const seen = new Set<string>();
    const watch = new MutationObserver(() => {
      if (chatFrame(container)) seen.add("chatFrame");
      if (loadingCard(container)) seen.add("loadingCard");
    });
    watch.observe(container, { subtree: true, childList: true });
    api.release();
    expect(await screen.findByRole("img", { name: /T\.C\. kimlik numarası/ }, { timeout: 20_000 })).toBeInTheDocument();
    watch.disconnect();
    expect([...seen]).toEqual([]);
    expect(container.querySelector('[data-boot="splash"]')).toBeNull();
  }, SLOW);

  it("cloud: no settings endpoint, the splash gives way to the chat view's sign-in", async () => {
    const api = holdPresentation(notFound, () => json(SIGNED_OUT));
    const { container } = render(<BoothApp />);
    await waitFor(() => expect(api.calls).toContain("/bff/context"));
    // The context is known, the view is not: still the splash, not the sign-in drawn with the defaults.
    expect(container.querySelector('[data-boot="splash"]')).toBeInTheDocument();
    expect(chatFrame(container)).toBeNull();
    api.release();
    expect(await screen.findByRole("heading", { name: tr.signin.title }, { timeout: 20_000 })).toBeInTheDocument();
    expect(container.querySelector('[data-boot="splash"]')).toBeNull();
  }, SLOW);

  it("a session under way loads its state beside the settings, on the splash", async () => {
    const sid = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d";
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => (release = r));
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      calls.push(url);
      if (url.includes("/bff/context")) return json({ ...(SIGNED_OUT as object), session_id: sid });
      await held;
      return url.includes("/booth/presentation") ? json(STAGE) : notFound();
    });
    const { container } = render(<BoothApp />);
    // The state is asked for while the settings are still on their way: the gate adds no round trip.
    await waitFor(() => expect(calls.some((u) => u.endsWith(`/sessions/${sid}/state`))).toBe(true));
    expect(calls.filter((u) => u.includes("/booth/presentation"))).toHaveLength(1);
    expect(container.querySelector('[data-boot="splash"]')).toBeInTheDocument();
    expect(chatFrame(container)).toBeNull();
    expect(loadingCard(container)).toBeNull();
    release();
  }, SLOW);

  it("a session handed the settings reads them once and loads on the splash, not the chat frame", async () => {
    const booth: BoothContext = { staff: null, session_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d", features: { research_enabled: false }, terms_version: "t", departments: [], deployment: "onprem" };
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => (release = r));
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      calls.push(String(input));
      await held;
      return notFound();
    });
    const { container } = render(<SessionRunner booth={booth} sessionId={booth.session_id!} presentation={Presentation.parse(STAGE)} />);
    await waitFor(() => expect(calls.some((u) => u.includes("/state"))).toBe(true));
    expect(container.querySelector('[data-boot="splash"]')).toBeInTheDocument();
    expect(chatFrame(container)).toBeNull();
    expect(calls.some((u) => u.includes("/booth/presentation"))).toBe(false);
    release();
  }, SLOW);

  it("the splash is the stage's page colour, and the critical style says the same", () => {
    const stage = readFileSync(join(process.cwd(), "src/app/stage.css"), "utf8");
    expect(stage).toMatch(new RegExp(`--page:\\s*${BOOT_PAGE};`));
    expect(BOOT_CSS).toContain(`.pw-boot{position:fixed;inset:0;background:${BOOT_PAGE}}`);
    // The body under a document still arriving, under the splash and under the stage: the same colour.
    expect(BOOT_CSS).toContain(`body:not(:has(> :not(script,[hidden],next-route-announcer))),body:has(.pw-boot),body:has(.stg){background:${BOOT_PAGE}}`);
    const { container } = render(<BootSplash />);
    expect(container.firstElementChild).toHaveAttribute("data-boot", "splash");
    expect(container.firstElementChild).toHaveAttribute("aria-busy", "true");
  });
});
