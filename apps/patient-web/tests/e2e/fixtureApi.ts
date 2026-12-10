import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import type { Page, Route } from "@playwright/test";

/**
 * Recorded-fixture booth API. Intercepts the browser's same-origin calls (`/bff/*`, `/api/v1/*`)
 * and answers from tests/fixtures, advancing a small scripted session the way services/api does.
 */

const dir = fileURLToPath(new URL("../fixtures/", import.meta.url));
const load = <T = unknown>(name: string): T => JSON.parse(readFileSync(`${dir}${name}`, "utf8")) as T;

type Json = Record<string, unknown>;
type StateName = "consent" | "department" | "narrative" | "confirm" | "question_1" | "question_2" | "question_3" | "red" | "summary" | "readback" | "research" | "done";

export interface Recorded {
  method: string;
  path: string;
  body: unknown;
}

export interface Scenario {
  /** Answering "yes" to the first question triggers the RED rule. */
  redOnFirstYes?: boolean;
  /** Start already signed in with a running session at this state (resume). */
  resumeAt?: StateName;
  mode?: "voice" | "typed";
  /** Booth has research switched on (enables intake audio recording). */
  research?: boolean;
}

export class FixtureApi {
  phase: "signed_out" | "staff" | "session";
  current: StateName;
  summary = load<Json>("summary.json");
  readonly calls: Recorded[] = [];
  private mode: "voice" | "typed";

  constructor(private readonly scenario: Scenario = {}) {
    this.mode = scenario.mode ?? "typed";
    this.phase = scenario.resumeAt ? "session" : "signed_out";
    this.current = scenario.resumeAt ?? "consent";
  }

  state(): Json {
    return { ...load<Json>(`states/${this.current}.json`), mode: this.mode };
  }

  posts(path: string): unknown[] {
    return this.calls.filter((c) => c.method === "POST" && c.path.endsWith(path)).map((c) => c.body);
  }

  async install(page: Page): Promise<void> {
    await page.route("**/bff/**", (route) => this.handle(route));
    await page.route("**/api/v1/**", (route) => this.handle(route));
  }

  private json(route: Route, body: unknown, status = 200) {
    return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  }

  private async handle(route: Route): Promise<void> {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();
    let body: unknown = null;
    const ct = req.headers()["content-type"] ?? "";
    if (method === "POST" && ct.includes("application/json")) body = req.postDataJSON();
    this.calls.push({ method, path, body });

    if (path === "/bff/context") {
      const name = this.phase === "signed_out" ? "context_signed_out.json" : this.phase === "staff" ? "context_staff.json" : "context_session.json";
      const ctx = load<Json>(name);
      if (this.scenario.research) ctx.features = { ...(ctx.features as Json), research_enabled: true };
      return this.json(route, ctx);
    }
    if (path === "/bff/auth/login") {
      // Staff identity provider round trip, condensed: signed in, back to the booth.
      this.phase = "staff";
      return route.fulfill({ status: 303, headers: { location: "/" } });
    }
    if (path === "/bff/reset") {
      this.phase = "signed_out";
      this.current = "consent";
      return this.json(route, { ok: true });
    }
    if (path === "/api/v1/booth/sessions") {
      this.phase = "session";
      this.current = "consent";
      return this.json(route, load("start_session.json"), 201);
    }

    const m = path.match(/^\/api\/v1\/sessions\/[^/]+\/(.+)$/);
    if (!m) return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
    const sub = m[1];
    const b = (body ?? {}) as Json;
    switch (`${method} ${sub}`) {
      case "GET state":
        return this.json(route, this.state());
      case "POST consent":
        this.current = "department";
        return this.json(route, this.state());
      case "POST department":
        this.current = "narrative";
        return this.json(route, this.state());
      case "POST narrative":
        this.current = "confirm";
        return this.json(route, this.state());
      case "POST confirmations":
        this.current = "question_1";
        return this.json(route, this.state());
      case "POST mode":
        this.mode = b.mode === "voice" ? "voice" : "typed";
        return this.json(route, this.state());
      case "POST answers":
        if (this.current === "question_1") this.current = this.scenario.redOnFirstYes && b.value === "yes" ? "red" : "question_2";
        else if (this.current === "question_2") this.current = "question_3";
        else if (this.current === "question_3") this.current = "summary";
        return this.json(route, this.state());
      case "POST finish-early":
        this.current = "summary";
        return this.json(route, this.state());
      case "GET summary":
        return this.json(route, this.summary);
      case "POST summary/edits": {
        const sections = (this.summary.sections as { items: Json[] }[]).map((s) => ({
          ...s,
          items: s.items.map((it) => (it.item_id === b.item_id ? { ...it, value_tr: String(b.value), status: "answered" } : it)),
        }));
        this.summary = { ...this.summary, sections, document_hash: "4b1e0c9d7a2f5e8b3c6d9a0f1e4b7c2d5a8f0e3b6c9d2a5f8e1b4c7d0a3f6e9b" };
        return this.json(route, this.summary);
      }
      case "POST summary/approve":
        this.current = "readback";
        return this.json(route, this.state());
      case "POST readback":
        return this.json(route, { recording_id: "0193a1b2-0003-7000-8000-000000000001", transcript_match: 0.94 });
      case "POST recordings/intake":
        return this.json(route, { recording_id: `0193a1b2-0005-7000-8000-${String(this.posts("/recordings/intake").length).padStart(12, "0")}` }, 201);
      case "POST research":
        this.current = "done";
        return this.json(route, { withdrawal_code: b.consent === true ? "K7QM-2XRP-9DTA" : null });
      case "POST signature":
        this.current = "done";
        return this.json(route, load("signature.json"));
      case "GET done":
        return this.json(route, load("done.json"));
      default:
        return this.json(route, { error: { code: "not_found", message_tr: "Bulunamadı.", retryable: false } }, 404);
    }
  }
}

export const narrativeText = readFileSync(`${dir}narrative.txt`, "utf8");
