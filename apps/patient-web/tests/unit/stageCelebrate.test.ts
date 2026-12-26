import { describe, expect, it } from "vitest";
import { CONFETTI, CONFETTI_MS, FINISH_MAX_MS, FINISH_PARTICLES_AT, FINISH_SUBTLE_CONFETTI, MAX_MS, MOTES, FINISH_SUBTLE_MOTES, PARTICLE_GAP_MS, answerKind, confetti, minutesShown, motes, reward, ringFill, type Gate, type Level, type VisitEvent } from "@/stage/celebrate";
import { Presentation } from "@/lib/presentation";
import { Collected } from "@/lib/schemas";
import { completingAnswer } from "@/stage/view";

const gate = (g: Partial<Gate> = {}): Gate => ({ level: "subtle", quiet: false, still: false, ...g });
const EVENTS: VisitEvent[] = ["itemSettled", "itemSkipped", "corrected", "sectionDone", "visitDone"];
const LEVELS: Level[] = ["off", "subtle", "full"];
const moves = (r: ReturnType<typeof reward>) => r.card === "fly" || r.bump || r.ripple || r.stamp || r.motes > 0 || r.confetti > 0;

describe("the motivation gate: event × state → what may move", () => {
  it("the level is a setting: subtle by default, an unreadable value is subtle", () => {
    expect(Presentation.parse({}).celebrations.level).toBe("subtle");
    expect(Presentation.parse({ celebrations: { level: "loud" } }).celebrations.level).toBe("subtle");
  });

  it("table: every event at every level", () => {
    const row = (e: VisitEvent, level: Level) => {
      const r = reward(e, gate({ level, completedBy: "given" }));
      return [r.card, r.skipChip, r.bump, r.disc, r.ripple, r.stamp, r.motes, r.confetti];
    };
    expect(row("itemSettled", "off")).toEqual(["stay", false, false, "none", false, false, 0, 0]);
    expect(row("itemSettled", "subtle")).toEqual(["fly", false, true, "none", false, false, 0, 0]);
    expect(row("itemSettled", "full")).toEqual(["fly", false, true, "none", false, false, 0, 0]);
    expect(row("corrected", "subtle")).toEqual(["fly", false, true, "none", false, false, 0, 0]);
    expect(row("sectionDone", "off")).toEqual(["none", false, false, "none", false, false, 0, 0]);
    expect(row("sectionDone", "subtle")).toEqual(["none", false, false, "green", true, true, 0, 0]);
    expect(row("sectionDone", "full")).toEqual(["none", false, false, "green", true, true, MOTES, 0]);
    expect(row("visitDone", "off")).toEqual(["none", false, false, "green", false, false, 0, 0]);
    expect(row("visitDone", "subtle")).toEqual(["none", false, false, "green", false, true, 0, FINISH_SUBTLE_CONFETTI]);
    expect(row("visitDone", "full")).toEqual(["none", false, false, "green", false, true, 0, CONFETTI]);
  });

  it("rule 1: after a red-flag fact nothing celebrates, at any level, for any event; the note still shows, in place", () => {
    for (const level of LEVELS) {
      for (const e of EVENTS) {
        const r = reward(e, gate({ level, quiet: true, completedBy: "given" }));
        expect(moves(r), `${level} ${e}`).toBe(false);
        expect(r.disc, `${level} ${e}`).not.toBe("green");
      }
      // The patient must see it was recorded: the card stays in place for 1.2 s, it does not fly.
      expect(reward("itemSettled", gate({ level, quiet: true }))).toMatchObject({ card: "stay", ms: 1200 });
      // The end is marked in ink, never green.
      expect(reward("visitDone", gate({ level, quiet: true })).disc).toBe("ink");
      expect(reward("sectionDone", gate({ level, quiet: true, completedBy: "given" })).disc).toBe("none");
    }
  });

  it("rule 2: a skip or an 'I do not know' is acknowledged with the quiet chip, the same at every level, and never rewarded", () => {
    const base = reward("itemSkipped", gate());
    expect(base).toMatchObject({ skipChip: true, card: "none", bump: false, motes: 0, ms: 900 });
    for (const level of LEVELS) for (const still of [false, true]) expect(reward("itemSkipped", gate({ level, still }))).toEqual(base);
    for (const level of LEVELS) for (const completedBy of ["unknown", "skipped"] as const) expect(moves(reward("sectionDone", gate({ level, completedBy })))).toBe(false);
  });

  it("rule 3: the reward does not depend on what was answered (the gate is never told)", () => {
    expect(reward("itemSettled", gate())).toEqual(reward("itemSettled", gate()));
    expect(Object.keys(gate())).not.toContain("value");
  });

  it("rule 9: in-flow moments last at most 1.6 s, the finish at most 3 s", () => {
    for (const level of LEVELS) {
      for (const e of EVENTS) {
        const ms = reward(e, gate({ level, completedBy: "given" })).ms;
        expect(ms, `${level} ${e}`).toBeLessThanOrEqual(e === "visitDone" ? FINISH_MAX_MS : MAX_MS);
      }
    }
    expect(MAX_MS).toBe(1600);
    expect(reward("sectionDone", gate({ completedBy: "given" })).ms).toBe(1200);
  });

  it("rule 12: one particle effect at a time, none within 20 s of the last", () => {
    const full = (sinceParticles: number | null) => reward("sectionDone", gate({ level: "full", completedBy: "given", sinceParticles })).motes;
    expect(full(null)).toBe(MOTES);
    expect(full(PARTICLE_GAP_MS - 1)).toBe(0);
    expect(full(PARTICLE_GAP_MS)).toBe(MOTES);
  });

  it("rule 13 (owner, 2026-12-26, revising 78/79): adults get light motes at full in the visit and real confetti only at the finish; subtle has no particles but the finish's lighter burst", () => {
    for (const level of LEVELS)
      for (const e of EVENTS) {
        const r = reward(e, gate({ level, completedBy: "given" }));
        expect(r.confetti, `${level} ${e}`).toBe(e === "visitDone" && level !== "off" ? (level === "full" ? CONFETTI : FINISH_SUBTLE_CONFETTI) : 0);
        // Never both: the adult finish throws confetti instead of the motes.
        if (r.confetti) expect(r.motes).toBe(0);
      }
    for (const e of EVENTS) expect(reward(e, gate({ level: "subtle", completedBy: "given" })).motes).toBe(0);
    expect(FINISH_SUBTLE_CONFETTI).toBeLessThan(CONFETTI);
    // A child's finish keeps the light motes (they keep their stars elsewhere) and never gets confetti.
    for (const level of LEVELS) expect(reward("visitDone", gate({ level, child: true })).confetti).toBe(0);
    expect(reward("visitDone", gate({ level: "subtle", child: true })).motes).toBe(FINISH_SUBTLE_MOTES);
    expect(reward("visitDone", gate({ level: "full", child: true })).motes).toBe(MOTES);
    expect(FINISH_SUBTLE_MOTES).toBeLessThan(MOTES);
    const m = motes(MOTES);
    expect(m).toHaveLength(12);
    expect(m).toEqual(motes(MOTES));
    for (const p of m) {
      expect(p.dy).toBeLessThanOrEqual(-3);
      expect(p.dy).toBeGreaterThanOrEqual(-6);
      expect(p.size).toBeGreaterThanOrEqual(0.3);
      expect(p.size).toBeLessThanOrEqual(0.55);
      expect(p.delay).toBeLessThanOrEqual(0.18);
      expect(p.time + p.delay).toBeLessThanOrEqual(1.5);
      expect([0, 1, 2]).toContain(p.tone);
    }
  });

  it("the adult finish's confetti: shown once, within the 3 s finish, the same every time, colourful, and never after a red flag, still, off or within the particle gap", () => {
    expect(FINISH_PARTICLES_AT + CONFETTI_MS).toBeLessThanOrEqual(FINISH_MAX_MS);
    for (const level of LEVELS) {
      const r = reward("visitDone", gate({ level }));
      expect(r.ms, level).toBeLessThanOrEqual(FINISH_MAX_MS);
      // A RED fact or the RED core (`quiet`): none, at any level, for an adult or a child.
      for (const child of [false, true]) expect(reward("visitDone", gate({ level, quiet: true, child }))).toMatchObject({ confetti: 0, motes: 0, disc: "ink", stamp: false });
      expect(reward("visitDone", gate({ level, still: true })).confetti, `${level} still`).toBe(0);
      expect(reward("visitDone", gate({ level, sinceParticles: PARTICLE_GAP_MS - 1 })).confetti, `${level} gap`).toBe(0);
      // Only the finish: no in-flow event throws any.
      for (const e of EVENTS.filter((x) => x !== "visitDone")) expect(reward(e, gate({ level, completedBy: "given" })).confetti).toBe(0);
    }
    expect(reward("visitDone", gate({ level: "off" })).confetti).toBe(0);
    const p = confetti(CONFETTI);
    expect(p).toHaveLength(CONFETTI);
    expect(p).toEqual(confetti(CONFETTI));
    expect(new Set(p.map((x) => x.tone)).size).toBe(6);
    for (const x of p) {
      expect(x.delay + x.time).toBeLessThanOrEqual(CONFETTI_MS / 1000);
      expect(x.up).toBeLessThan(0);
      expect(x.fall).toBeGreaterThan(0);
      expect(Math.abs(x.rot)).toBeGreaterThanOrEqual(300);
    }
  });

  it("rules 14, 15: reduced motion or low power leave state changes only", () => {
    for (const level of LEVELS) for (const e of EVENTS) expect(moves(reward(e, gate({ level, still: true, completedBy: "given" }))), `${level} ${e}`).toBe(false);
    expect(reward("itemSettled", gate({ still: true }))).toMatchObject({ card: "stay", ms: 900 });
    expect(reward("sectionDone", gate({ still: true, completedBy: "given" }))).toMatchObject({ disc: "green", ripple: false });
  });

  it("a visit with a red flag at item 3: nothing moves from there to the end", () => {
    const visit: VisitEvent[] = ["itemSettled", "itemSettled", "itemSettled", "sectionDone", "itemSettled", "itemSkipped", "sectionDone", "visitDone"];
    const moved = visit.map((e, i) => moves(reward(e, gate({ level: "full", quiet: i >= 2, completedBy: "given" }))));
    expect(moved).toEqual([true, true, false, false, false, false, false, false]);
  });
});

describe("progress that never punishes", () => {
  it("the ring is front-loaded: the first item moves it a quarter, the last one to exactly 100", () => {
    expect(ringFill(0, 9)).toBe(0);
    expect(ringFill(1, 9)).toBe(25);
    expect(ringFill(5, 9)).toBe(63);
    expect(ringFill(9, 9)).toBe(100);
    expect(ringFill(1, 1)).toBe(100);
    expect(ringFill(1, 2)).toBe(25);
    const steps = Array.from({ length: 10 }, (_, d) => ringFill(d, 9));
    for (let i = 1; i < steps.length; i += 1) expect(steps[i]!).toBeGreaterThan(steps[i - 1]!);
  });

  it("the ring never moves backwards when an answer opens follow-ups: it holds until the real share catches up", () => {
    let shown = ringFill(3, 4);
    expect(shown).toBe(75);
    // Two follow-ups are added: 3 of 6 is less than what is shown.
    shown = ringFill(3, 6, shown);
    expect(shown).toBe(75);
    shown = ringFill(4, 6, shown);
    expect(shown).toBe(75);
    shown = ringFill(5, 6, shown);
    expect(shown).toBe(85);
    expect(ringFill(6, 6, shown)).toBe(100);
  });

  it("minutes left: whole minutes rounded up, and the figure only ever falls", () => {
    expect(minutesShown(null, 360)).toBe(6);
    expect(minutesShown(null, 301)).toBe(6);
    expect(minutesShown(6, 240)).toBe(4);
    // Follow-ups made the estimate longer: the figure does not climb.
    expect(minutesShown(4, 420)).toBe(4);
    expect(minutesShown(4, 59)).toBe(0);
    expect(minutesShown(4, null)).toBe(4);
    expect(minutesShown(null, undefined)).toBeNull();
    let shown: number | null = null;
    const seen: number[] = [];
    for (const s of [400, 380, 500, 300, 620, 200, 90, 30]) {
      shown = minutesShown(shown, s);
      seen.push(shown!);
    }
    for (let i = 1; i < seen.length; i += 1) expect(seen[i]!).toBeLessThanOrEqual(seen[i - 1]!);
  });

  it("how an answer was given is read from its receipt, and a section's completing answer from what changed in it", () => {
    const unknown = ["Bilmiyorum", "Hatırlamıyorum"];
    expect(answerKind("Hayır", "Hayır", unknown)).toBe("given");
    expect(answerKind("Bilmiyorum", "Bilmiyorum", unknown)).toBe("unknown");
    expect(answerKind("", undefined, unknown)).toBe("skipped");
    const make = (last: Record<string, unknown>) =>
      Collected.parse({ progress: { done: 0, total: 0 }, sections: [{ section_id: "a", title_tr: "A", progress: { done: 2, total: 2 }, items: [{ item_id: "x", label_tr: "X", value_tr: "Evet", status: "done" }, { item_id: "y", label_tr: "Y", ...last }] }] });
    const before = make({ status: "asking" });
    expect(completingAnswer(before, make({ status: "done", value_tr: "Hayır" }).sections[0]!, ["Bilmiyorum"])).toBe("given");
    expect(completingAnswer(before, make({ status: "done", value_tr: "Bilmiyorum" }).sections[0]!, ["Bilmiyorum"])).toBe("unknown");
    expect(completingAnswer(before, make({ status: "skipped" }).sections[0]!, ["Bilmiyorum"])).toBe("skipped");
  });
});
