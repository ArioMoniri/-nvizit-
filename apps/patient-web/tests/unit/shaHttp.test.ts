import { createHash } from "node:crypto";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sha256Hex } from "@/lib/sha256";
import { sha256Hex as consentSha } from "@/lib/consentText";
import { wordingId } from "@/lib/lineTiming";
import { textKey } from "@/stage/lineVideos";
import { phraseClipKey } from "@/stage/tcLines";

const node = (t: string) => createHash("sha256").update(t, "utf8").digest("hex");

describe("text keys without Web Crypto (a booth opened over plain http)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("the plain SHA-256 matches, Turkish letters, block edges and long lines included", () => {
    for (const t of ["", "a", "Merhaba, hoş geldiniz! Ben Viva.", "İğne, ölçüm, çğışöü ÇĞİŞÖÜ", "x".repeat(55), "y".repeat(56), "z".repeat(64), "ş".repeat(300)]) {
      expect(sha256Hex(t)).toBe(node(t));
    }
  });

  it("line video, T.C. line, wording and consent keys are worked out where crypto.subtle is missing", async () => {
    vi.stubGlobal("crypto", {});
    const line = "Merhaba, hoş geldiniz! Ben Viva.";
    expect(await textKey(line)).toBe(node(line));
    expect(await phraseClipKey(line, "tr")).toBe(node(line));
    expect(await phraseClipKey(line, "en")).toBe(node(`en:${line}`));
    expect(await wordingId(line)).toBe(node(line).slice(0, 16));
    expect(await consentSha(line)).toBe(node(line));
  });
});
