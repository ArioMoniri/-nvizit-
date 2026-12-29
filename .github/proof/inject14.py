import sys
# PROOF ONLY (C-VIVA): stills of the report pill's row for the owner. RPV=B adds, as test-only CSS (a constructed
# stylesheet, the page's CSP refuses an injected <style>), the symmetric row (corner room on both ends); RPV=C the
# symmetric row with the pill on a second row of its own on a portrait kiosk only. RPV=A (or none) is the draft.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
old="  await installMotionProbe(page);\n"
assert s.count(old)==1, "anchor"
new='''  await installMotionProbe(page);
  if (process.env.RPV === "B" || process.env.RPV === "C") {
    // B: symmetric everywhere. C: symmetric from 481 px; the phone keeps A's shape (decision 121, icon only).
    const symB = `.stg .sg-top:has(> .rp-slot) { left: calc(0.75rem + var(--vx-w)) !important; }
      @media (min-aspect-ratio: 1/1) { .stg .sg-top:has(> .rp-slot) { left: calc(1.25rem + var(--vx-w)) !important; } }`;
    const symC = `@media (min-width: 481px) { .stg .sg-top:has(> .rp-slot) { left: calc(0.75rem + var(--vx-w)) !important; } }
      @media (min-width: 481px) and (min-aspect-ratio: 1/1) { .stg .sg-top:has(> .rp-slot) { left: calc(1.25rem + var(--vx-w)) !important; } }`;
    const sym = process.env.RPV === "C" ? symC : symB;
    const second = `@media (max-aspect-ratio: 1/1) and (min-width: 700px) {
      .stg .sg-top:has(> .rp-slot) { flex-wrap: wrap !important; justify-content: center; row-gap: 0.5rem; }
      .stg .sg-top:has(> .rp-slot) > .rp-slot { margin-inline: auto !important; }
      .stg .sg-top:has(> .rp-slot) > .sg-bar .sg-in { max-width: calc(100cqi - var(--t-hist, 3.75rem) - 1.25rem) !important; }
      .rp-entry { max-inline-size: none !important; }
      .rp-entry .rp-entry__label { white-space: nowrap !important; }
      /* the second row's height (the pill, 3.25 rem, and the row gap) moves her words down: never under it */
      .stg:has(.sg-top > .rp-slot) .sg-say { margin-top: calc(3.25rem + 0.5rem) !important; } }`;
    const css = sym + (process.env.RPV === "C" ? second : "");
    await page.addInitScript((c) => {
      const put = () => { const sh = new CSSStyleSheet(); sh.replaceSync(c); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sh]; };
      if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", put); else put();
    }, css);
  }
'''
s=s.replace(old,new); open(p,"w",encoding="utf-8").write(s); print("injected")
