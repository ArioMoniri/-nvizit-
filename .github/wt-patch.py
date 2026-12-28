import sys
p = sys.argv[1]; s = open(p).read()
a = 'await expect(boxes).toHaveCount(3);'
i = s.index('test("items 6 and 7: the consent boxes')
j = s.index(a, i) + len(a)
log = '''
  for (const vp of [{ width: 1280, height: 900 }, { width: 1280, height: 800 }, { width: 1920, height: 1080 }, { width: 1080, height: 1920 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(vp);
    await page.waitForTimeout(400);
    const m = await page.evaluate(() => {
      const r = (el: Element | null) => { if (!el) return null; const b = el.getBoundingClientRect(); return { tag: el.tagName.toLowerCase(), type: (el as HTMLInputElement).type ?? "", w: +b.width.toFixed(1), h: +b.height.toFixed(1) }; };
      const t = document.getElementById("_r_8_");
      return { r8: r(t), r8label: t ? r(t.closest("label")) : null, boxes: [...document.querySelectorAll("input[type=checkbox]")].map((e) => ({ id: e.id, ...r(e) })) };
    });
    console.log(`WT107 ${vp.width}x${vp.height} ${JSON.stringify(m)}`);
  }
  await page.setViewportSize({ width: 1280, height: 900 });'''
s = s[:j] + log + s[j:]
open(p, "w").write(s); print("patched")
