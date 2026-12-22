import type { Dict } from "./tr";

/**
 * Deployment profiles (services/api `ONVIZIT_DEPLOYMENT`). The booth learns its profile from the server:
 * the BFF context in the cloud product (`deployment`, from the BFF's ONVIZIT_DEPLOYMENT) and
 * `GET /booth/presentation` on the pod (the endpoint is mounted only in the on-prem profile). Never from
 * anything the patient chooses.
 */
export const DEPLOYMENTS = ["cloud", "onprem"] as const;
export type Deployment = (typeof DEPLOYMENTS)[number];

export type LegalTexts = Dict["legal"]["cloud"];

/** The legal texts the booth shows in this deployment, in the screen's language. */
export function legalFor(t: Dict, deployment: Deployment): LegalTexts {
  return t.legal[deployment];
}

/** True once the owner signed this variant (`signoff` filled in, as in the packs). */
export function legalSigned(t: Dict, deployment: Deployment): boolean {
  const s = t.legal[deployment].signoff;
  return s.by.trim() !== "" && s.role.trim() !== "" && /^\d{4}-\d{2}-\d{2}$/.test(s.at);
}

/**
 * What each profile actually does with the patient's data, as the code does it. The legal texts of a profile
 * must claim nothing this table contradicts (tests/unit/legal.test.ts reads the claims out of the texts).
 * Change a row only together with the code it names, and the texts with it.
 */
export const LEGAL_FACTS: Record<
  Deployment,
  {
    /** Answers and the summary are kept after the visit. */
    stored: boolean;
    /** Hospital staff can read them in Önvizit (cloud: `GET /sessions/{id}/staff-summary`). */
    staffSee: boolean;
    /** They reach the doctor through another system (on-prem: the pre-visit row the hospital reads with SQL). */
    toDoctor: boolean;
    /** Something of the visit is processed outside Türkiye. */
    abroad: boolean;
    /** The model and the speech services run on the hospital's own machines. */
    inHospital: boolean;
    /** Research audio is voice-converted before it is kept. */
    voiceConverted: boolean;
    /**
     * The booth's voice (TTS) and speech-to-text need the AI consent (`ai_processing_cross_border`): in the cloud
     * they run at a provider abroad; on the pod they run in the hospital and need only what the on-prem texts
     * say (speech-to-text: the voice consent). services/api applies the same rule (`speech_needs_ai`).
     */
    speechNeedsAi: boolean;
  }
> = {
  // services/api booth_service + patient_records (stored, signed, record_retention_years); the staff view
  // (routes_booth.staff_summary, role booth_staff); docs/contracts/api.md: no HIS link, no FHIR export.
  // Abroad: the language model (Lambda Cloud, ONVIZIT_GPU_REGIONS) and ElevenLabs speech and voice
  // conversion (docs/legal/compliance-review-2026-12.md, F3, F4, F6, F7).
  cloud: { stored: true, staffSee: true, toDoctor: false, abroad: true, inHospital: false, voiceConverted: true, speechNeedsAi: true },
  // docs/contracts/onprem-v1.md sections 3 and 10.6: the pre-visit row (answers, story, doctor's note, ICD
  // suggestions, red) is written on the pod and read by the hospital's service; admin roles may read it
  // (admin_previsit.VIEWERS). Model, STT and TTS endpoints must be on the hospital network
  // (inference egress.py `guard.require`, settings `stt.adapter`/`tts.adapter` fake|http). Research audio is
  // kept as recorded (research.research_voice, owner decision 96).
  onprem: { stored: true, staffSee: true, toDoctor: true, abroad: false, inHospital: true, voiceConverted: false, speechNeedsAi: false },
};

/**
 * Whether the booth may speak (play the host's lines, live speech, "Dinle"): in the cloud only with the AI
 * consent, whose texts say the voice service is abroad; on the pod always, the voice being the hospital's own.
 */
export function speechAllowed(consents: readonly string[], deployment: Deployment): boolean {
  return !LEGAL_FACTS[deployment].speechNeedsAi || consents.includes("ai_processing_cross_border");
}
