import { describe, expect, it } from "vitest";
import { DICTS, LANGS } from "@/i18n";
import { HALT, haltLines } from "@/stage/tcErrors";

/**
 * Owner request (booth errors): the patient never sees error details. No text the booth bundle renders, in
 * any language, carries an HTTP status code or an error class or code name; the details go to the admin
 * panel ("Kiosk hataları") under a reference code. The calm wording itself waits for the owner.
 */

/** Error classes and codes the api and the client use (services/api kiosk_errors, lib/api.ts). */
const NAMES = [
  "rate_limited",
  "lookup_rate_limited",
  "lookup_failed",
  "lookup_no_result",
  "start_failed",
  "internal_error",
  "invalid_json",
  "invalid_response",
  "validation_error",
  "network_error",
  "server_error",
  "client_error",
  "tc_invalid",
  "http_",
];
/** A status code standing alone ("429", "HTTP 500", "(503)"), not part of a longer number. */
const STATUS = /(?<![\d.,])[45]\d\d(?![\d.,])/;

type Hit = { key: string; text: string; why: string };

/** Every string of a dictionary with its key; a function entry is called with sample values. */
function* texts(node: unknown, key: string): Generator<{ key: string; text: string }> {
  if (typeof node === "string") yield { key, text: node };
  else if (typeof node === "function") {
    // Entries take names, counts or lists: each sample that the entry accepts is rendered.
    for (const sample of ["Örnek", 3, ["Örnek"]]) {
      let out: unknown;
      try {
        out = (node as (...a: unknown[]) => unknown)(sample, sample, sample, sample);
      } catch {
        continue;
      }
      if (typeof out === "string") yield { key, text: out };
    }
  } else if (Array.isArray(node)) {
    for (const [i, v] of node.entries()) yield* texts(v, `${key}[${i}]`);
  } else if (node && typeof node === "object") {
    for (const [k, v] of Object.entries(node)) yield* texts(v, key ? `${key}.${k}` : k);
  }
}

function offending(): Hit[] {
  const hits: Hit[] = [];
  for (const lang of LANGS) {
    for (const { key, text } of texts(DICTS[lang], "")) {
      const name = NAMES.find((n) => text.toLowerCase().includes(n));
      if (name) hits.push({ key: `src/i18n/${lang}.ts:${key}`, text, why: name });
      else if (STATUS.test(text)) hits.push({ key: `src/i18n/${lang}.ts:${key}`, text, why: "status code" });
    }
  }
  return hits;
}

describe("booth error wording", () => {
  it("finds a planted status code and class name (the check works)", () => {
    expect(STATUS.test("Hata 429")).toBe(true);
    expect(STATUS.test("(500)")).toBe(true);
    expect(STATUS.test("1500 mg")).toBe(false);
    expect(STATUS.test("4.500")).toBe(false);
    expect(new Set([...texts({ a: { b: "rate_limited oldu" }, c: (n: string) => `${n} 503` }, "")].map((t) => t.key))).toEqual(new Set(["a.b", "c"]));
  });

  it("no rendered booth text carries an HTTP status code or an error class name", () => {
    expect(offending()).toEqual([]);
  });

  it("every failure the patient cannot fix is routed to the calm screen, whose lines carry no number or code (decision 168)", () => {
    // The T.C. outcomes the patient can act on keep their signed notices; every other outcome is the calm screen.
    const acts = ["short", "checksum", "notFound", "expired", "gone"];
    const all = ["short", "checksum", "notFound", "rateLimited", "network", "server", "kiosk", "expired", "gone", "department", "elsewhere", "startFailed"];
    expect(all.filter((o) => !acts.includes(o)).sort()).toEqual([...HALT].sort());
    for (const lang of LANGS) {
      const l = haltLines(DICTS[lang], lang);
      for (const text of [l.title, l.body, l.home, l.code("{kod}")]) {
        expect(text).not.toMatch(/\d/);
        expect(NAMES.some((n) => text.toLowerCase().includes(n))).toBe(false);
      }
    }
  });
});
