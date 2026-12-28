import sys
p = sys.argv[1]; s = open(p).read()
i = s.index('test("(d) a late reading after moving on is dropped"')
head, d = s[:i], s[i:]
end = d.index('\n    });\n') + len('\n    });\n')
body, tail = d[:end], d[end:]
click = 'await dock(page).getByRole("button", { name: /Batma/ }).click();'
assert click in body
probe = '''const vkBox = async () => { const b = await dock(page).getByRole("button", { name: /Batma/ }).boundingBox(); return b ? [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)] : null; };
      const vkB0 = await vkBox();
      await page.waitForTimeout(300);
      const vkB1 = await vkBox();
      await page.evaluate(() => {
        const w = window as unknown as { vkc: { pd: number; cap: number; bub: number } };
        w.vkc = { pd: 0, cap: 0, bub: 0 };
        const opt = (e: Event) => !!(e.target as Element | null)?.closest?.(".sg-opt");
        window.addEventListener("pointerdown", (e) => { if (opt(e)) w.vkc.pd += 1; }, true);
        window.addEventListener("click", (e) => { if (opt(e)) w.vkc.cap += 1; }, true);
        window.addEventListener("click", (e) => { if (opt(e)) w.vkc.bub += 1; }, false);
      });
      '''
body = body.replace(click, probe + click + '\n      const vkT0 = Date.now();', 1)
poll = 'await expect.poll(() => api.posts("/answers").length, { timeout: 15_000 }).toBe(1);'
assert poll in body
body = body.replace(poll, 'try { ' + poll + ' } finally { const vkc = await page.evaluate(() => (window as unknown as { vkc: unknown }).vkc); console.log(`VKD-TAP ${size.name} ms=${Date.now() - vkT0} answers=${api.posts("/answers").length} box-300ms=${JSON.stringify(vkB0)} box0=${JSON.stringify(vkB1)} probe=${JSON.stringify(vkc)}`); }', 1)
fin = 'expect(api.posts("/answers").map('
body = body.replace(fin, 'console.log(`VKD-LATE ${size.name} answers=${api.posts("/answers").length} posts=${JSON.stringify(api.posts("/answers").map((a) => [(a as { item_id: string }).item_id, (a as { value: unknown }).value]))} interpret=${api.posts("/interpret").length}`);\n      ' + fin, 1)
open(p, "w").write(head + body + tail); print("patched", p)
