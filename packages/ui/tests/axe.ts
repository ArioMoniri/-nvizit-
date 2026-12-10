import axe from "axe-core";
import { expect } from "vitest";

/** Runs axe on an element; colour contrast is covered by contrast.test.ts (jsdom cannot compute it). */
export async function expectNoAxeViolations(el: Element = document.body) {
  const res = await axe.run(el, {
    rules: {
      "color-contrast": { enabled: false },
      region: { enabled: false },
    },
  });
  const summary = res.violations.map((v) => `${v.id} (${v.impact}): ${v.help} -> ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
  expect(summary).toEqual([]);
}
