import sys
# PROOF ONLY (C-VIVA), after inject6: KEYFROST=on|off forces the keys' frost (what a fast or slow screen's check
# would give); the KBQ-CSS readback adds the page's data-key-frost and its own frame rate on the typing screen.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a='  await page.goto("/");\n'
assert s.count(a)==1
s=s.replace(a,'''  if (process.env.KEYFROST) await page.addInitScript((v) => { (window as unknown as { __ONVIZIT_KEYFROST__?: string }).__ONVIZIT_KEYFROST__ = v; }, process.env.KEYFROST);
'''+a)
a="sheets=${document.adoptedStyleSheets.length}`; });"
assert s.count(a)==1
s=s.replace(a,"sheets=${document.adoptedStyleSheets.length} keyFrost=${document.documentElement.dataset.keyFrost ?? \"on\"}`; });\n        const fps = await page.evaluate(() => new Promise<number>((done) => { let n = 0, t0 = 0; const f = (t: number) => { if (!t0) t0 = t; else n++; if (t - t0 < 1000) requestAnimationFrame(f); else done(Math.round((n * 1000) / (t - t0))); }; requestAnimationFrame(f); }));")
a="console.log(`KBQ-CSS ${size.name} ${lang} ${css}`);"
assert s.count(a)==1
s=s.replace(a,"console.log(`KBQ-CSS ${size.name} ${lang} ${css} fps=${fps}`);")
open(p,"w",encoding="utf-8").write(s); print("keyfrost readback injected")
