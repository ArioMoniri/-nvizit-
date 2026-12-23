import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BoothContext } from "@/lib/schemas";
import { DICTS, LANGS, type Dict } from "@/i18n";
import { READING_DATA_BEFORE, READING_DATA_SIGNED } from "@/i18n/drafts163";
import { tr } from "@/i18n/tr";
import { researchApproved, researchRevision, researchTextSha256 } from "@/lib/consentText";
import ctx from "../fixtures/context_session.json";

/**
 * Owner decision 163: the on-prem research consent names the reading data ("…ve metinleri okuma süreniz gibi ekran
 * kullanım bilgileriniz"). Signed as a revision of the research text (clinician role, 2026-12-23, decision 163),
 * pinned by `approved_sha256`: the booth shows the new text and refuses the old one.
 */

const { SessionRunner } = await import("@/booth/BoothApp");
const booth = { ...BoothContext.parse({ ...(ctx as Record<string, unknown>), features: { research_enabled: true } }), deployment: "onprem" as const };
const sid = booth.session_id ?? "";

const NEW_LINE = "Görüşmenizin bir kopyası ve metinleri okuma süreniz gibi ekran kullanım bilgileriniz araştırma için hastanenin sunucusunda saklanır.";
const OLD_LINE = READING_DATA_BEFORE.tr;

async function researchState() {
  const done = (await import("../fixtures/states/done.json")).default as Record<string, unknown>;
  return { ...done, screen: "research" };
}

function mockApi(state: Record<string, unknown>) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
    const body = url.endsWith("/research") ? { withdrawal_code: "ABCD-EFGH-JKLM" } : state;
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

/** The Turkish dictionary with the research screen's first line replaced (the booth reads `tr` itself). */
function withFirstLine(line: string): () => void {
  const details = tr.legal.onprem.research.details as unknown as string[];
  const kept = details[0]!;
  details[0] = line;
  return () => {
    details[0] = kept;
  };
}

describe("research consent revision 163 (reading data named)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("the Turkish on-prem text carries the signed fragment, signed by role under decision 163", async () => {
    expect(tr.legal.onprem.research.details[0]).toBe(NEW_LINE);
    expect(tr.legal.onprem.research.details[0]).toContain("ve metinleri okuma süreniz gibi ekran kullanım bilgileriniz");
    const rev = researchRevision("onprem", tr)!;
    expect(rev.signoff).toEqual({ role: "clinician", at: "2026-12-23", decision: "163", review: "" });
    expect(rev.approved_sha256).toBe(await researchTextSha256("onprem", tr));
    expect(await researchApproved("onprem", tr)).toBe(true);
  });

  it("every language's on-prem research text hashes to its signed revision", async () => {
    for (const lang of LANGS) expect(await researchApproved("onprem", DICTS[lang]), lang).toBe(true);
  });

  it("the old Turkish text, or any unsigned edit, is refused", async () => {
    const r = tr.legal.onprem.research;
    const dict = (research: Partial<Dict["legal"]["onprem"]["research"]>): Dict =>
      ({ ...tr, legal: { ...tr.legal, onprem: { ...tr.legal.onprem, research: { ...r, ...research } } } }) as Dict;
    expect(await researchApproved("onprem", dict({ details: [OLD_LINE, ...r.details.slice(1)] }))).toBe(false);
    expect(await researchApproved("onprem", dict({ details: [`${NEW_LINE} `, ...r.details.slice(1)] }))).toBe(false);
    expect(await researchApproved("onprem", dict({ revision: { ...r.revision, signoff: { ...r.revision.signoff, role: "" } } }))).toBe(false);
    expect(await researchApproved("onprem", dict({}))).toBe(true);
  });

  it("the booth shows the new line and posts the hash of exactly the signed text", async () => {
    const calls = mockApi(await researchState());
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: tr.research.title });
    expect(screen.getByText(NEW_LINE)).toBeInTheDocument();
    expect(screen.queryByText(OLD_LINE)).toBeNull();
    await userEvent.click(screen.getByRole("checkbox", { name: tr.legal.onprem.research.consent }));
    const join = screen.getByRole("button", { name: tr.research.join });
    await waitFor(() => expect(join).toBeEnabled());
    await userEvent.click(join);
    expect(await screen.findByText("ABCD-EFGH-JKLM")).toBeInTheDocument();
    const body = calls.find((c) => c.url.endsWith("/research"))?.body as Record<string, string>;
    expect(body.text_sha256).toBe(tr.legal.onprem.research.revision.approved_sha256);
  });

  it("a booth still holding the old line does not offer joining; declining still works", async () => {
    const restore = withFirstLine(OLD_LINE);
    try {
      const calls = mockApi(await researchState());
      render(<SessionRunner booth={booth} sessionId={sid} />);
      await screen.findByRole("heading", { level: 1, name: tr.research.title });
      expect(screen.getByText(OLD_LINE)).toBeInTheDocument();
      await userEvent.click(screen.getByRole("checkbox", { name: tr.legal.onprem.research.consent }));
      // Give the hash check time to answer: joining stays off.
      await new Promise((r) => setTimeout(r, 50));
      expect(screen.getByRole("button", { name: tr.research.join })).toBeDisabled();
      expect(calls.some((c) => c.url.endsWith("/research"))).toBe(false);
      await userEvent.click(screen.getByRole("button", { name: tr.research.decline }));
      await waitFor(() => expect(calls.some((c) => c.url.endsWith("/research") && (c.body as { consent: boolean }).consent === false)).toBe(true));
    } finally {
      restore();
    }
  });

  it("each language shows its signed line (decision 163 in Turkish, decision 170 in en/ar/ru)", async () => {
    const SIGNED: Record<"en" | "ar" | "ru", string> = {
      en: "A copy of your talk and information on how you use the screen, such as how long you take to read the texts, are kept for research on the hospital's server.",
      ar: "تُحفظ نسخة من مقابلتكم، ومعلومات عن استخدامكم للشاشة مثل المدة التي تستغرقونها في قراءة النصوص، لأغراض البحث على خادم المستشفى.",
      ru: "Для исследования на сервере больницы сохраняются копия Вашей беседы и сведения о том, как Вы пользуетесь экраном, например сколько времени Вы читаете тексты.",
    };
    for (const lang of LANGS) expect(READING_DATA_SIGNED[lang], lang).toBe(true);
    for (const lang of ["en", "ar", "ru"] as const) {
      const t = DICTS[lang];
      const r = t.legal.onprem.research;
      expect(r.details[0], lang).toBe(SIGNED[lang]);
      expect(r.revision.signoff, lang).toEqual({ role: "clinician", at: "2026-12-23", decision: "170", review: "ai_draft_native_review_pending" });
      expect(r.revision.approved_sha256, lang).toBe(await researchTextSha256("onprem", t));
      expect(JSON.stringify(t)).not.toContain("okuma süreniz"); // never the Turkish
      // The decision-149 line it showed before is refused now.
      const old = { ...t, legal: { ...t.legal, onprem: { ...t.legal.onprem, research: { ...r, details: [READING_DATA_BEFORE[lang], ...r.details.slice(1)] } } } } as Dict;
      expect(await researchApproved("onprem", old), lang).toBe(false);
    }
    expect(tr.legal.onprem.research.details[0]).not.toBe(READING_DATA_BEFORE.tr);
  });
});
