import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { DICTS, LANGS } from "@/i18n";
import { DEPLOYMENTS } from "@/i18n/legal";
import { consentHashes, type ProcessingScope } from "@/lib/consentText";
import { DEFAULT_TERMS_VERSION } from "@/lib/localize";

// The api accepts a consent only with the sha256 of a text the booth shows (12-24 review): its list,
// content/consent/text_sha256.json, must be this booth's own texts. Changing a consent text needs a new
// sign-off (content/packs/SIGNOFF.md) and this file made again from the booth's texts.
const ROOT = resolve(__dirname, "../../../..");
const SCOPES: ProcessingScope[] = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];

describe("the api's consent text hashes are the booth's own texts", () => {
  const doc = JSON.parse(readFileSync(resolve(ROOT, "content/consent/text_sha256.json"), "utf8")) as {
    terms_version: string;
    texts: Record<string, Record<string, Record<string, string>>>;
  };

  it("names the terms version the booth sends", () => {
    expect(doc.terms_version).toBe(DEFAULT_TERMS_VERSION);
    expect(Object.keys(doc.texts).sort()).toEqual([...DEPLOYMENTS].sort());
  });

  for (const d of DEPLOYMENTS) {
    it.each(LANGS)(`${d}: every scope's hash in %s is the text shown`, async (lang) => {
      expect(doc.texts[d]?.[lang]).toEqual(await consentHashes(SCOPES, d, DICTS[lang]));
    });
  }
});
