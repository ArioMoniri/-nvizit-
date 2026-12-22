import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import BoothError from "@/app/error";
import { BoothApp } from "@/booth/BoothApp";
import { tr } from "@/i18n/tr";
import { LOCK_STATE, lockHistory, navigation, resetBooth } from "@/lib/reset";

/** RB-66: every end of a turn lands on a fresh `/`, and nothing earlier is reachable from the booth. */

type Answer = { status: number; body: unknown };
function mockFetch(answers: Record<string, Answer> = {}) {
  const urls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    urls.push(url);
    const key = Object.keys(answers).find((k) => url.endsWith(k));
    const a = key ? answers[key]! : { status: 200, body: { ok: true } };
    return new Response(JSON.stringify(a.body), { status: a.status, headers: { "content-type": "application/json" } });
  });
  return urls;
}

const replace = vi.fn();
beforeEach(() => {
  replace.mockReset();
  navigation.replace = replace;
  window.history.replaceState(null, "", "/");
});
afterEach(() => {
  vi.useRealTimers();
});

describe("resetBooth", () => {
  it("ends the session at the BFF, drops all storage and replaces the page with /", async () => {
    const urls = mockFetch();
    window.sessionStorage.setItem("x", "1");
    window.localStorage.setItem("y", "1");
    await resetBooth();
    expect(urls).toEqual(["/bff/reset"]);
    expect(window.sessionStorage.length).toBe(0);
    expect(window.localStorage.length).toBe(0);
    expect(replace).toHaveBeenCalledWith("/");
  });

  it("with no BFF (the pod's gateway answers 405) the API ends the session of its cookie", async () => {
    const urls = mockFetch({ "/bff/reset": { status: 405, body: {} } });
    await resetBooth();
    expect(urls).toEqual(["/bff/reset", "/api/v1/booth/reset"]);
    expect(replace).toHaveBeenCalledWith("/");
  });

  it("still leaves the patient's screen when the server cannot be reached", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("offline"));
    await resetBooth();
    expect(replace).toHaveBeenCalledWith("/");
  });

  it("after a RED acknowledgement (the server already ended it) calls nothing and keeps staff signed in", async () => {
    const urls = mockFetch();
    window.sessionStorage.setItem("x", "1");
    await resetBooth({ ended: true });
    expect(urls).toEqual([]);
    expect(window.sessionStorage.length).toBe(0);
    expect(replace).toHaveBeenCalledWith("/");
  });
});

describe("lockHistory", () => {
  it("stands on a sentinel entry and goes back onto it when Back or a swipe leaves it", () => {
    const push = vi.spyOn(window.history, "pushState");
    const stop = lockHistory();
    expect(push).toHaveBeenCalledTimes(1);
    expect(window.history.state?.[LOCK_STATE]).toBe(true);
    // A reload on the sentinel does not stack another one.
    lockHistory()();
    expect(push).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new PopStateEvent("popstate", { state: null }));
    expect(push).toHaveBeenCalledTimes(2);
    expect(window.history.state?.[LOCK_STATE]).toBe(true);
    stop();
    window.dispatchEvent(new PopStateEvent("popstate", { state: null }));
    expect(push).toHaveBeenCalledTimes(2);
  });

  it("resets a page restored from the back/forward cache, and only that", async () => {
    const urls = mockFetch();
    const stop = lockHistory();
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: false }));
    expect(urls).toEqual([]);
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    expect(urls).toEqual(["/bff/reset"]);
    stop();
  });
});

describe("end paths", () => {
  it("RED acknowledged: the booth arrives on /?ended=1 and starts over without asking the BFF", async () => {
    const urls = mockFetch({ "/booth/presentation": { status: 404, body: {} } });
    window.history.replaceState(null, "", "/?ended=1");
    render(<BoothApp />);
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    expect(urls.some((u) => u.endsWith("/bff/reset") || u.endsWith("/bff/context"))).toBe(false);
    expect(window.location.search).toBe("");
  });

  it("the BoothApp locks history while it runs", async () => {
    mockFetch({ "/booth/presentation": { status: 404, body: {} }, "/bff/context": { status: 200, body: { staff: null, session_id: null, features: {}, terms_version: "t", departments: [] } } });
    const view = render(<BoothApp />);
    expect(window.history.state?.[LOCK_STATE]).toBe(true);
    view.unmount();
  });

  it("error fallback: no words of its own, starts over on 'Tekrar deneyin' and on its own after 30 s", async () => {
    mockFetch();
    vi.useFakeTimers();
    render(<BoothError />);
    expect(screen.getByText(tr.common.errorGeneric)).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(replace).toHaveBeenCalledWith("/");
    replace.mockReset();
    vi.useRealTimers();
    fireEvent.click(screen.getByRole("button", { name: tr.common.retry }));
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
  });
});
