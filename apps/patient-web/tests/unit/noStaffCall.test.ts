import { describe, expect, it } from "vitest";
import { DICTS } from "@/i18n";

/**
 * Owner decision 173: no "Görevli çağır" anywhere in the booth. Where the patient needs staff, a banner asks them to
 * go and talk to one (the signed line of decision 168); the booth never pages staff. No text of any language may
 * offer to call staff.
 */
const CALL_STAFF: Record<string, RegExp> = {
  tr: /görevli\s*çağır|görevliyi\s*çağır|görevli\s*çağrıl/iu,
  en: /call\s+(a\s+)?(member\s+of\s+)?staff|call\s+an?\s+(attendant|staff)/iu,
  ar: /استدعاء\s*موظف|استدعِ\s*موظف/u,
  ru: /вызвать\s+сотрудника|позвать\s+сотрудника|вызов\s+сотрудника/iu,
};

function strings(value: unknown, path: string, out: [string, string][]): void {
  if (typeof value === "string") out.push([path, value]);
  else if (typeof value === "function") {
    // A template: its text with a placeholder argument.
    try {
      const said = (value as (...a: unknown[]) => unknown)("x", "x", "x");
      if (typeof said === "string") out.push([path, said]);
    } catch {
      // not a text template
    }
  } else if (value && typeof value === "object") {
    for (const [k, v] of Object.entries(value)) strings(v, `${path}.${k}`, out);
  }
}

describe("no staff call (owner decision 173)", () => {
  for (const [lang, dict] of Object.entries(DICTS)) {
    it(`${lang}: no text offers to call staff, in any language`, () => {
      const all: [string, string][] = [];
      strings(dict, lang, all);
      expect(all.length).toBeGreaterThan(100);
      const offending = all.filter(([, text]) => Object.values(CALL_STAFF).some((re) => re.test(text)));
      expect(offending).toEqual([]);
    });
  }

  it("has no callStaff key left in any dictionary", () => {
    const keys = (v: unknown, out: string[] = []): string[] => {
      if (v && typeof v === "object") for (const [k, x] of Object.entries(v)) {
          out.push(k);
          keys(x, out);
        }
      return out;
    };
    for (const dict of Object.values(DICTS)) expect(keys(dict).filter((k) => /callstaff|staffcall/i.test(k))).toEqual([]);
  });
});
