import sys
p = sys.argv[1]; s = open(p).read()
a = 'console.log(`MAPQ-DR ${tag(c)} ${JSON.stringify(mq)}`);'
assert s.count(a) == 1
add = a + '''
          // PROOF ONLY: the still once her intro has passed and the question is in the box; what sits at the stray dot
          const say = page.locator(".sg-say .sg-say__turn");
          await expect.poll(async () => (await say.innerText().catch(() => "")).replace(/\\s+/g, " "), { timeout: 90_000 }).not.toMatch(/Vela|^$/);
          await page.waitForTimeout(2000);
          const qs = await page.evaluate(() => {
            const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
            const tray = document.querySelector<HTMLElement>(".sg-dock > .sg-in");
            const rtl = document.documentElement.dir === "rtl";
            const pt = (x: number, y: number) => document.elementsFromPoint(x, y).slice(0, 4).map((e) => {
              const b = e.getBoundingClientRect();
              return `${e.tagName.toLowerCase()}${e.id ? "#" + e.id : ""}.${[...e.classList].join(".")} [${Math.round(b.left)},${Math.round(b.top)},${Math.round(b.width)}x${Math.round(b.height)}]`;
            });
            const dot: string[] = [];
            for (const el of document.querySelectorAll<HTMLElement>("body *")) {
              const b = el.getBoundingClientRect();
              if (b.width > 0 && b.width <= 6 && b.height > 0 && b.height <= 6 && b.top > 95 && b.top < 125) dot.push(`${el.tagName.toLowerCase()}.${[...el.classList].join(".")} [${b.left.toFixed(1)},${b.top.toFixed(1)},${b.width.toFixed(1)}x${b.height.toFixed(1)}] op=${getComputedStyle(el).opacity}`);
            }
            return {
              text: turn?.innerText.replace(/\\s+/g, " ") ?? "",
              hidden: turn ? turn.scrollHeight - turn.clientHeight : -1,
              gap: turn && tray ? Math.round(tray.getBoundingClientRect().top - turn.getBoundingClientRect().bottom) : 999,
              bmShort: document.querySelector<HTMLElement>(".stg")?.style.getPropertyValue("--bm-short") || "0",
              at: pt(rtl ? 933 : 347, 112), small: dot,
            };
          });
          console.log(`QSTILL ${tag(c)} ${JSON.stringify(qs)}`);
          await page.screenshot({ path: `q-shots/${tag(c)}.png` });'''
s = s.replace(a, add)
open(p, "w").write(s); print("patched")
