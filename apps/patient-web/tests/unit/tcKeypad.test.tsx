import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { Keypad } from "@/stage/Dock";

/** #429, verifier F2: the T.C. keypad beside a physical keyboard. */
describe("the T.C. keypad beside a physical keyboard", () => {
  it("a tap never leaves the focus on a key, so the physical Enter looks the number up", () => {
    render(
      <I18nProvider lang="tr">
        <Keypad onDigit={() => undefined} onErase={() => undefined} onGo={() => undefined} canGo />
      </I18nProvider>,
    );
    for (const name of ["1", "0", tr.stage.onboarding.erase, tr.stage.onboarding.go]) {
      const key = screen.getByRole("button", { name });
      // The mouse-down's default (focusing the key) is prevented; the click still presses it.
      expect(fireEvent.mouseDown(key)).toBe(false);
      expect(document.activeElement).not.toBe(key);
    }
  });
});
