import { describe, expect, it } from "vitest";
import { BEAT_MAX_MS, BEAT_MIN_MS, beatDelay, encouragement, journeyValue, milestoneFor, sectionFill } from "@/lib/journey";

describe("journey", () => {
  it("fills sections in order and never beyond 1", () => {
    expect(sectionFill("narrative", 0)).toEqual({ story: 0.35, questions: 0, summary: 0 });
    expect(sectionFill("question", 0.5)).toEqual({ story: 1, questions: 0.5, summary: 0 });
    expect(sectionFill("question", 7)).toMatchObject({ questions: 1 });
    expect(sectionFill("question", Number.NaN)).toMatchObject({ questions: 0 });
    expect(journeyValue(sectionFill("done", 1))).toBe(1);
  });

  it("celebrates only forward section completions, never RED", () => {
    expect(milestoneFor("confirm", "question")).toBe("story");
    expect(milestoneFor("narrative", "question")).toBe("story");
    expect(milestoneFor("question", "summary")).toBe("questions");
    expect(milestoneFor("summary", "readback")).toBe("approved");
    expect(milestoneFor("question", "red")).toBeNull();
    expect(milestoneFor("question", "question")).toBeNull();
    expect(milestoneFor(null, "question")).toBeNull();
  });

  it("encouragement grows with progress and never pressures", () => {
    expect(encouragement(0, 0)).toBe("start");
    expect(encouragement(2, 0.2)).toBe("early");
    expect(encouragement(5, 0.5)).toBe("half");
    expect(encouragement(9, 0.8)).toBe("almost");
  });

  it("thinking beat is short, never adds to a slow network, and is off under reduced motion", () => {
    expect(beatDelay(0, false)).toBe(BEAT_MIN_MS);
    expect(beatDelay(200, false)).toBe(BEAT_MIN_MS - 200);
    expect(beatDelay(900, false)).toBe(0);
    expect(beatDelay(0, true)).toBe(0);
    expect(BEAT_MIN_MS).toBeGreaterThanOrEqual(300);
    expect(BEAT_MAX_MS).toBeLessThanOrEqual(600);
  });
});
