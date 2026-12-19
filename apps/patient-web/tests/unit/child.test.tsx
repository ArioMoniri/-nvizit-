import { describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DICTS, LANGS } from "@/i18n";
import { I18nProvider } from "@/i18n/context";
import { AnswererChoice } from "@/child/AnswererChoice";
import { CLAP_CLIP, SectionCelebrate } from "@/child/Celebrate";
import { StarPath } from "@/child/StarPath";
import { LOW_POWER_KEY, STAR_STEPS, childModeOf, lowPower, mayCelebrate, starsDone } from "@/child/childMode";
import { chatReducer, initialChat } from "@/chat/model";
import { getSpeechRate, setAudienceRate, setSpeechRate, SPEECH_RATE, SPEECH_RATE_KEY } from "@/lib/speechRate";
import { CHILD_EMOJI, Question, SessionState } from "@/lib/schemas";

/** RB-47: who answers in a paediatric visit and the child-mode presentation contract. */

const BASE = {
  session_id: "s",
  screen: "question",
  progress: { answered: 3, estimated_total: 12, fraction: 0.25 },
  mode: "typed",
  question: { item_id: "ear_side", kind: "single_choice", text_tr: "Hangi kulağın ağrıyor?", tier: "T2", options: [{ code: "sag", text_tr: "Sağ kulağım" }] },
};

function state(extra: Record<string, unknown> = {}): SessionState {
  return SessionState.parse({ ...BASE, ...extra });
}

describe("the session state", () => {
  it("has no child mode on an older api or an adult visit", () => {
    const s = state();
    expect(s.answerer ?? null).toBeNull();
    expect(childModeOf(s)).toBe("off");
    expect(mayCelebrate(s)).toBe(false);
  });

  it("reads the answerer, the presentation and the parent check", () => {
    const s = state({
      answerer: { value: "child", required: false, options: ["parent", "child"], age_band: "playful", age_source: "appointment", can_switch: true },
      presentation: { child_mode: "playful", audience: "child", voice_rate: 1.0, celebrate: true },
      parent_check: { required: false, item_ids: ["allergies"] },
    });
    expect(childModeOf(s)).toBe("playful");
    expect(mayCelebrate(s)).toBe(true);
    expect(s.parent_check?.item_ids).toEqual(["allergies"]);
  });

  it("never celebrates once the server says a red-flag fact was told", () => {
    expect(mayCelebrate(state({ presentation: { child_mode: "playful", audience: "child", celebrate: false } }))).toBe(false);
  });

  it("treats a mode it does not know as off", () => {
    expect(childModeOf(state({ presentation: { child_mode: "party", audience: "child", celebrate: true } }))).toBe("off");
  });
});

describe("decorations", () => {
  const q = (decoration: unknown) => Question.parse({ ...BASE.question, decoration });

  it("shows only an emoji of the fixed safe list", () => {
    expect(q({ topic: "ear", emoji: "👂", reward: "star", mascot_expression: "smile" }).decoration).toEqual({ topic: "ear", emoji: "👂", reward: "star", mascot_expression: "smile" });
    // Anything else the booth is sent is dropped, never drawn.
    expect(q({ topic: "ear", emoji: "🎉", reward: "star", mascot_expression: "smile" }).decoration?.emoji).toBeNull();
    expect(q({ topic: "ear", emoji: "<b>x</b>", reward: "confetti", mascot_expression: "dance" }).decoration).toEqual({ topic: "ear", emoji: null, reward: "none", mascot_expression: "calm" });
    expect(new Set(CHILD_EMOJI).size).toBe(CHILD_EMOJI.length);
  });

  it("is null when the api sends none", () => {
    expect(q(null).decoration).toBeNull();
    expect(Question.parse(BASE.question).decoration ?? null).toBeNull();
  });
});

describe("the celebration level and the child cheer", () => {
  it("reads the level and the clap, and drops what it does not know", () => {
    const s = state({ presentation: { child_mode: "playful", audience: "child", celebrate: true, celebration_level: "full", cheer_expression: "clap" } });
    expect(s.presentation?.celebration_level).toBe("full");
    expect(s.presentation?.cheer_expression).toBe("clap");
    const odd = state({ presentation: { child_mode: "playful", audience: "child", celebrate: true, celebration_level: "party", cheer_expression: "dance" } });
    expect(odd.presentation?.celebration_level ?? null).toBeNull();
    expect(odd.presentation?.cheer_expression ?? null).toBeNull();
    expect(Question.parse({ ...BASE.question, decoration: { topic: null, emoji: null, reward: "star", mascot_expression: "clap" } }).decoration?.mascot_expression).toBe("clap");
  });

  const wrap = (node: ReactNode) => <I18nProvider lang="tr">{node}</I18nProvider>;

  it("shows a moment it is mounted with (the section-complete moment mounts on the render that counts it)", () => {
    const { container } = render(wrap(<SectionCelebrate id={4} cheer="clap" />));
    expect(container.querySelector(".kid-celebrate")).not.toBeNull();
    expect(container.querySelector("video")?.getAttribute("src")).toBe(CLAP_CLIP);
  });

  it("plays the muted clap clip only with cheer `clap` and never on a low-power kiosk", () => {
    const { container, rerender } = render(wrap(<SectionCelebrate id={0} cheer="clap" />));
    rerender(wrap(<SectionCelebrate id={1} cheer="clap" />));
    const video = container.querySelector("video");
    expect(video?.getAttribute("src")).toBe(CLAP_CLIP);
    expect((video as HTMLVideoElement).muted).toBe(true);
    expect(video?.closest("[aria-hidden]")).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent(DICTS.tr.child.sectionDone.title);
    rerender(wrap(<SectionCelebrate id={2} cheer="clap" lowPower />));
    expect(container.querySelector("video")).toBeNull();
    rerender(wrap(<SectionCelebrate id={3} cheer={null} />));
    expect(container.querySelector("video")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent(DICTS.tr.child.sectionDone.title);
  });
});

describe("the star path", () => {
  it("fills with the server's progress and is full only after the questions", () => {
    expect(starsDone(0, "question")).toBe(0);
    expect(starsDone(0.25, "question")).toBe(1);
    expect(starsDone(0.99, "question")).toBe(STAR_STEPS - 1);
    expect(starsDone(1, "question")).toBe(STAR_STEPS - 1);
    expect(starsDone(0.5, "narrative")).toBe(0);
    expect(starsDone(0, "summary")).toBe(STAR_STEPS);
  });

  it("is one labelled image, stars for a child and plain steps for a teenager", () => {
    const playful = render(
      <I18nProvider lang="tr">
        <StarPath state={state()} mode="playful" />
      </I18nProvider>,
    );
    expect(screen.getByRole("img", { name: "İlerleme: 5 yıldızdan 1 tanesi tamam" })).toBeTruthy();
    expect(playful.container.querySelectorAll("svg")).toHaveLength(STAR_STEPS);
    playful.unmount();
    const teen = render(
      <I18nProvider lang="tr">
        <StarPath state={state()} mode="teen" />
      </I18nProvider>,
    );
    expect(teen.container.querySelectorAll("svg")).toHaveLength(0);
    expect(teen.container.querySelectorAll(".kid-path__dot")).toHaveLength(STAR_STEPS);
  });
});

describe("the answerer choice", () => {
  it("offers what the server lists, as large named buttons", async () => {
    const onChoose = vi.fn();
    render(
      <I18nProvider lang="tr">
        <AnswererChoice options={["parent", "child"]} busy={false} onChoose={onChoose} />
      </I18nProvider>,
    );
    expect(screen.getByRole("heading", { name: "Soruları kim yanıtlayacak?" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Çocuk/ }));
    await userEvent.click(screen.getByRole("button", { name: /Ebeveyn/ }));
    expect(onChoose.mock.calls).toEqual([["child"], ["parent"]]);
  });

  it("shows only the parent when the child is not offered", () => {
    render(
      <I18nProvider lang="tr">
        <AnswererChoice options={["parent"]} busy={false} onChoose={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it.each(LANGS)("%s has every child-mode string", (lang) => {
    const d = DICTS[lang].child;
    for (const text of [d.choiceTitle, d.choiceLead, d.parent, d.child, d.parentHint, d.childHint, d.switchTo.parent, d.switchTo.child, d.switched.parent, d.switched.child, d.sectionDone.title, d.parentCheck.title, d.parentCheck.lead, d.parentCheck.confirm, d.parentCheck.pending])
      expect(text.trim().length).toBeGreaterThan(3);
    expect(d.starPath(2, 5)).toMatch(/2/);
    expect(d.starPath(2, 5)).toMatch(/5/);
  });
});

describe("a switch from the menu", () => {
  it("says who answers now and asks the same question in the new words", () => {
    const next = state({ question: { ...BASE.question, text_tr: "Çocuğunuzun hangi kulağı ağrıyor?" } });
    const s = chatReducer(initialChat, { type: "answerer", note: "Tamam, bundan sonra ebeveyn yanıtlıyor.", state: next });
    const said = [...s.msgs, ...s.queue].map((m) => m.text);
    expect(said).toEqual(["Tamam, bundan sonra ebeveyn yanıtlıyor.", "Çocuğunuzun hangi kulağı ağrıyor?"]);
    expect(s.ask).toMatchObject({ kind: "question" });
    expect(s.asked?.text_tr).toBe("Çocuğunuzun hangi kulağı ağrıyor?");
  });

  it("only says the line when no question is on screen", () => {
    const s = chatReducer(initialChat, { type: "answerer", note: "Tamam.", state: state({ screen: "narrative", question: null }) });
    expect([...s.msgs, ...s.queue].map((m) => m.text)).toEqual(["Tamam."]);
    expect(s.ask).toBeNull();
  });
});

describe("the child's speaking rate", () => {
  it("is the default while nobody picked a rate, and never overrides a pick", () => {
    window.sessionStorage.clear();
    expect(getSpeechRate()).toBe(SPEECH_RATE);
    setAudienceRate(1.0);
    expect(getSpeechRate()).toBe(1.0);
    setAudienceRate(null);
    expect(getSpeechRate()).toBe(SPEECH_RATE);
    setSpeechRate(1.4, { chosen: true });
    setAudienceRate(1.0);
    expect(getSpeechRate()).toBe(1.4);
    setAudienceRate(null);
    window.sessionStorage.removeItem(SPEECH_RATE_KEY);
  });
});

describe("the low-power setting", () => {
  it("is read from the kiosk's storage", () => {
    window.localStorage.removeItem(LOW_POWER_KEY);
    expect(lowPower()).toBe(false);
    window.localStorage.setItem(LOW_POWER_KEY, "1");
    expect(lowPower()).toBe(true);
    window.localStorage.removeItem(LOW_POWER_KEY);
  });
});
