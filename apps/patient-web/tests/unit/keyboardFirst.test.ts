// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { keyAction, type KeyContext } from "@/stage/keyboardFirst";

const ctx = (o: Partial<KeyContext> = {}): KeyContext => ({ typing: false, canType: true, voice: true, back: false, tiles: 0, keys: 3, rtl: false, ...o });
const key = (k: string, mods: Partial<{ ctrlKey: boolean; metaKey: boolean; altKey: boolean; isComposing: boolean }> = {}) => ({ key: k, ctrlKey: false, metaKey: false, altKey: false, isComposing: false, ...mods });
const el = (html: string, sel: string) => {
  document.body.innerHTML = html;
  return document.querySelector(sel);
};

describe("keyboard-first input during the interview", () => {
  it("a printable key opens the typed answer with that character in it", () => {
    expect(keyAction(key("e"), document.body, ctx())).toEqual({ do: "type", ch: "e" });
    expect(keyAction(key("ş"), null, ctx())).toEqual({ do: "type", ch: "ş" });
    expect(keyAction(key("7"), null, ctx())).toEqual({ do: "type", ch: "7" });
    // Not where typing is not offered, not a lone space, never with Ctrl, ⌘ or Alt, never mid-composition.
    expect(keyAction(key("e"), null, ctx({ canType: false }))).toBeNull();
    expect(keyAction(key(" "), null, ctx())).toBeNull();
    for (const m of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }, { isComposing: true }]) expect(keyAction(key("e", m), null, ctx())).toBeNull();
    expect(keyAction(key("Shift"), null, ctx())).toBeNull();
  });

  it("a focused field keeps its keys; Escape from the answer field goes back to the voice", () => {
    const field = el('<input class="sg-field">', "input");
    expect(keyAction(key("e"), field, ctx({ typing: true }))).toBeNull();
    expect(keyAction(key("Enter"), field, ctx({ typing: true }))).toBeNull();
    expect(keyAction(key("Escape"), field, ctx({ typing: true }))).toEqual({ do: "voice" });
    expect(keyAction(key("Escape"), field, ctx({ typing: true, voice: false }))).toBeNull();
    const dialog = el('<dialog open><button>x</button></dialog>', "button");
    expect(keyAction(key("1"), dialog, ctx({ tiles: 3 }))).toBeNull();
  });

  it("number keys pick the tile with that number; Enter confirms; Escape takes the way back", () => {
    expect(keyAction(key("2"), null, ctx({ tiles: 4 }))).toEqual({ do: "tile", n: 2 });
    expect(keyAction(key("5"), null, ctx({ tiles: 4 }))).toBeNull();
    expect(keyAction(key("0"), null, ctx({ tiles: 4 }))).toEqual({ do: "type", ch: "0" });
    expect(keyAction(key("Enter"), document.body, ctx())).toEqual({ do: "confirm" });
    // A focused button is pressed by Enter itself.
    expect(keyAction(key("Enter"), el("<button>Evet</button>", "button"), ctx())).toBeNull();
    expect(keyAction(key("Escape"), null, ctx({ back: true }))).toEqual({ do: "back" });
    expect(keyAction(key("Escape"), null, ctx())).toBeNull();
    expect(keyAction(key("Escape"), null, ctx({ typing: true, back: true }))).toEqual({ do: "voice" });
  });

  it("the arrows move between the tray's keys, mirrored right to left", () => {
    expect(keyAction(key("ArrowRight"), null, ctx())).toEqual({ do: "move", by: 1 });
    expect(keyAction(key("ArrowLeft"), null, ctx())).toEqual({ do: "move", by: -1 });
    expect(keyAction(key("ArrowDown"), null, ctx())).toEqual({ do: "move", by: 1 });
    expect(keyAction(key("ArrowUp"), null, ctx())).toEqual({ do: "move", by: -1 });
    expect(keyAction(key("ArrowRight"), null, ctx({ rtl: true }))).toEqual({ do: "move", by: -1 });
    expect(keyAction(key("ArrowLeft"), null, ctx({ rtl: true }))).toEqual({ do: "move", by: 1 });
    expect(keyAction(key("ArrowRight"), null, ctx({ keys: 0 }))).toBeNull();
  });
});
