import { describe, expect, it } from "vitest";
import { COMMIT_PAUSE_MS, initialTurn, turnReducer, type TurnSettings, type TurnState } from "@/stage/turn";

/**
 * T3-VERIFY (#353): the length cap counts from the start of THIS answer. A voice that brought no words (someone
 * beside the patient speaking, a "hmm") and then went quiet must not start the answer's clock: the patient's
 * real answer, more than `voice.answer_max_s` later, is otherwise cut at its first word.
 */
describe("the answer's length cap starts with the answer", () => {
  const settings: TurnSettings = { colleagueMode: "off", handoverLine: "", returnLine: "", bargeIn: true };
  const asking: TurnState = { ...initialTurn, expects: true };
  function run(ms: number, speech: (at: number) => boolean, words: [number, string][]) {
    let st = asking;
    let sentAt: number | null = null;
    for (let at = 0; at <= ms && sentAt === null; at += 20) {
      st = turnReducer(st, { type: "level", level: 0.5, speech: speech(at), at, settings });
      for (const [w, text] of words) if (w === at) st = turnReducer(st, { type: "heard", text, at, settings });
      if (at % 200 === 0) st = turnReducer(st, { type: "tick", at });
      if (st.outbox !== null) sentAt = at;
    }
    return { st, sentAt };
  }
  it("a wordless voice, then 25 s of quiet, then the answer: the answer is not cut at its first word", () => {
    const speech = (at: number) => at < 500 || (at >= 25_000 && at < 28_000);
    const words: [number, string][] = [[25_600, "hayır"], [26_400, "hayır hiç"], [27_200, "hayır hiç yayılmıyor"]];
    const { st, sentAt } = run(40_000, speech, words);
    expect(st.outbox).toBe("hayır hiç yayılmıyor");
    expect(sentAt!).toBeGreaterThanOrEqual(28_000 + COMMIT_PAUSE_MS - 200);
  });
});
