import { copyFileSync, mkdirSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** axe-core WCAG 2.2 A/AA scan of the current screen; must be clean. */
export async function expectNoAxeViolations(page: Page, screen: string): Promise<void> {
  // Let entrance motion settle so contrast is measured on final colours.
  await page.waitForTimeout(500);
  // …and wait for any finite entrance still running (container-first delays can pass 500 ms).
  await page.evaluate(() =>
    Promise.race([
      Promise.all(
        document
          .getAnimations()
          .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
          .map((a) => a.finished.catch(() => undefined)),
      ),
      new Promise((r) => setTimeout(r, 1500)),
    ]),
  );
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  const summary = results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  expect(summary, `axe violations on ${screen}`).toEqual([]);
}

export async function shot(page: Page, name: string): Promise<void> {
  await page.waitForTimeout(400);
  await page.screenshot({ path: `tests/screenshots/${name}.png`, fullPage: false });
}

/** Design review copies (deviceScaleFactor 1, 1280×900, from the booth project); only when I18N_DESIGN_DIR is set. */
const DESIGN_DIR = process.env.I18N_DESIGN_DIR;

/** A screenshot under tests/screenshots, also copied to the design review folder when I18N_DESIGN_DIR is set. */
export async function designShot(page: Page, name: string): Promise<void> {
  await shot(page, name);
  if (!DESIGN_DIR) return;
  try {
    mkdirSync(DESIGN_DIR, { recursive: true });
    copyFileSync(`tests/screenshots/${name}.png`, `${DESIGN_DIR}/${name}.png`);
  } catch {
    // review copy only
  }
}
