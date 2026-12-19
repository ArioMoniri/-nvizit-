import { describe, expect, it } from "vitest";
import { candidateOf } from "@/chat/answer";
import { readBackAnswer } from "@/chat/model";
import { InterpretCandidate, type Question } from "@/lib/schemas";

const onset: Question = {
  item_id: "onset",
  kind: "single_choice",
  text_tr: "Şikâyetiniz ne zamandır var?",
  help_tr: null,
  options: [{ code: "weeks", text_tr: "Birkaç hafta önce" }],
  unit: null,
  allow_skip: false,
  allow_unknown: true,
  tier: "T0",
  clip_url: null,
  group_id: null,
  min: null,
  max: null,
} as Question;

describe("sim review r23 m6: the stored week in the read-back", () => {
  it("reads back what the answer stores, not only the option", () => {
    // P5: "bi hafta oldu dedim" was read back as "Yani: Birkaç hafta önce, doğru mu?".
    const c = InterpretCandidate.parse({
      code: "weeks",
      label: "Birkaç hafta önce",
      related: [
        { item_id: "onset_unit", value: "hafta" },
        { item_id: "onset_amount", value: 1 },
      ],
      said_label: "1 hafta önce",
    });
    const candidate = candidateOf(c);
    expect(candidate).toEqual({ value: "weeks", label: "1 hafta önce" });
    expect(readBackAnswer(onset, candidate, "tr")).toBe("1 hafta önce");
  });

  it("keeps the option's label when the server sends nothing more exact", () => {
    const plain = InterpretCandidate.parse({ code: "weeks", label: "Birkaç hafta önce" });
    expect(candidateOf(plain).label).toBe("Birkaç hafta önce");
    const blank = InterpretCandidate.parse({ code: "weeks", label: "Birkaç hafta önce", said_label: "  " });
    expect(candidateOf(blank).label).toBe("Birkaç hafta önce");
  });
});
