import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner, podContext } from "@/booth/BoothApp";
import { DICTS, LANGS, type Dict, type Lang } from "@/i18n";
import { DEPLOYMENTS, LEGAL_FACTS, legalFor, legalSigned, speechAllowed, type Deployment } from "@/i18n/legal";
import { tr } from "@/i18n/tr";
import { consentText, passageConsentText, researchText, sha256Hex } from "@/lib/consentText";
import { markIntroSeen } from "@/lib/intro";
import { Presentation } from "@/lib/presentation";
import { BoothContext } from "@/lib/schemas";
import ctx from "../fixtures/context_session.json";

/**
 * The booth's legal texts follow what the deployment does (issue #271 items 4 and 5): the profile comes from
 * the server, the pod never shows abroad wording, and no two shown texts contradict each other on storage or
 * sharing. The claims are read out of the texts with the table below and checked against LEGAL_FACTS.
 */

/** Abroad wording, per language (the Arabic passage's "في الخارج", "outdoors", is not a place). */
const ABROAD: Record<Lang, RegExp> = {
  tr: /yurt ?dış|türkiye dışı|başka bir ülke/i,
  en: /abroad|outside (türkiye|turkey)|another country/i,
  ar: /خارج تركيا|خارج البلاد|بلد آخر|دولة أخرى/,
  ru: /за рубеж|за границ|за пределами турции|за пределы турции|в другой стране/i,
};

type Facts = (typeof LEGAL_FACTS)[Deployment];
/** A claim a text can make, how to find it (Turkish and English drafts) and the facts it needs. */
const CLAIMS: { id: string; tr: RegExp; en: RegExp; holds: (f: Facts) => boolean }[] = [
  { id: "only_the_patient_sees", tr: /yalnızca (bu ekranda )?size gösterilir/, en: /only shown to you/, holds: (f) => !f.staffSee && !f.toDoctor },
  { id: "no_other_system", tr: /başka bir sisteme gönderilmez|hiçbir yere gönderilmez/, en: /not sent to any other system/, holds: (f) => !f.toDoctor },
  { id: "to_the_doctor", tr: /doktorunuza ilet/, en: /passed on to your doctor/, holds: (f) => f.toDoctor },
  { id: "staff_see", tr: /görevlilerine gösterilir|yetkili çalışanlar görebilir/, en: /shown to (you and to )?hospital staff|authorised staff can see/, holds: (f) => f.staffSee },
  { id: "stored", tr: /saklanır/, en: /\b(stored|kept)\b/, holds: (f) => f.stored },
  { id: "not_stored", tr: /(özet|yanıt)\S*[^.]*(saklanmaz|kaydedilmez|silinir)/, en: /(summary|answers)[^.]*not (stored|kept)/, holds: (f) => !f.stored },
  { id: "abroad", tr: ABROAD.tr, en: ABROAD.en, holds: (f) => f.abroad },
  { id: "in_the_hospital", tr: /hastanenin (kendi )?sunucu/, en: /hospital's (own )?server/, holds: (f) => f.inHospital },
  { id: "voice_converted", tr: /yapay bir sese|sesi değiştirilmiş|tanınmayan|ses\S*[^.]*kimliğiniz gizlenerek/, en: /artificial voice|changed voice|cannot be recognised|voice recording, with your identity hidden/, holds: (f) => f.voiceConverted },
  { id: "speech_needs_ai", tr: /sesli yanıt için bu onay da gerekir|akıllı asistan onayı da gerekir/i, en: /answering by voice also needs this consent|also needs the smart assistant consent/i, holds: (f) => f.speechNeedsAi },
  { id: "voice_as_recorded", tr: /değiştirilmeden|kendi sesinizle/, en: /unchanged|in your own voice/, holds: (f) => !f.voiceConverted },
];
/** Claims no two texts of one profile may make together. */
const CONTRADICTIONS: [string, string][] = [
  ["only_the_patient_sees", "staff_see"],
  ["only_the_patient_sees", "to_the_doctor"],
  ["no_other_system", "to_the_doctor"],
  ["stored", "not_stored"],
  ["abroad", "in_the_hospital"],
  ["voice_converted", "voice_as_recorded"],
];

/**
 * Every storage, sharing or consent text a patient of that profile can see: the legal variant, the consent
 * screen's labels, and the lines of the screens only one profile reaches (the chat view's intro, summary,
 * read-back and signature in the cloud; the stage view on the pod).
 */
function shown(t: Dict, d: Deployment): string[] {
  const { consent: c, research: r } = legalFor(t, d);
  const common = [
    t.consent.intro,
    ...c.short,
    ...c.text,
    t.consent.scopeHealth,
    c.scopeHealthHint,
    t.consent.scopeAi,
    c.scopeAiHint,
    t.consent.scopeVoice,
    c.scopeVoiceHint,
    t.consent.scopeResearch,
    t.consent.scopeResearchHint,
    ...Object.values(c.scopeNames),
    t.research.body,
    ...r.details,
    r.consent,
    t.research.passageConsent,
    r.passageConsentHint,
  ];
  if (d === "cloud") {
    return [...common, t.intro.s3.body, ...t.booth2.nextSummary.map((p) => p.join("")), t.readback.attestKvkk, t.readback.signedBody, t.finish.legal, t.done.body];
  }
  return [...common, t.stage.done.sent, t.stage.done.wait, t.stage.researchInvite];
}

function claims(texts: string[], lang: "tr" | "en"): Map<string, string[]> {
  const found = new Map<string, string[]>();
  for (const text of texts)
    for (const c of CLAIMS) if (c[lang].test(text)) found.set(c.id, [...(found.get(c.id) ?? []), text]);
  return found;
}

/** Every string of a dictionary, leaving out one subtree (the other profile's variant). */
function strings(v: unknown, skip: unknown): string[] {
  if (v === skip) return [];
  if (typeof v === "string") return [v];
  if (typeof v === "function") {
    // Templates take numbers or names: try both, the way the screens fill them in.
    for (const args of [[3, 7], ["Parol", "Parol"]]) {
      try {
        return strings((v as (...a: unknown[]) => unknown)(...args), skip);
      } catch {
        // the other argument kind
      }
    }
    return [];
  }
  if (v && typeof v === "object") return Object.values(v).flatMap((x) => strings(x, skip));
  return [];
}

describe("legal texts by deployment", () => {
  it.each(LANGS)("on-prem (%s): no text the pod can show speaks of processing abroad", (lang) => {
    const t = DICTS[lang];
    const hits = strings(t, t.legal.cloud).filter((s) => ABROAD[lang].test(s));
    expect(hits).toEqual([]);
  });

  it.each(LANGS)("cloud (%s): the abroad processing the cloud does is said", (lang) => {
    const c = DICTS[lang].legal.cloud.consent;
    expect(ABROAD[lang].test(c.scopeAiHint)).toBe(true);
    expect(ABROAD[lang].test(c.scopeVoiceHint)).toBe(true);
  });

  it.each(DEPLOYMENTS.flatMap((d) => (["tr", "en"] as const).map((lang) => [d, lang] as const)))(
    "%s (%s): every claim agrees with what the profile does, and no two shown texts contradict",
    (d, lang) => {
      const found = claims(shown(DICTS[lang], d), lang);
      for (const c of CLAIMS) if (found.has(c.id)) expect({ claim: c.id, holds: c.holds(LEGAL_FACTS[d]), texts: found.get(c.id) }).toMatchObject({ holds: true });
      for (const [a, b] of CONTRADICTIONS) expect({ a, b, both: found.has(a) && found.has(b) }).toMatchObject({ both: false });
      // What the profile does is said: stored, who sees it, where it runs.
      expect([...found.keys()]).toEqual(expect.arrayContaining(["stored", "staff_see", d === "cloud" ? "abroad" : "in_the_hospital"]));
      if (d === "onprem") expect(found.has("to_the_doctor")).toBe(true);
    },
  );

  it("the KVKK notice names the law, the controller and the patient's article 11 rights in every variant and language", () => {
    for (const lang of LANGS)
      for (const d of DEPLOYMENTS) {
        const text = legalFor(DICTS[lang], d).consent.text.join(" ");
        expect(text).toMatch(/6698/);
        expect(text).toMatch(/KVKK/);
        expect(text).toMatch(/11/);
      }
  });

  it("the two variants are different texts, so their consent hashes differ", async () => {
    for (const lang of LANGS) {
      const [cloud, onprem] = await Promise.all(DEPLOYMENTS.map((d) => sha256Hex(consentText("ai_processing_cross_border", d, DICTS[lang]))));
      expect(cloud).not.toBe(onprem);
      expect(researchText("onprem", DICTS[lang])).not.toBe(researchText("cloud", DICTS[lang]));
      expect(passageConsentText("onprem", DICTS[lang])).not.toBe(passageConsentText("cloud", DICTS[lang]));
    }
  });

  it("every variant shown is signed by the owner (decision 149); translations on the AI-draft basis", () => {
    for (const lang of LANGS)
      for (const d of DEPLOYMENTS) {
        expect(legalSigned(DICTS[lang], d)).toBe(true);
        const s = DICTS[lang].legal[d].signoff;
        // Decision 154 amends 149 for the on-prem AI hint (no "Sesli yanıt için bu onay da gerekir").
        expect([s.by, s.role, s.at, s.decision]).toEqual(["owner", "owner", "2026-12-22", d === "onprem" ? "149, 154" : "149"]);
        expect(s.review).toBe(lang === "tr" ? "" : "ai_draft_native_review_pending");
      }
    const unsigned = { ...tr, legal: { ...tr.legal, onprem: { ...tr.legal.onprem, signoff: { ...tr.legal.onprem.signoff, role: "" } } } } as Dict;
    expect(legalSigned(unsigned, "onprem")).toBe(false);
  });
});

describe("the profile comes from the server, never from the patient", () => {
  afterEach(() => vi.restoreAllMocks());

  it("a BFF that does not say is the cloud product; the pod's presentation is on-prem even when it does not say", () => {
    const older: Record<string, unknown> = { ...(ctx as Record<string, unknown>) };
    delete older.deployment;
    expect(BoothContext.parse(older).deployment).toBe("cloud");
    expect(BoothContext.parse({ ...older, deployment: "mars" }).deployment).toBe("cloud");
    expect(podContext(Presentation.parse({}), "s").deployment).toBe("onprem");
    expect(podContext(Presentation.parse({ deployment: "onprem" }), "s").deployment).toBe("onprem");
  });

  it("on-prem: the consent screen shows the on-prem notice and posts the hash of exactly that text", async () => {
    const booth = { ...BoothContext.parse(ctx), deployment: "onprem" as const };
    const sid = booth.session_id ?? "";
    markIntroSeen(sid);
    const consent = structuredClone((await import("../fixtures/states/consent.json")).default) as Record<string, unknown>;
    const calls: { url: string; body: unknown }[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      calls.push({ url: String(input), body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
      return new Response(JSON.stringify(consent), { status: 200, headers: { "content-type": "application/json" } });
    });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: tr.consent.title });
    for (const line of tr.legal.onprem.consent.short) expect(screen.getByText(line)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(ABROAD.tr);
    await userEvent.click(screen.getAllByRole("checkbox")[0]!);
    await userEvent.click(screen.getAllByRole("checkbox")[1]!);
    await userEvent.click(screen.getByRole("button", { name: tr.consent.accept }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/consent"))).toBe(true));
    const body = calls.find((c) => c.url.endsWith("/consent"))!.body as { text_sha256: Record<string, string> };
    expect(body.text_sha256).toEqual({
      health_data_processing: await sha256Hex(consentText("health_data_processing", "onprem")),
      ai_processing_cross_border: await sha256Hex(consentText("ai_processing_cross_border", "onprem")),
    });
  });
});

describe("what the AI consent gates follows the profile's texts", () => {
  afterEach(() => vi.restoreAllMocks());
  const STAGE = { version: 1, ui: { mode: "stage" }, host: { intro_lines: ["Merhaba, hoş geldiniz! Ben Viva."] } };

  it("speech needs the AI consent in the cloud only; the pod's voice is the hospital's own", () => {
    expect(speechAllowed(["health_data_processing"], "cloud")).toBe(false);
    expect(speechAllowed(["health_data_processing", "ai_processing_cross_border"], "cloud")).toBe(true);
    expect(speechAllowed(["health_data_processing"], "onprem")).toBe(true);
  });

  /** The stage view at the first question with only the health consent: does the booth ask for speech? */
  async function speaks(deployment: Deployment): Promise<boolean> {
    const booth = { ...BoothContext.parse(ctx), deployment };
    const sid = booth.session_id ?? "";
    window.sessionStorage.setItem(`onvizit.stage.intro.${sid}`, "1");
    const q1 = { ...(structuredClone((await import("../fixtures/states/question_1.json")).default) as Record<string, unknown>), consents: ["health_data_processing"] };
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      calls.push(url);
      const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });
      if (url.includes("/booth/presentation")) return json(STAGE);
      if (url.endsWith("/tts")) return json({ clip_url: "/api/v1/clips/x.mp3" });
      if (url.includes("/booth/phrases")) return json({ error: { code: "not_found", message_tr: "Yok", retryable: false } }, 404);
      return json(q1);
    });
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    await waitFor(() => expect(document.querySelector(".stg")).not.toBeNull(), { timeout: 9000 });
    const spoke = await waitFor(() => expect(calls.some((u) => u.endsWith("/tts"))).toBe(true), { timeout: 4000 }).then(
      () => true,
      () => false,
    );
    unmount();
    window.sessionStorage.clear();
    return spoke;
  }

  it("on-prem the booth speaks without the AI consent; the cloud stays silent without it", async () => {
    expect(await speaks("onprem")).toBe(true);
    vi.restoreAllMocks();
    expect(await speaks("cloud")).toBe(false);
  }, 30_000);
});

describe("the Arabic consent, KVKK and research screens address the patient in the formal plural (decision 146)", () => {
  it("no singular second-person form is left in them", () => {
    const ar = DICTS.ar;
    const texts = [
      ar.consent.intro,
      ar.consent.scopeResearchHint,
      ar.consent.granted,
      ar.research.title,
      ar.research.body,
      ar.research.detailsTitle,
      ar.research.withdrawalTitle,
      ar.research.withdrawalBody,
      ar.research.passage.title,
      ar.research.passage.body,
      ar.stage.researchInvite,
      ...DEPLOYMENTS.flatMap((d) => strings(ar.legal[d], undefined)),
    ];
    // Singular "you/your" endings the earlier drafts used; the plural ones end in -كم or the verb's plural.
    const singular = /(?<![\u0621-\u064A])[وفبل]?(إجاباتك|معلوماتك|هويتك|صوتك|طبيبك|موعدك|مشاركتك|موافقاتك|حقوقك|رعايتك|يمكنك|عليك|لك|وافقت|اخترت|شاركت|قرأت|توافق|تشارك|تتابع|ترغب|تقرأ)(?![\u0621-\u064A])/;
    expect(texts.filter((x) => singular.test(x))).toEqual([]);
  });
});
