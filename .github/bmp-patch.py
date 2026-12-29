# PROOF ONLY (C-UI): probe what a body-map tap did (BMP lines + a screenshot) in bodyMap :184 and gridFold sag_yan. Test-only.
import sys, re
probe = '''async function bmProbe(page: import("@playwright/test").Page, label: string) {
  const r = await page.evaluate(() => {
    const mv = (window as unknown as { __bodyMap?: { lastTap?: unknown; guarded?: number; state?: unknown } }).__bodyMap;
    const keys = [...document.querySelectorAll<HTMLButtonElement>(".sg-dock .sg-key--pri")];
    const live = [...document.querySelectorAll<HTMLElement>(".sg-dock [aria-live], .sg-dock .bm-status, .sg-dock .bm-hint")].map((e) => (e.textContent || "").trim()).filter(Boolean);
    return {
      lastTap: mv?.lastTap ?? null, guarded: mv?.guarded ?? null, state: mv?.state ?? null,
      pick: [...document.querySelectorAll(".sg-dock .bm-pick button")].map((b) => (b.textContent || "").trim()),
      chips: [...document.querySelectorAll(".sg-dock .bm-chip")].map((c) => c.getAttribute("data-code")),
      doneDisabled: keys.length ? keys[keys.length - 1]!.disabled : null, live,
      bmShort: getComputedStyle(document.querySelector(".stg") as HTMLElement).getPropertyValue("--bm-short"),
    };
  });
  console.log(`BMP ${process.env.PROBE_TREE ?? "?"} ${label} ${JSON.stringify(r)}`);
  await page.screenshot({ path: `probe-shots/${process.env.PROBE_TREE ?? "x"}-${process.env.PROBE_ROUND ?? "0"}-${label}.png` }).catch(() => {});
}
'''
p = sys.argv[1]; s = open(p).read()
kind = sys.argv[2]
# put the helper after the imports
m = list(re.finditer(r'^import .*;\n', s, re.M))[-1]
s = s[:m.end()] + probe + s[m.end():]
if kind == "bodyMap":
    a = '  await page.mouse.click(spine![0], spine![1]);\n'
    assert s.count(a) == 1
    s = s.replace(a, a + '  await page.waitForTimeout(1000);\n  console.log(`BMP ${process.env.PROBE_TREE} spine-pt ${JSON.stringify(spine)}`);\n  await bmProbe(page, "spine");\n')
else:
    a = '      const done = page.locator(".sg-dock .sg-key--pri").last();\n      await expect(done).toBeEnabled();\n'
    assert s.count(a) == 1
    b = '''      const done = page.locator(".sg-dock .sg-key--pri").last();
      if (c.want === "sag_yan") {
        console.log(`BMP ${process.env.PROBE_TREE} at ${JSON.stringify({ key: at.key, pt: at.pt, seen: at.codes })}`);
        await bmProbe(page, "tap1");
        if (await done.isDisabled()) {
          await page.waitForTimeout(1700);
          await page.touchscreen.tap(at.pt![0], at.pt![1]);
          await page.waitForTimeout(700);
          await bmProbe(page, "tap2");
        }
      }
      await expect(done).toBeEnabled();
'''
    s = s.replace(a, b)
open(p, "w").write(s); print("patched", kind)
