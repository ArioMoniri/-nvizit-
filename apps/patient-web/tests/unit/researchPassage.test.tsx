import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BoothContext } from "@/lib/schemas";
import { DICTS, LANGS } from "@/i18n";
import { tr } from "@/i18n/tr";
import { passageConsentText, researchText, sha256Hex } from "@/lib/consentText";
import { PASSAGE_ID, PASSAGE_SECONDS, PASSAGE_VERSION, passageLineAt, passageLines } from "@/lib/researchPassage";
import { splitSentences } from "@/lib/readAlong";
import ctx from "../fixtures/context_session.json";

const { SessionRunner } = await import("@/booth/BoothApp");
const booth = { ...(ctx as BoothContext), features: { research_enabled: true } };
const sid = booth.session_id ?? "";

async function researchState() {
  const done = (await import("../fixtures/states/done.json")).default as Record<string, unknown>;
  return { ...done, screen: "research" };
}

function mockApi(state: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const raw = init?.body;
    calls.push({ url, body: typeof raw === "string" ? JSON.parse(raw) : (raw ?? null) });
    const key = Object.keys(extra).find((k) => url.endsWith(k));
    return new Response(JSON.stringify(key ? extra[key] : state), { status: 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

/** The passage line's name is its label followed by its hint. */
const passageBox = () => screen.getByRole("checkbox", { name: (n: string) => n.startsWith(tr.research.passageConsent) });
const words = (s: string) => s.split(/\s+/u).filter(Boolean).length;

describe("research passage: the fixed text in every language", () => {
  it("has a stable id and the signed version (revision 15)", () => {
    expect(PASSAGE_ID).toMatch(/^[a-z0-9][a-z0-9-]{0,39}$/);
    expect(PASSAGE_VERSION).toBe("1");
  });

  it.each(LANGS)("%s: one sentence per line, about 30 seconds of reading", (lang) => {
    const lines = passageLines(DICTS[lang]);
    expect(lines.length).toBeGreaterThanOrEqual(6);
    for (const line of lines) expect(splitSentences(line), line).toHaveLength(1);
    const total = words(lines.join(" "));
    expect(total).toBeGreaterThanOrEqual(lang === "tr" ? 50 : 55);
    expect(total).toBeLessThanOrEqual(95);
  });

  it("Turkish covers every vowel and consonant of the alphabet", () => {
    const text = passageLines(tr).join(" ").toLocaleLowerCase("tr");
    for (const ch of "aeıioöuü") expect(text, ch).toContain(ch);
    for (const ch of "bcçdfgğhjklmnprsştvyz") expect(text, ch).toContain(ch);
  });

  it("no digits, no proper names (no capital letter inside a sentence)", () => {
    for (const lang of LANGS) {
      for (const line of passageLines(DICTS[lang])) {
        expect(line, `${lang}: ${line}`).not.toMatch(/\d/u);
        // English "I" is the only capital allowed inside a sentence
        expect(line.slice(1).replace(/\bI\b/gu, ""), `${lang}: ${line}`).not.toMatch(/\p{Lu}/u);
      }
    }
  });

  it("the read-along guide walks the lines over about 30 s and stays on the last", () => {
    const lines = passageLines(tr);
    expect(passageLineAt(0, lines)).toBe(0);
    const seen = new Set<number>();
    for (let ms = 0; ms <= PASSAGE_SECONDS * 1000; ms += 250) seen.add(passageLineAt(ms, lines));
    expect([...seen]).toEqual(lines.map((_, i) => i));
    expect(passageLineAt(PASSAGE_SECONDS * 5000, lines)).toBe(lines.length - 1);
  });

  it("the passage consent line has its own text, separate from the research text", async () => {
    for (const lang of LANGS) {
      const t = DICTS[lang];
      expect(passageConsentText("cloud", t)).toContain(t.research.passageConsent);
      expect(passageConsentText("cloud", t)).toContain(t.legal.cloud.research.passageConsentHint);
      expect(researchText("cloud", t)).not.toContain(t.research.passageConsent);
    }
    expect(await sha256Hex(passageConsentText("cloud", tr))).not.toBe(await sha256Hex(researchText("cloud", tr)));
    expect(passageConsentText("cloud", tr)).toMatch(/yapay bir sese/);
    expect(passageConsentText("cloud", tr)).toMatch(/aynı kod/);
    expect(passageConsentText("cloud", tr)).toMatch(/bakımınızı etkilemez/);
  });
});

describe("research screen: the read-aloud passage step", () => {
  it("its consent line is unticked and needs the research consent first", async () => {
    mockApi(await researchState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: tr.research.title });
    const line = passageBox();
    expect(line).not.toBeChecked();
    expect(line).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: tr.legal.cloud.research.consent }));
    expect(line).toBeEnabled();
    expect(line).not.toBeChecked();
    await userEvent.click(line);
    expect(line).toBeChecked();
    // unticking research clears the passage line too
    await userEvent.click(screen.getByRole("checkbox", { name: tr.legal.cloud.research.consent }));
    expect(line).not.toBeChecked();
    expect(line).toBeDisabled();
  });

  it("joining without the passage line sends what it always did and shows the code", async () => {
    const calls = mockApi(await researchState(), { "/research": { withdrawal_code: "ABCD-EFGH-JKLM" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("checkbox", { name: tr.legal.cloud.research.consent }));
    await userEvent.click(screen.getByRole("button", { name: tr.research.join }));
    expect(await screen.findByText("ABCD-EFGH-JKLM")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: tr.research.passage.title })).toBeNull();
    expect(calls.find((c) => c.url.endsWith("/research"))?.body).toEqual({
      consent: true,
      terms_version: "kvkk-aydinlatma-v2",
      text_sha256: expect.stringMatching(/^[0-9a-f]{64}$/),
    });
  });

  it("with the passage line: its own hash, then the passage in large type; Skip goes on to the code", async () => {
    const calls = mockApi(await researchState(), { "/research": { withdrawal_code: "ABCD-EFGH-JKLM" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("checkbox", { name: tr.legal.cloud.research.consent }));
    await userEvent.click(passageBox());
    await userEvent.click(screen.getByRole("button", { name: tr.research.join }));

    expect(await screen.findByRole("heading", { level: 1, name: tr.research.passage.title })).toBeInTheDocument();
    const body = calls.find((c) => c.url.endsWith("/research"))?.body as Record<string, string>;
    expect(body).toEqual({
      consent: true,
      terms_version: "kvkk-aydinlatma-v2",
      text_sha256: await sha256Hex(researchText("cloud", tr)),
      passage_consent: true,
      passage_text_sha256: await sha256Hex(passageConsentText("cloud", tr)),
    });
    const text = screen.getByRole("region", { name: tr.research.passage.textLabel });
    expect(text.querySelector(".pw-passage")).not.toBeNull();
    for (const line of passageLines(tr)) expect(within(text).getByText(line.trim())).toBeInTheDocument();
    expect(screen.getByRole("button", { name: tr.research.passage.start })).toBeEnabled();
    expect(screen.queryByText("ABCD-EFGH-JKLM")).toBeNull(); // the code comes after the step

    await userEvent.click(screen.getByRole("button", { name: tr.research.passage.skip }));
    expect(await screen.findByText("ABCD-EFGH-JKLM")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/research/passage"))).toBe(false);
  });

  it("no microphone: says so, and Skip still goes on", async () => {
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: () => Promise.reject(new Error("denied")) },
    });
    mockApi(await researchState(), { "/research": { withdrawal_code: "ABCD-EFGH-JKLM" } });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await userEvent.click(await screen.findByRole("checkbox", { name: tr.legal.cloud.research.consent }));
    await userEvent.click(passageBox());
    await userEvent.click(screen.getByRole("button", { name: tr.research.join }));
    await userEvent.click(await screen.findByRole("button", { name: tr.research.passage.start }));
    expect(await screen.findByText(tr.research.passage.micDenied)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.research.passage.skip }));
    expect(await screen.findByText("ABCD-EFGH-JKLM")).toBeInTheDocument();
  });
});
