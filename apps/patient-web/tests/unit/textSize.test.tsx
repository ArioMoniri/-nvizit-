import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { I18nProvider } from "@/i18n/context";
import { Presentation } from "@/lib/presentation";
import { TEXT_SIZE_KEY, configureSizes, iconLevel, setLargeText, stepTextLevel, textLevel } from "@/lib/textSize";
import { StageRoot } from "@/stage/StageRoot";

/**
 * The patient's own size (RB-68): ONE control, text in three stops and the answer pictures with it; for this
 * session only (sessionStorage, wiped by resetBooth, RB-66); the booth's defaults until then.
 */
describe("patient sizes (textSize.ts)", () => {
  afterEach(() => {
    window.sessionStorage.clear();
    configureSizes({});
  });

  it("text moves one stop at a time between as designed and two stops larger; the pictures follow it", () => {
    expect([textLevel(), iconLevel()]).toEqual([0, 0]);
    stepTextLevel(-1);
    expect(textLevel()).toBe(0);
    stepTextLevel(1);
    stepTextLevel(1);
    stepTextLevel(1);
    expect([textLevel(), iconLevel()]).toEqual([2, 2]);
    expect(window.sessionStorage.getItem(TEXT_SIZE_KEY)).toBe("larger");
    // the chat view's on/off toggle still reads and writes the same key
    setLargeText(false);
    expect(textLevel()).toBe(0);
    expect(window.sessionStorage.getItem(TEXT_SIZE_KEY)).toBeNull();
    setLargeText(true);
    expect(window.sessionStorage.getItem(TEXT_SIZE_KEY)).toBe("large");
  });

  it("one control: the pictures always move with the text (no separate picture pick); a reset wipes it", () => {
    stepTextLevel(1);
    expect([textLevel(), iconLevel()]).toEqual([1, 1]);
    // an old separate picture pick of an earlier build is no longer read
    window.sessionStorage.setItem("onvizit.icon_size", "normal");
    expect(iconLevel()).toBe(1);
    window.sessionStorage.clear(); // what resetBooth() does (lib/reset.ts)
    expect([textLevel(), iconLevel()]).toEqual([0, 0]);
  });

  it("the booth's defaults apply until the patient picks; the picture default is a floor under the text", () => {
    const stage = Presentation.parse({ stage: { text_size_default: "large", icon_size_default: "larger" } }).stage;
    expect(stage).toEqual({ icon_animations: false, text_size_default: "large", icon_size_default: "larger" });
    configureSizes(stage);
    expect([textLevel(), iconLevel()]).toEqual([1, 2]);
    stepTextLevel(-1);
    expect([textLevel(), iconLevel()]).toEqual([0, 2]);
    // nonsense from the API falls back to as designed
    expect(Presentation.parse({ stage: { text_size_default: "huge" } }).stage.text_size_default).toBe("normal");
  });

  it("the stage root carries the sizes for its stylesheet (data-tz, data-iz)", () => {
    const { container } = render(
      <I18nProvider lang="tr">
        <StageRoot stage="call" label="x">
          {() => null}
        </StageRoot>
      </I18nProvider>,
    );
    const root = container.querySelector(".stg")!;
    expect(root.hasAttribute("data-tz")).toBe(false);
    act(() => stepTextLevel(1));
    expect(root.getAttribute("data-tz")).toBe("1");
    expect(root.getAttribute("data-iz")).toBe("1");
  });
});
