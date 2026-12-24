import { createHash } from "node:crypto";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sha256Hex } from "@/lib/sha256";
import { reportLipFallback, resetLipReportsForTests } from "@/lib/lipReport";
import { api } from "@/lib/api";
import { loadLineIndex, textKey } from "@/stage/lineVideos";

const node = (t: string) => createHash("sha256").update(t, "utf8").digest("hex");

describe("line video keys without Web Crypto (a booth over plain http)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    resetLipReportsForTests();
  });

  it("the plain SHA-256 gives the clip store's keys, Turkish letters and long lines included", () => {
    for (const t of ["", "a", "Merhaba, hoş geldiniz! Ben Viva.", "Ağrınız şu an 0'dan 10'a kadar kaç? İğne, ölçüm, çğışöü ÇĞİŞÖÜ", "x".repeat(55), "y".repeat(56), "z".repeat(64), "ş".repeat(300)]) {
      expect(sha256Hex(t)).toBe(node(t));
    }
  });

  it("textKey works out the key where crypto.subtle is missing", async () => {
    vi.stubGlobal("crypto", {});
    expect(await textKey("Merhaba, hoş geldiniz! Ben Viva.")).toBe(node("Merhaba, hoş geldiniz! Ben Viva."));
  });

  it("keys the text in the clip store's form: NFC, whitespace collapsed, trimmed", async () => {
    const nfd = "Merhaba, hos\u0327 geldiniz!  Ben Viva.\n";
    expect(await textKey(nfd)).toBe(node("Merhaba, hoş geldiniz! Ben Viva."));
  });

  it("an index that cannot be read is marked missing; an empty one is not", async () => {
    const gone = (async () => new Response("", { status: 404 })) as typeof fetch;
    expect((await loadLineIndex(gone)).missing).toBe(true);
    const empty = (async () => new Response(JSON.stringify({ schema: 1, lines: {} }))) as typeof fetch;
    expect((await loadLineIndex(empty)).missing).toBeUndefined();
  });

  it("pod faults go to the admin's kiosk errors (codes only), expected ones to the console only", async () => {
    const sent = vi.spyOn(api, "reportError").mockResolvedValue("ref");
    const info = vi.spyOn(console, "info").mockImplementation(() => undefined);
    reportLipFallback("not_in_index", "a".repeat(64));
    reportLipFallback("stale", "b".repeat(64));
    expect(sent).not.toHaveBeenCalled();
    reportLipFallback("late", "c".repeat(64));
    reportLipFallback("late", "c".repeat(64)); // once every half minute
    reportLipFallback("key_mismatch");
    await Promise.resolve();
    await Promise.resolve();
    expect(sent.mock.calls.map(([b]) => b.code)).toEqual(["lip_late", "lip_key_mismatch"]);
    expect(sent.mock.calls[0]![0]).toMatchObject({ error_class: "client", endpoint: "/media/mascot/lines", method: "GET", status: 0 });
    expect(info.mock.calls.map(([m]) => String(m))).toContain("[viva-lips] line video not played: not_in_index aaaaaaaaaaaa");
    expect(info.mock.calls.every(([m]) => !/[g-z]{3}/.test(String(m).replace(/\[viva-lips\] line video not played: [a-z_]+/, "")))).toBe(true);
  });

  it("no index is said once a page, not every line (the cloud product has none by design)", async () => {
    const sent = vi.spyOn(api, "reportError").mockResolvedValue("ref");
    vi.spyOn(console, "info").mockImplementation(() => undefined);
    const now = vi.spyOn(Date, "now");
    now.mockReturnValue(1_000);
    reportLipFallback("no_index");
    now.mockReturnValue(1_000 + 3_600_000);
    reportLipFallback("no_index");
    await Promise.resolve();
    await Promise.resolve();
    expect(sent).toHaveBeenCalledTimes(1);
  });
});
