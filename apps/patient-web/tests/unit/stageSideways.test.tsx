import { describe, expect, it } from "vitest";
import { fireEvent, render } from "@testing-library/react";
import { I18nProvider } from "@/i18n/context";
import { StageRoot } from "@/stage/StageRoot";

/**
 * The stage never stays scrolled sideways (#329, the portrait column): a focus move during an entrance scrolled
 * the 360 px page 44 px left on a loaded machine, so the T.C. card stood partly off the screen.
 */
describe("the stage page never moves sideways", () => {
  for (const lang of ["tr", "ar"] as const) {
    it(`a sideways scroll is put back at once, vertical scroll is kept (${lang})`, () => {
      const { container } = render(
        <I18nProvider lang={lang}>
          <StageRoot stage="pip" label="stage">
            {() => <p>x</p>}
          </StageRoot>
        </I18nProvider>,
      );
      const stg = container.querySelector<HTMLElement>(".stg")!;
      stg.scrollLeft = lang === "ar" ? -44 : 44;
      stg.scrollTop = 30;
      fireEvent.scroll(stg);
      expect(stg.scrollLeft).toBe(0);
      expect(stg.scrollTop).toBe(30);
    });
  }
});
