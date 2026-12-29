# PROOF ONLY (C-UI): in the centred typing test, measure the top row's free space and the notch's widths, and shoot a still with a notch clone in the row's centre.
import sys
p = sys.argv[1]; s = open(p).read()
a = '      await expect(page.locator(".sg-dock.is-kb .sg-osk")).toBeVisible({ timeout: 15_000 });\n'
assert s.count(a) >= 1
b = a + '''      if (process.env.GAP) {
        await page.waitForTimeout(1800);
        const m = await page.evaluate((lng) => {
          const W = innerWidth, H = innerHeight;
          const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
          const y0 = rem * 1, y1 = rem * 4.25;
          const vis = (e: Element) => { const cs = getComputedStyle(e); return cs.visibility !== "hidden" && cs.display !== "none" && parseFloat(cs.opacity) > 0.05; };
          const hit = (e: Element) => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height >= 16 && r.width < W * 0.7 && r.top < y1 && r.bottom > y0 && r.top >= 0 && vis(e); };
          const all = [...document.querySelectorAll(".stg *")].filter(hit).filter((e) => !e.closest(".sg-notch") && !e.closest(".sg-say") && !e.closest(".sg-dock"));
          const outer = all.filter((e) => !all.some((o) => o !== e && o.contains(e) === false && false));
          const tops = outer.filter((e) => !outer.some((o) => o !== e && o.contains(e)));
          const boxes = tops.map((e) => { const r = e.getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom), c: (e as HTMLElement).className.toString().slice(0, 40) }; });
          const iv = boxes.map((x) => [x.l, x.r]).sort((p, q) => p[0] - q[0]);
          const free: number[][] = []; let at = 0;
          for (const [l, r] of iv) { if (l > at) free.push([at, l]); at = Math.max(at, r); }
          if (at < W) free.push([at, W]);
          const inner = free.filter(([l, r]) => l > 0 && r < W);
          const big = inner.reduce((p, q) => (q[1] - q[0] > p[1] - p[0] ? q : p), [0, 0]);
          const cx = W / 2; const mid = inner.find(([l, r]) => l <= cx && r >= cx) ?? [0, 0];
          const cap = (document.querySelector(".sg-bar")?.textContent ?? "").replace(/\\s+/g, " ").trim();
          const done: Record<string, (n: string) => string> = { tr: (n) => `${n} tamam`, ar: (n) => `${n}: تم`, ru: (n) => `${n}: готово` };
          const stg = document.querySelector(".stg")!;
          const width = (text: string, compact = false) => {
            const d = document.createElement("div");
            d.className = "sg-chip sg-notch is-on gapprobe";
            d.innerHTML = compact ? `<span class="nh"><span class="nk"><svg viewBox="0 0 24 24"><circle class="dc" cx="12" cy="12" r="11"/></svg></span></span>` : `<p class="sg-won"><span></span></p>`;
            if (!compact) d.querySelector("span")!.textContent = text;
            stg.appendChild(d);
            const w = d.getBoundingClientRect().width; d.remove(); return Math.round(w);
          };
          const longTr = "İlaçlarınız ve alerjileriniz";
          return { W, H, rem, boxes, free: inner, big, mid, cap, wCap: width(done[lng]!(cap)), wLongTr: width(done[lng]!(longTr)), wCompact: width("", true) };
        }, lang);
        console.log(`NOTCHGAP ${size.name} ${lang} ${JSON.stringify(m)}`);
        await page.evaluate((lng) => {
          const d = document.createElement("div");
          d.className = "sg-chip sg-notch is-on";
          d.style.setProperty("--isl-top", "1rem");
          d.innerHTML = `<p class="sg-won"><span></span></p>`;
          const cap = (document.querySelector(".sg-bar")?.textContent ?? "").replace(/\\s+/g, " ").trim();
          d.querySelector("span")!.textContent = lng === "tr" ? `${cap} tamam` : lng === "ar" ? `${cap}: تم` : `${cap}: готово`;
          document.querySelector(".stg")!.appendChild(d);
        }, lang);
        mkdirSync("test-results/gap", { recursive: true });
        await page.screenshot({ path: `test-results/gap/${size.width}x${size.height}-${lang}.png` });
        await ctx.close();
        return;
      }
'''
s = s.replace(a, b, 1)
open(p, "w").write(s); print("patched")
