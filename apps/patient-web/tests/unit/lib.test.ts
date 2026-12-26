import { describe, expect, it } from "vitest";
import { shortHash } from "@/lib/hash";
import { matchSpoken, metaIntent, spokenNumber, parseDecimal, toggleMulti } from "@/lib/voiceMatch";
import { fmtNumber } from "@/i18n/format";
import { Interpretation, PatientSummary, RedScript, SessionState, type Question } from "@/lib/schemas";
import { answerText } from "@/components/AnswerChecklist";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";

const q = (over: Partial<Question>): Question => ({
  item_id: "x",
  kind: "yes_no",
  text_tr: "Soru",
  help_tr: null,
  options: [],
  unit: null,
  allow_skip: false,
  allow_unknown: true,
  tier: "T1",
  clip_url: null,
  group_id: null,
  min: null,
  max: null,
  ...over,
});

describe("shortHash", () => {
  it("groups the first 8 hex chars", () => {
    expect(shortHash("9f2c4a7be1d0")).toBe("9F2C-4A7B");
    expect(shortHash("sha256:abcd1234ff")).toBe("ABCD-1234");
  });
});

describe("matchSpoken", () => {
  it("matches Turkish yes/no words with Turkish letters at word ends", () => {
    expect(matchSpoken(q({}), "Hayır, yok")).toBe("no");
    expect(matchSpoken(q({}), "evet var")).toBe("yes");
    expect(matchSpoken(q({}), "anlamadım")).toBe("not_understood");
    expect(matchSpoken(q({}), "bilmiyorum")).toBe("unknown");
  });
  it("refuses ambiguous answers", () => {
    expect(matchSpoken(q({}), "evet hayır")).toBeNull();
    expect(matchSpoken(q({}), "kahvaltı")).toBeNull();
  });
  it("does not offer unknown when the item does not allow it", () => {
    expect(matchSpoken(q({ allow_unknown: false }), "bilmiyorum")).toBeNull();
  });
  it("matches a single option", () => {
    const sc = q({ kind: "single_choice", options: [{ code: "a", text_tr: "Sabah" }, { code: "b", text_tr: "Akşam" }] });
    expect(matchSpoken(sc, "genelde AKŞAM oluyor")).toBe("b");
  });
  const onset = q({
    kind: "single_choice",
    options: [
      { code: "today", text_tr: "Bugün" },
      { code: "few_days", text_tr: "Birkaç gün önce" },
      { code: "weeks", text_tr: "Birkaç hafta önce" },
      { code: "months", text_tr: "Birkaç ay önce ya da daha da önce" },
    ],
  });
  it.each([
    ["birkac gun once", "few_days"],
    ["BIRKAÇ GÜN ÖNCE", "few_days"],
    ["birkac hafta once basladi", "weeks"],
    ["bugun", "today"],
    ["BUGÜN", "today"],
  ])("matches options typed without Turkish letters: %s", (said, code) => {
    expect(matchSpoken(onset, said)).toBe(code);
  });
  it.each([
    ["hayir", "no"],
    ["HAYIR", "no"],
    ["degil", "no"],
    ["olmadi", "no"],
    ["emin degilim", "unknown"],
    ["anlamadim", "not_understood"],
  ])("matches yes/no typed without Turkish letters: %s", (said, value) => {
    expect(matchSpoken(q({}), said)).toBe(value);
  });
});

describe("metaIntent", () => {
  it.each([
    ["ne alakası var", "why_asked"],
    ["ne alakasi var", "why_asked"],
    ["neden soruyorsunuz", "why_asked"],
    ["why are you asking", "why_asked"],
    ["ne demek", "not_understood"],
    ["ne demek bu", "not_understood"],
    ["hangisi ne", "not_understood"],
    ["nasıl yani", "not_understood"],
    ["?", "not_understood"],
    // Owner test 3f.2e: «ne soruyorsun?» asks what the question is (re-asked plainly, never the doctor).
    ["ne soruyorsun", "not_understood"],
    ["ne soruyorsunuz", "not_understood"],
    // C-MED gate: a symptom beside the clarify phrase goes to the server's reader, never a local re-ask.
    ["anlamadım ama göğsüm ağrıyor", null],
    ["ne demek, nefesim daralıyor", null],
    ["tekrar eder misiniz", "repeat"],
    // No staff-call feature (owner decision): asking for staff is not a meta intent.
    ["görevli", null],
    ["yoruldum", "stop"],
    // Pack revision 15 (sign-off item 18): answered with "Yaklaşık {n} soru kaldı."
    ["kaç soru kaldı", "remaining"],
    ["kac soru kaldi", "remaining"],
    ["daha kaç soru var", "remaining"],
    ["how many questions are left", "remaining"],
  ])("%s → %s", (said, intent) => {
    expect(metaIntent(said)).toBe(intent);
  });
  it("is never a yes to a read-back (live failure: \"ne alakası var\" after \"Yani hayır, doğru mu?\")", () => {
    expect(matchSpoken(q({}), "ne alakası var")).toBe("not_understood");
    expect(matchSpoken(q({}), "alakası yok")).toBe("not_understood");
    expect(matchSpoken(q({ kind: "single_choice", options: [{ code: "a", text_tr: "Var" }] }), "ne alakası var")).toBeNull();
  });
  it("says about how many questions are left in every language (revision 15, item 18)", () => {
    expect(tr.chat.remaining(4)).toBe("Yaklaşık 4 soru kaldı.");
    expect(en.chat.remaining(4)).toBe("About 4 questions are left.");
    expect(ar.chat.remaining(4)).toContain("4");
    expect(ru.chat.remaining(4)).toBe("Осталось вопросов: примерно 4.");
  });
  it("leaves answers alone", () => {
    for (const said of ["evet", "yok", "3 gündür", "biraz"]) expect(metaIntent(said)).toBeNull();
  });
});

describe("Interpretation", () => {
  it("keeps confidence, related values and the intent, and tolerates unknown ones", () => {
    const r = Interpretation.parse({
      candidates: [
        { code: "few_days", label: "Birkaç gün önce", confidence: "confident", related: [{ item_id: "onset_amount", value: 6 }] },
        { code: "weeks", label: "Birkaç hafta önce", confidence: "sure" },
      ],
      intent: null,
    });
    expect(r.candidates.map((c) => c.confidence)).toEqual(["confident", "needs_check"]);
    expect(r.candidates[0]?.related).toEqual([{ item_id: "onset_amount", value: 6 }]);
    expect(Interpretation.parse({ candidates: [], intent: "why_asked" }).intent).toBe("why_asked");
    expect(Interpretation.parse({ candidates: [], intent: "chat" }).intent).toBeNull();
    expect(Interpretation.parse({ candidates: [] }).intent).toBeUndefined();
  });

  it("keeps the reader's typed abstention (sim-review r2, R2-C1) and tolerates unknown or missing ones", () => {
    expect(Interpretation.parse({ candidates: [], abstain: "episodic" }).abstain).toBe("episodic");
    expect(Interpretation.parse({ candidates: [], abstain: "past_event" }).abstain).toBe("past_event");
    // sim-review r4, R4-C1: a relative's history, a negated or untold option
    expect(Interpretation.parse({ candidates: [], abstain: "other_person" }).abstain).toBe("other_person");
    expect(Interpretation.parse({ candidates: [], abstain: "negated_option" }).abstain).toBe("negated_option");
    expect(Interpretation.parse({ candidates: [], abstain: "whatever" }).abstain).toBeNull();
    expect(Interpretation.parse({ candidates: [] }).abstain).toBeUndefined();
  });

  it("parses a surfaced correction of an earlier answer (sim-review r3) and tolerates bad or missing ones", () => {
    const correction = { item_id: "fever_present", value: "no" };
    expect(Interpretation.parse({ candidates: [], correction }).correction).toEqual(correction);
    expect(Interpretation.parse({ candidates: [], correction: { item_id: "x", value: "maybe" } }).correction).toBeNull();
    expect(Interpretation.parse({ candidates: [], correction: null }).correction).toBeNull();
    expect(Interpretation.parse({ candidates: [] }).correction).toBeUndefined();
  });
});

describe("numbers", () => {
  it("parses spoken and typed decimals without grouping", () => {
    expect(spokenNumber("iki buçuk yani 2,5 tane")).toBe("2,5");
    expect(parseDecimal("2,5")).toBe(2.5);
    expect(parseDecimal("")).toBeNull();
    expect(fmtNumber(12500)).toBe("12500");
    expect(fmtNumber(2.5)).toBe("2,5");
  });
  it("reads tr-TR thousands: 1.000 is one thousand, never one", () => {
    expect(spokenNumber("günde 1.000 miligram")).toBe("1.000");
    expect(parseDecimal("1.000")).toBe(1000);
    expect(spokenNumber("1.200,5 ml")).toBe("1.200,5");
    expect(parseDecimal("1.200,5")).toBe(1200.5);
    // A dot that cannot group thousands is ambiguous: no value is guessed.
    expect(parseDecimal("2.5")).toBeNull();
  });
});

describe("multi-choice 'Hiçbiri'", () => {
  it("is exclusive both ways", () => {
    expect(toggleMulti(["sweat", "nausea"], "none")).toEqual(["none"]);
    expect(toggleMulti(["none"], "sweat")).toEqual(["sweat"]);
    expect(toggleMulti(["sweat"], "nausea")).toEqual(["sweat", "nausea"]);
    expect(toggleMulti(["sweat", "nausea"], "sweat")).toEqual(["nausea"]);
    expect(toggleMulti(["none"], "none")).toEqual([]);
  });
});

describe("schemas parse the api's real shapes (services/api schemas.py)", () => {
  it("state: red with staff_text_tr, question with clip_sha256 and language, department names with nulls", () => {
    const st = SessionState.parse({
      session_id: "s",
      language: "en",
      screen: "question",
      department: { code: "kardiyoloji", name_tr: "Kardiyoloji", names: { en: "Cardiology", ar: null, ru: null } },
      booked_department: null,
      progress: { answered: 3, estimated_total: 10, fraction: 0.3 },
      time_left_s: null,
      mode: "typed",
      question: {
        item_id: "q", language: "en", kind: "yes_no", text_tr: "Any chest pain?", help_tr: null, options: [], unit: null,
        allow_skip: false, allow_unknown: true, tier: "T0", clip_url: null, clip_sha256: null, group_id: null, min: null, max: null,
      },
      red: { script_id: "r", language: "en", text: "Please stay seated.", text_tr: "Please stay seated.", staff_text_tr: "Lütfen oturun.", clip_url: null },
      pending_confirmations: [],
      can_finish_early: true,
      consents: ["health_data_processing"],
    });
    expect(st.red?.staff_text_tr).toBe("Lütfen oturun.");
    expect(st.question?.language).toBe("en");
    // An older api that still sends `staff_call` parses; the field is dropped.
    expect("staff_call" in SessionState.parse({ ...st, staff_call: { at: "2026-12-10T09:00:00Z", reason: "patient_request" } })).toBe(false);
  });

  it("red.staff_handoff: the api's shape parses; an unreadable block is dropped, the script stays", () => {
    const entry = { item_id: "medicine_list", label_tr: "İlaçlarınız", value_tr: "Hasta anlattı (doğrulanmadı): aspirin", status: "told_unconfirmed" };
    const red = RedScript.parse({
      script_id: "r",
      text: "Lütfen oturun.",
      staff_text_tr: "Lütfen oturun.",
      clip_url: null,
      staff_handoff: {
        level: "RED",
        trigger: { rule_id: "r_blood_vomit_stool", items: [{ item_id: "blood_vomit_stool", label_tr: "Kan", value_tr: "Evet", status: "answered" }] },
        complaint: null,
        medicines: [entry],
        age: null,
        sex: null,
        told: [entry],
        narrative_alert: [{ item_id: "blood_vomit_stool", label_tr: "Kan" }],
        conflicts: [{ item_id: "x", label_tr: "X", said: "alert", answer_tr: "Hayır", text_tr: "Çelişki" }],
      },
    });
    expect(red.staff_handoff?.medicines[0]?.value_tr).toContain("aspirin");
    expect(red.staff_handoff?.prompts).toEqual([]);
    const withPrompt = RedScript.parse({
      script_id: "r",
      text: "a",
      staff_handoff: { prompts: [{ code: "orthostatic", text_tr: "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun" }] },
    });
    expect(withPrompt.staff_handoff?.prompts[0]?.text_tr).toContain("hastaya sorun");
    expect(RedScript.parse({ script_id: "r", text: "a", staff_handoff: { medicines: "bozuk" } }).staff_handoff).toBeNull();
    expect(RedScript.parse({ script_id: "r", text: "a" }).staff_handoff).toBeUndefined();
  });

  it("interpret: null code or value is fine; a candidate with neither is dropped, not fatal", () => {
    const r = Interpretation.parse({
      item_id: "q",
      language: "tr",
      candidates: [
        { code: "no", value: null, label: "Hayır", quote: "yok", confirm_explicitly: true },
        { code: null, value: 100, label: "100 mg", quote: "yüz", confirm_explicitly: false },
        { code: null, value: null, label: "?", quote: "", confirm_explicitly: false },
      ],
      needs_confirmation: true,
      source: "rules",
    });
    expect(r.candidates.map((c) => c.label)).toEqual(["Hayır", "100 mg"]);
  });

  it("summary: item source/confirmed and the unconfirmed list", () => {
    const s = PatientSummary.parse({
      sections: [{ section_id: "complaint", title_tr: "Şikâyet", approved: false, clip_url: null, items: [
        { item_id: "a", label_tr: "Ağrı", value_tr: "Var", status: "answered", evidence: [], source: "narrative", confirmed: true },
      ] }],
      readback_text_tr: "…",
      triage: { level: "GREEN", patient_text_tr: "…" },
      language: "tr",
      unconfirmed: ["b"],
      document_hash: "h",
    });
    expect(s.unconfirmed).toEqual(["b"]);
    expect(s.sections[0]!.items[0]).toMatchObject({ source: "narrative", confirmed: true });
  });

  it("summary: a told but unconfirmed item parses and shows the api's marked text, never 'Sorulmadı' (sim r8 F2)", () => {
    const s = PatientSummary.parse({
      sections: [{ section_id: "symptoms", title_tr: "Belirtiler", approved: false, clip_url: null, items: [
        { item_id: "sudden_speech_difficulty", label_tr: "Konuşma bozukluğu", value_tr: "Anlattınız, kontrol edilmedi: Evet", status: "told_unconfirmed", evidence: [] },
      ] }],
      readback_text_tr: "",
      triage: { level: "RED", patient_text_tr: "…" },
      unconfirmed: ["sudden_speech_difficulty"],
      document_hash: "h",
    });
    const item = s.sections[0]!.items[0]!;
    expect(item.status).toBe("told_unconfirmed");
    expect(answerText(item, tr)).toBe("Anlattınız, kontrol edilmedi: Evet");
    expect(answerText(item, tr)).not.toBe(tr.summary.status.not_asked);
  });
});
