# PROOF ONLY (C-UI): gridFold «sag_yan»: after the tap, if "which one?" is offered, choose «Sağ yan (böğür)» as a patient would, then the test's own «Tamam» and post checks run. Test-only.
import sys
p = sys.argv[1]; s = open(p).read()
a = '      const done = page.locator(".sg-dock .sg-key--pri").last();\n      await expect(done).toBeEnabled();\n'
assert s.count(a) == 1
b = '''      const done = page.locator(".sg-dock .sg-key--pri").last();
      if (c.want === "sag_yan") {
        const opts = page.locator(".sg-dock .bm-pick").getByRole("button");
        const names = await opts.allTextContents();
        console.log(`GFC offered ${JSON.stringify(names)} doneDisabled=${await done.isDisabled()}`);
        if (names.length) {
          const o = page.locator(".sg-dock .bm-pick").getByRole("button", { name: "Sağ yan (böğür)" });
          const ob = (await o.boundingBox())!;
          await page.touchscreen.tap(ob.x + ob.width / 2, ob.y + ob.height / 2);
          await page.waitForTimeout(700);
          const chips = await page.locator(".sg-dock .bm-chip").evaluateAll((es) => es.map((e) => e.getAttribute("data-code")));
          console.log(`GFC chose chips=${JSON.stringify(chips)} doneDisabled=${await done.isDisabled()}`);
        }
      }
      await expect(done).toBeEnabled();
'''
s = s.replace(a, b)
a2 = '      expect(p.value as unknown[], `posted ${JSON.stringify(p.value)}`).toContain(c.want);\n'
assert s.count(a2) == 1
s = s.replace(a2, '      console.log(`GFC posted ${JSON.stringify(p.value)}`);\n' + a2)
open(p, "w").write(s); print("patched")
