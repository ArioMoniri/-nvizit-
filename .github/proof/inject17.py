import sys
# PROOF ONLY (C-VIVA), after inject13: LANECHECK on every look of an upright screen with the report pill: data-island
# and then data-tip forced on the stage, a probe in the lane (.sg-qmark-tip--lane, the reason's 3.5 rem at most), and
# the island pill's own box (its top, 3.5 rem at most); the pill must meet neither, and her words must start below
# both. Restored after each.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a="      console.log(`RPCHECK ${tag(this.c)} ${screen} :: ${d}`);\n"
assert s.count(a)==1
b=a+'''      const lane = await page.evaluate(async () => {
        const stg = document.querySelector<HTMLElement>(".stg");
        const e = document.querySelector<HTMLElement>(".rp-entry");
        const W = document.documentElement.clientWidth, H = document.documentElement.clientHeight;
        if (!stg || !e || e.offsetWidth === 0 || W > H || W < 700) return "n/a";
        const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
        const out: string[] = [];
        for (const attr of ["island", "tip"]) {
          const probe = document.createElement("div");
          probe.className = "sg-qmark-tip--lane";
          probe.style.height = "3.5rem";
          probe.style.width = "20rem";
          stg.appendChild(probe);
          stg.dataset[attr] = "";
          await new Promise((r) => setTimeout(r, 450));
          const p = e.getBoundingClientRect();
          const l = probe.getBoundingClientRect();
          const n = document.querySelector<HTMLElement>(".sg-chip.sg-notch");
          const nTop = n ? parseFloat(getComputedStyle(n).top) : NaN;
          const nBot = nTop + 3.5 * rem;
          const say = document.querySelector<HTMLElement>(".sg-say");
          const sTop = say ? say.getBoundingClientRect().top : NaN;
          const bad: string[] = [];
          if (p.bottom > l.top && p.top < l.bottom && p.left < l.right && p.right > l.left) bad.push("pill over lane");
          if (n && p.bottom > nTop) bad.push("pill over island");
          if (say && sTop < l.bottom) bad.push(`words ${Math.round(sTop)} above lane end ${Math.round(l.bottom)}`);
          if (say && n && sTop < nBot) bad.push(`words above island end ${Math.round(nBot)}`);
          out.push(`${attr}: ${bad.length ? "BAD " + bad.join(", ") : "ok"} pill ${Math.round(p.top)}-${Math.round(p.bottom)} lane ${Math.round(l.top)}-${Math.round(l.bottom)} island ${Math.round(nTop)}-${Math.round(nBot)} words ${Math.round(sTop)}`);
          probe.remove();
          delete stg.dataset[attr];
          await new Promise((r) => setTimeout(r, 300));
        }
        return out.join(" | ");
      });
      if (lane !== "n/a") console.log(`LANECHECK ${tag(this.c)} ${screen} :: ${lane}`);
'''
s=s.replace(a,b); open(p,"w",encoding="utf-8").write(s); print("lane check injected")
