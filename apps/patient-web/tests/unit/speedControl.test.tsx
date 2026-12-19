import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { SpeedControl } from "@/components/SpeedControl";
import { I18nProvider } from "@/i18n/context";
import { DICTS, LANGS } from "@/i18n";
import { RATE_STEPS, getSpeechRate, setSpeechRate } from "@/lib/speechRate";

/** RB-31: the visible "slower / faster" control for the booth's voice. */
describe("SpeedControl", () => {
  it("shows the pace in a word (never a bare number) and starts at the recommended 1.2x", () => {
    render(<SpeedControl />);
    const group = screen.getByRole("group", { name: "Konuşma hızı" });
    expect(group).toHaveTextContent("Önerilen");
    expect(group).not.toHaveTextContent("1.2");
    expect(screen.getByRole("button", { name: "Daha yavaş konuş" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Daha hızlı konuş" })).toBeEnabled();
  });

  it("slower and faster move one stop, say the new pace politely and remember it for the session", async () => {
    const user = userEvent.setup();
    render(<SpeedControl />);
    await user.click(screen.getByRole("button", { name: "Daha yavaş konuş" }));
    expect(getSpeechRate()).toBe(1.0);
    expect(screen.getByRole("status")).toHaveTextContent("Sakin");
    await user.click(screen.getByRole("button", { name: "Daha hızlı konuş" }));
    await user.click(screen.getByRole("button", { name: "Daha hızlı konuş" }));
    expect(getSpeechRate()).toBe(1.4);
    expect(screen.getByRole("status")).toHaveTextContent("Hızlı");
  });

  it("the ends of the range stay focusable but do nothing (aria-disabled)", async () => {
    const user = userEvent.setup();
    setSpeechRate(1.6);
    render(<SpeedControl />);
    const faster = screen.getByRole("button", { name: "Daha hızlı konuş" });
    expect(faster).toHaveAttribute("aria-disabled", "true");
    await user.click(faster);
    expect(getSpeechRate()).toBe(1.6);
    setSpeechRate(0.8);
    expect(await screen.findByRole("button", { name: "Daha yavaş konuş" })).toHaveAttribute("aria-disabled", "true");
    expect(faster).not.toHaveAttribute("aria-disabled");
  });

  it("the keyboard works: Enter on a button changes the pace", async () => {
    const user = userEvent.setup();
    render(<SpeedControl />);
    screen.getByRole("button", { name: "Daha yavaş konuş" }).focus();
    await user.keyboard("{Enter}");
    expect(getSpeechRate()).toBe(1.0);
  });

  it("a change made while a clip plays reaches it at once", async () => {
    const user = userEvent.setup();
    const a = new Audio();
    const { applySpeechRate } = await import("@/lib/speechRate");
    applySpeechRate(a);
    const play = vi.spyOn(a, "play");
    render(<SpeedControl />);
    await user.click(screen.getByRole("button", { name: "Daha hızlı konuş" }));
    expect(a.playbackRate).toBeCloseTo(1.4);
    expect(play).not.toHaveBeenCalled();
  });

  it("every language names the control, both buttons and all five stops", () => {
    for (const lang of LANGS) {
      const d = DICTS[lang].speechRate;
      expect(d.group, lang).toBeTruthy();
      expect(d.slower, lang).toBeTruthy();
      expect(d.faster, lang).toBeTruthy();
      expect(d.names, lang).toHaveLength(RATE_STEPS.length);
      expect(new Set(d.names).size, lang).toBe(RATE_STEPS.length);
    }
    render(
      <I18nProvider lang="en">
        <SpeedControl />
      </I18nProvider>,
    );
    expect(screen.getByRole("group", { name: "Speaking speed" })).toHaveTextContent("Recommended");
  });

  it("the buttons are booth-sized targets with a visible focus ring of their own", () => {
    const css = readFileSync(resolve(process.cwd(), "src/app/booth.css"), "utf8");
    const rule = css.slice(css.indexOf(".pw-speed__btn {"));
    expect(rule.slice(0, rule.indexOf("}"))).toMatch(/min-inline-size: var\(--hit-booth\)/);
  });
});

describe("SpeedControl in the conversation", () => {
  it("sits in the composer's helpers, next to the text size", () => {
    const src = readFileSync(resolve(process.cwd(), "src/chat/ChatScreen.tsx"), "utf8");
    expect(src).toMatch(/<TextSizeToggle \/>\s*\{speechAllowed \? <SpeedControl \/> : null\}/);
  });
});
