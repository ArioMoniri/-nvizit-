import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { DICTS, LANGS } from "@/i18n";
import { tr } from "@/i18n/tr";
import { ApiError } from "@/lib/api";
import { clearBoothEvents, logBoothEvent, recentBoothEvents } from "@/lib/boothEvents";
import { closeFault, micFaultOf } from "@/hooks/useStt";
import { Dialog } from "@/components/Dialog";
import { GlassButton, GlassNotice, SquircleChip } from "@/stage/GlassUi";
import { BOOTH_ERRORS_SIGNED_168, HALT, completedLine, haltLines, haltSigned } from "@/stage/tcErrors";
import { BACK_TO_NUMBER, BOOTH_ERRORS_SIGNED, boothErrorSigned, lookupOutcome, maskTc, startOutcome, tcChecksumOk, tcState, type TcOutcome } from "@/stage/tcErrors";

/** Every outcome of the T.C. entry, the lookup and the session start, as the api and the browser give them. */
const LOOKUP: [string, unknown, TcOutcome][] = [
  ["422 tc_invalid (checksum or length at the api)", new ApiError(422, "tc_invalid", "T.C. kimlik numarası geçersiz.", false), "checksum"],
  ["404 lookup_no_result (no such number, no appointment today, service down, certificate refused)", new ApiError(404, "lookup_no_result", "Randevunuzu bulamadık.", false), "notFound"],
  ["429 lookup_rate_limited", new ApiError(429, "lookup_rate_limited", "Çok fazla deneme.", true), "rateLimited"],
  ["network or TLS between the kiosk and the pod", new ApiError(0, "network", null, true), "network"],
  ["500 from the api", new ApiError(500, "internal_error", null, false), "server"],
  ["502 from the gateway (no body)", new ApiError(502, "http_502", null, true), "server"],
  ["an answer the booth cannot read", new ApiError(200, "invalid_response", null, false), "server"],
  ["401 kiosk not enrolled", new ApiError(401, "device_unknown", null, false), "kiosk"],
  ["a thrown non-api error", new TypeError("x"), "network"],
];
const START: [string, unknown, TcOutcome][] = [
  ["410 lookup_expired", new ApiError(410, "lookup_expired", null, false), "expired"],
  ["422 choice_unknown", new ApiError(422, "choice_unknown", null, false), "gone"],
  ["404 not_found", new ApiError(404, "not_found", null, false), "gone"],
  ["422 department_unavailable (another department or branch)", new ApiError(422, "department_unavailable", null, false), "department"],
  ["409 previsit_busy", new ApiError(409, "previsit_busy", null, false), "elsewhere"],
  ["403 kiosk refused", new ApiError(403, "forbidden", null, false), "kiosk"],
  ["500", new ApiError(500, "internal_error", null, false), "startFailed"],
  ["network", new ApiError(0, "network", null, true), "startFailed"],
];
const ALL: TcOutcome[] = ["short", "checksum", "notFound", "rateLimited", "network", "server", "kiosk", "expired", "gone", "department", "elsewhere", "startFailed"];
const RAW = /tc_invalid|lookup_|rate_limited|previsit|choice_unknown|department_unavailable|not_found|http_\d|network|internal|\b[45]\d\d\b|tc_short|tc_checksum/;

afterEach(() => {
  vi.restoreAllMocks();
  clearBoothEvents();
});

describe("T.C. error states: every outcome maps to one clear state", () => {
  it.each(LOOKUP)("lookup: %s", (_name, err, want) => {
    expect(lookupOutcome(err).outcome).toBe(want);
  });
  it.each(START)("session start: %s", (_name, err, want) => {
    expect(startOutcome(err).outcome).toBe(want);
  });
  it("previsit_exists is not an error (the screen offers to start again)", () => {
    expect(startOutcome(new ApiError(409, "previsit_exists", null, false)).outcome).toBe("exists");
  });

  it.each(LANGS)("%s: every state has a title, one sentence, and no raw code in what the patient reads", (lang) => {
    const t = DICTS[lang];
    for (const outcome of ALL) {
      const s = tcState(outcome, "lookup_no_result", t, { n: 7, wait: 42 });
      expect(s.title.length).toBeGreaterThan(3);
      expect(s.body.length).toBeGreaterThan(8);
      for (const text of [s.title, s.body, s.hint ?? ""]) expect(text).not.toMatch(RAW);
      // Never a staff-call button: "görevliye başvurun" is text only.
      expect(s.actions.every((a) => ["fix", "retry", "clear", "again"].includes(a))).toBe(true);
    }
  });

  it("the actions and what is kept follow the outcome", () => {
    const st = (o: TcOutcome) => tcState(o, "x", tr);
    expect(st("checksum")).toMatchObject({ actions: ["fix", "clear"], keep: true });
    expect(st("notFound")).toMatchObject({ actions: ["fix", "retry"], keep: true, hint: tr.boothErrors.tc.notFoundHint });
    expect(st("network")).toMatchObject({ actions: ["retry", "fix"], keep: true });
    expect(st("short")).toMatchObject({ actions: ["fix"], keep: true });
    expect(st("kiosk")).toMatchObject({ actions: ["again"], keep: false });
    expect(st("expired")).toMatchObject({ actions: ["again"], keep: false });
    expect(tcState("rateLimited", "lookup_rate_limited", tr, { wait: 12 })).toMatchObject({ wait: 12, body: tr.boothErrors.tc.rateLimited.body(12) });
    expect(tcState("short", "tc_short", tr, { n: 9 }).body).toBe(tr.boothErrors.tc.short.body(9));
    for (const o of ["expired", "gone", "department", "elsewhere", "kiosk"] as const) expect(BACK_TO_NUMBER.has(o)).toBe(true);
  });

  it("the check digits are the api's (services/api tc.py)", () => {
    expect(tcChecksumOk("10000000146")).toBe(true);
    expect(tcChecksumOk("10000000147")).toBe(false);
    expect(tcChecksumOk("00000000146")).toBe(false);
    expect(tcChecksumOk("1000000014")).toBe(false);
    expect(tcChecksumOk("1000000014a")).toBe(false);
  });

  it("the kept number shows its last two digits only", () => {
    expect(maskTc("10000000146")).toBe("•••••••••46");
    expect(maskTc("1000000")).toBe("•••••••");
  });

  it("Retry-After is read from a 429", async () => {
    const { createApi } = await import("@/lib/api");
    const api = createApi(async () => new Response(JSON.stringify({ error: { code: "lookup_rate_limited", message_tr: "x", retryable: true } }), { status: 429, headers: { "content-type": "application/json", "Retry-After": "17" } }));
    const err = await api.lookup("10000000146").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).retryAfter).toBe(17);
  });
});

describe("microphone faults", () => {
  it.each([
    ["NotAllowedError", "denied"],
    ["SecurityError", "denied"],
    ["NotFoundError", "no_device"],
    ["OverconstrainedError", "no_device"],
    ["NotReadableError", "busy"],
    ["AbortError", "busy"],
  ])("getUserMedia %s → %s", (name, fault) => {
    expect(micFaultOf(Object.assign(new Error("x"), { name }))).toBe(fault);
  });
  it("socket closes: 4403 is the voice consent, anything else the relay", () => {
    expect(closeFault(4403)).toBe("consent");
    expect(closeFault(4502)).toBe("relay");
    expect(closeFault(4401)).toBe("relay");
    expect(closeFault(1006)).toBe("relay");
  });
  it.each(LANGS)("%s: every fault has a title and what to do, and typing is offered", (lang) => {
    const m = DICTS[lang].boothErrors.mic;
    for (const k of ["denied", "noDevice", "busy", "consent", "relay", "noSpeech"] as const) {
      expect(m[k].title.length).toBeGreaterThan(3);
      expect(m[k].body).not.toMatch(/4403|4502|stt_|mic_/);
    }
    expect(m.type.length).toBeGreaterThan(3);
  });
});

describe("booth events: a code and a trace id, logged, never a number", () => {
  it("records a closed code and a trace id, and keeps the latest for the report", () => {
    const info = vi.spyOn(console, "info").mockImplementation(() => undefined);
    const trace = logBoothEvent("tc", "lookup_no_result", 404);
    expect(trace).toMatch(/^[0-9a-f]{8}$/);
    expect(recentBoothEvents()).toEqual([expect.objectContaining({ area: "tc", code: "lookup_no_result", trace, detail: 404 })]);
    expect(info).toHaveBeenCalledWith(expect.stringContaining(`"trace":"${trace}"`));
    // Anything that is not a closed code (a typed number, free text) is never recorded as such.
    logBoothEvent("tc", "10000000146 ");
    expect(recentBoothEvents().at(-1)!.code).toBe("other");
    expect(JSON.stringify(recentBoothEvents())).not.toContain("10000000146");
  });
});

describe("the shared glass + squircle primitives", () => {
  it("GlassButton, SquircleChip and GlassNotice carry the primitives' classes", () => {
    render(
      <>
        <GlassButton tone="primary">Tekrar dene</GlassButton>
        <SquircleChip selected>Seçili</SquircleChip>
        <GlassNotice title="Başlık" body="Gövde" actions={<GlassButton>Numarayı düzelt</GlassButton>} />
      </>,
    );
    expect(screen.getByRole("button", { name: "Tekrar dene" })).toHaveClass("gl-btn", "gl-btn--primary");
    expect(screen.getByRole("radio", { name: "Seçili" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("alert")).toHaveAttribute("data-ui", "glass-notice");
  });

  it("every Dialog is a GlassDialog (the report, the tired and the idle dialogs included)", () => {
    render(
      <Dialog open title="Bir sorun mu var?" onClose={() => undefined} variant="sheet">
        <p>x</p>
      </Dialog>,
    );
    const d = document.querySelector("dialog")!;
    expect(d).toHaveAttribute("data-ui", "glass-dialog");
    expect(d).toHaveClass("gl-dialog", "gl-surface", "gl-dialog--sheet");
  });

  it("the stylesheet draws the squircle, a 56 px minimum, a focus ring and the fallbacks", () => {
    const css = readFileSync("src/stage/glass-ui.css", "utf8");
    expect(css).toMatch(/@supports \(corner-shape: squircle\)[\s\S]*corner-shape: var\(--gl-shape\)/);
    expect(css).toContain("--gl-shape: var(--squircle-shape, superellipse(1.6))");
    expect(css).toMatch(/\.gl-btn \{[^}]*min-block-size: 3\.5rem/);
    expect(css).toMatch(/\.gl-btn:focus-visible[\s\S]*outline: 0\.1875rem solid/);
    expect(css).toMatch(/\.stg\[data-power="low"\][^{]*\{[^}]*backdrop-filter: none/);
    expect(css).toMatch(/prefers-reduced-transparency: reduce/);
    expect(css).toMatch(/dialog\.gl-dialog::backdrop \{[^}]*backdrop-filter: none/);
  });
});

/**
 * Owner decision 162 (2026-12-23, clinician role) signed these lines as drafted: Turkish, and en/ar/ru on the
 * AI-draft basis of decision 144 (docs/review/signoff-162-tc-mic.md). A changed signed text changes its hash
 * here; a new line must be signed (added to BOOTH_ERRORS_SIGNED with its decision and pinned here), and a line
 * that is not signed is never shown. Decision 166 signed the two lines added beyond the list.
 */
describe("T.C. and microphone lines: signed under owner decision 162 and shown", () => {
  const TC_STATES = ["short", "checksum", "notFound", "rateLimited", "network", "server", "kiosk", "expired", "gone", "department", "elsewhere", "startFailed"] as const;
  const MIC_STATES = ["denied", "noDevice", "busy", "consent", "relay"] as const;
  const TC_WORDS = ["notFoundHint", "rateLimitedNow", "childFound", "childMine", "childNotMine", "fix", "retry", "clear", "again"] as const;
  const text = (v: unknown, slot: string) => (typeof v === "function" ? (v as (x: string) => string)(slot) : String(v));
  /** Every signed line of one language as `[key, text]`, a template with its slot as `{n}` / `{s}`. */
  const signed = (lang: (typeof LANGS)[number]): [string, string][] => {
    const e = DICTS[lang].boothErrors;
    const out: [string, string][] = [];
    for (const k of TC_STATES) {
      out.push([`tc.${k}.title`, e.tc[k].title], [`tc.${k}.body`, text(e.tc[k].body, k === "short" ? "{n}" : "{s}")]);
    }
    for (const k of TC_WORDS) out.push([`tc.${k}`, e.tc[k]]);
    for (const k of MIC_STATES) out.push([`mic.${k}.title`, e.mic[k].title], [`mic.${k}.body`, e.mic[k].body]);
    out.push(["mic.type", e.mic.type], ["mic.retry", e.mic.retry]);
    return out;
  };
  const SIGNED_SHA256: Record<(typeof LANGS)[number], string> = {
    tr: "c19e5dfc81c3ca5d25fa381ff8d69a153b1b09b042af388d5de9a2c87955f946",
    en: "fe1a3bb22438956a66d3d2d6f5462d77498d68a59960befa8a6b149003448ba8",
    ar: "a0879b3a677bfd7a8a0acf197506ee9e684507004e1c33b0e7d1c11735f70b29",
    ru: "ea270fafab956768aa85288307d5b2393de2b5bc350fca8e715b02f559dd73ca",
  };
  it.each(LANGS)("%s: the 45 signed lines are the texts decision 162 signed", (lang) => {
    const lines = signed(lang);
    expect(lines).toHaveLength(45);
    const hash = createHash("sha256").update(JSON.stringify(lines)).digest("hex");
    expect(hash).toBe(SIGNED_SHA256[lang]);
    for (const [key] of lines) expect(boothErrorSigned(key.split(".").slice(0, 2).join("."))).toBe(true);
  });
  it.each(LANGS)("%s: every boothErrors line is signed (decision 162 or 166), none left as a draft", (lang) => {
    const e = DICTS[lang].boothErrors;
    const keys = [...Object.keys(e.tc).map((k) => `tc.${k}`), ...Object.keys(e.mic).map((k) => `mic.${k}`)].sort();
    expect(keys).toEqual(Object.keys(BOOTH_ERRORS_SIGNED).sort());
    const signed162 = new Set(signed(lang).map(([k]) => k.split(".").slice(0, 2).join(".")));
    for (const k of keys) expect(BOOTH_ERRORS_SIGNED[k]).toBe(signed162.has(k) ? 162 : 166);
  });
  const SIGNED_166_SHA256: Record<(typeof LANGS)[number], string> = {
    tr: "cf266ab03941d2b0e52b4025e56c20232d29927a5c58e0403be43b15e7dfe95e",
    en: "352e05fd65b0b7a297e74f4f8a97056e6fda56edfb578a71c4208b2e8cacd88e",
    ar: "5a5b193edded805eac446f981fe2f710baee930754f9c620adaeede5410533ef",
    ru: "414fb6a3812d85f06e15bd3798a66d60c9aee9ae060ed5424883b73c41472f41",
  };
  it.each(LANGS)("%s: the no-speech notice and the last-two-digits sentence are the texts decision 166 signed", (lang) => {
    const e = DICTS[lang].boothErrors;
    const lines = [
      ["tc.masked", e.tc.masked("{a}", "{b}")],
      ["mic.noSpeech.title", e.mic.noSpeech.title],
      ["mic.noSpeech.body", e.mic.noSpeech.body],
    ];
    expect(createHash("sha256").update(JSON.stringify(lines)).digest("hex")).toBe(SIGNED_166_SHA256[lang]);
    expect(boothErrorSigned("tc.masked") && boothErrorSigned("mic.noSpeech")).toBe(true);
  });
  it("an unsigned line is refused: a line not in the signed registry is never shown", () => {
    expect(boothErrorSigned("tc.notFound")).toBe(true);
    expect(boothErrorSigned("mic.noSpeech")).toBe(true);
    expect(boothErrorSigned("mic.someNewDraft")).toBe(false);
    expect(boothErrorSigned("tc.toString")).toBe(false);
  });
});

/**
 * Owner decision 168 (2026-12-23) signed the calm screen's Turkish lines and the completed-pre-visit line;
 * decision 188 (the same day) signed the en/ar/ru lines as drafted. Each language shows its own signed lines,
 * and a completed pre-visit never asks "start again?" in any language.
 */
describe("the calm screen's lines: signed under decisions 168 (tr) and 188 (en/ar/ru)", () => {
  const lines168 = (lang: (typeof LANGS)[number]) => {
    const b = DICTS[lang].boothErrors;
    return [
      ["halt.title", b.halt.title],
      ["halt.body", b.halt.body],
      ["halt.home", b.halt.home],
      ["halt.code", b.halt.code("{kod}")],
      ["completed", b.completed],
    ];
  };
  const SIGNED: Record<(typeof LANGS)[number], string> = {
    tr: "2ca5de679e47d79c1a104bef85e4907cac73372e982b1d9f8549b8b7116b9788",
    en: "6534ba5c2c18b3433a914162f174f8a0e7ed1d8a2745f675048829ed6ee1fb30",
    ar: "1bf22de835ea0028cd834734e6ee075cf5bf6abb99b470787a39f889ed4cd0cc",
    ru: "1a7a11e8797134184a30df666e8d7da1b31ba7d364e662b5eefd8a7d47ff685d",
  };
  it.each(LANGS)("%s: the five lines are the signed texts, and the screen shows them", (lang) => {
    const t = DICTS[lang];
    const lines = lines168(lang);
    expect(createHash("sha256").update(JSON.stringify(lines)).digest("hex")).toBe(SIGNED[lang]);
    expect(lines.map(([k]) => k).sort()).toEqual(Object.keys(BOOTH_ERRORS_SIGNED_168).sort());
    for (const [k] of lines) expect(haltSigned(k!, lang)).toBe(true);
    expect(haltLines(t, lang)).toBe(t.boothErrors.halt);
    expect(completedLine(t, lang)).toBe(t.boothErrors.completed);
    expect(completedLine(t, lang)).not.toBe(t.stage.onboarding.exists);
  });
  it("tr is decision 168's wording", () => {
    expect([tr.boothErrors.halt.title, tr.boothErrors.halt.body, tr.boothErrors.halt.home, tr.boothErrors.halt.code("B-7K3Q"), tr.boothErrors.completed]).toEqual([
      "Şu anda devam edemiyoruz.",
      "Lütfen bir görevliye başvurun.",
      "Başa dön",
      "Kod: B-7K3Q",
      "Bu randevu için ön görüşmeniz tamamlandı.",
    ]);
  });
  it("the calm screen covers rate limit, connection, server, kiosk, department, another screen and the start", () => {
    expect([...HALT].sort()).toEqual(["department", "elsewhere", "kiosk", "network", "rateLimited", "server", "startFailed"]);
  });
});
