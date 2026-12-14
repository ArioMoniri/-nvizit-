import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { DICTS, LANGS } from "@/i18n";
import { tr } from "@/i18n/tr";

/**
 * The catalogue strings signed with their translations in content/packs/SIGNOFF.md, section
 * "Lexicons, decision tables and UI phrases — revision 7" (#59 collected panel, #61 medicine confirm,
 * staff.handoffLists).
 */

const SECTION = "## Lexicons, decision tables and UI phrases — revision 7";
const signoff = readFileSync(resolve(process.cwd(), "../../content/packs/SIGNOFF.md"), "utf8");

function section(): string {
  const start = signoff.indexOf(SECTION);
  expect(start).toBeGreaterThanOrEqual(0);
  const rest = signoff.slice(start + SECTION.length);
  const next = rest.search(/^## /m);
  return next < 0 ? rest : rest.slice(0, next);
}

function signedKeys(): string[] {
  return [...new Set([...section().matchAll(/`((?:collected|meds|staff)\.[A-Za-z_.]+)`/g)].map((m) => m[1] ?? ""))];
}

function at(dict: unknown, key: string): unknown {
  return key.split(".").reduce<unknown>((node, part) => (node as Record<string, unknown> | undefined)?.[part], dict);
}

function leaves(node: unknown, prefix: string): string[] {
  if (typeof node !== "object" || node === null) return [prefix];
  return Object.entries(node).flatMap(([k, v]) => leaves(v, `${prefix}.${k}`));
}

/** Revision 14 ("full lists + codes"): the vague-condition follow-up, signed by the clinician. */
const SECTION_R14 = "## Lexicons, staff codes and UI strings — revision 14";
const LATER_MEDS = ["meds.whichCondition"];

describe("UI strings signed in revision 14", () => {
  it("records meds.whichCondition in four languages, by role only", () => {
    const start = signoff.indexOf(SECTION_R14);
    expect(start).toBeGreaterThanOrEqual(0);
    const rest = signoff.slice(start + SECTION_R14.length);
    const text = rest.slice(0, rest.search(/^## /m));
    expect(text).toContain("`meds.whichCondition`");
    const owner = /Revisions 1–2: `([^`]+)`/.exec(signoff)?.[1]; // the only person named in the record
    expect(owner).toBeTruthy();
    expect(text).not.toContain(owner!);
    for (const lang of LANGS) expect(text).toContain(DICTS[lang].meds.whichCondition);
  });
});

describe("UI strings signed in revision 7", () => {
  it("records the sign-off: revision 7, Vivax Teknoloji on the clinical owner's instruction, 2026-12-11", () => {
    const text = section();
    expect(text).toContain("`Vivax Teknoloji`");
    expect(text).toContain("2026-12-11");
    expect(text).toContain("clinical owner");
    expect(text).toContain("needs a new sign-off recorded here.");
  });

  it("lists every string of the collected and meds groups, and staff.handoffLists", () => {
    const keys = signedKeys();
    // Strings signed in a later revision are listed in that revision's section (revision 14: meds.whichCondition).
    const later = new Set(LATER_MEDS);
    const expected = [...leaves(tr.collected, "collected"), ...leaves(tr.meds, "meds").filter((k) => !later.has(k)), "staff.handoffLists"];
    expect([...keys].sort()).toEqual([...expected].sort());
  });

  it("every signed patient string exists in tr, en, ar and ru; the staff label in Turkish", () => {
    for (const key of signedKeys()) {
      if (key.startsWith("staff.")) {
        expect(typeof at(tr, key), key).toBe("string");
        continue;
      }
      for (const lang of LANGS) {
        const value = at(DICTS[lang], key);
        expect(["string", "function"], `${lang} ${key}`).toContain(typeof value);
        if (typeof value === "string") expect(value.trim(), `${lang} ${key}`).not.toBe("");
      }
    }
  });
});

/**
 * Revision 8 (round-4 sign-off, docs/review/clinical-signoff-r4-2026-12-11.md): one new staff string, the
 * A14 (a) handoff prompt, which the api sends (`staff_view.HAEMODYNAMIC_PROMPT_TR`) and the RED screen shows
 * verbatim. No patient-web catalogue string was added or changed.
 */
const SECTION_R8 = "## Staff text and UI strings — revision 8";
const PROMPT_R8 = "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun";

function sectionR8(): string {
  const start = signoff.indexOf(SECTION_R8);
  expect(start).toBeGreaterThanOrEqual(0);
  const rest = signoff.slice(start + SECTION_R8.length);
  const next = rest.search(/^## /m);
  return next < 0 ? rest : rest.slice(0, next);
}

describe("staff text signed in revision 8", () => {
  it("records the sign-off: revision 8, Vivax Teknoloji on the clinical owner's instruction, 2026-12-11", () => {
    const text = sectionR8();
    expect(text).toContain("`Vivax Teknoloji`");
    expect(text).toContain("2026-12-11");
    expect(text).toContain("clinical owner");
    expect(text).toContain("needs a new sign-off recorded here.");
  });

  it("lists the A14 staff prompt with its exact Turkish wording", () => {
    expect(sectionR8()).toContain(`\`HAEMODYNAMIC_PROMPT_TR\` "${PROMPT_R8}"`);
  });

  it("adds no patient-web catalogue key (revision 7's list is still the whole signed set)", () => {
    const keys = [...sectionR8().matchAll(/`((?:collected|meds|staff|chat|booth2)\.[A-Za-z_.]+)`/g)].map((m) => m[1]);
    expect(keys).toEqual([]);
    expect(JSON.stringify(tr)).not.toContain(PROMPT_R8);
  });
});
