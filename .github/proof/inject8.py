import sys
# PROOF ONLY (C-VIVA): when a design look finds rp-entry, log the screen, the pill's own size and every ancestor
# with a transform, scale or zoom (its class, value and rect), and the Vivax corner mark's rect.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
old="    this.found[screen] = f;\n"
assert s.count(old)==1, "anchor"
new='''    if (f.some((x) => x.includes("rp-entry"))) {
      const d = await page.evaluate(() => {
        const e = document.querySelector<HTMLElement>(".rp-entry");
        if (!e) return "no rp-entry";
        const r = e.getBoundingClientRect();
        const out = [`rp ${Math.round(r.left)},${Math.round(r.top)},${Math.round(r.right)},${Math.round(r.bottom)} own ${e.offsetWidth}x${e.offsetHeight}`];
        for (let n: HTMLElement | null = e; n; n = n.parentElement) {
          const cs = getComputedStyle(n);
          const tf = [cs.transform !== "none" ? `tf=${cs.transform}` : "", cs.scale !== "none" ? `scale=${cs.scale}` : "", cs.translate !== "none" ? `tr=${cs.translate}` : "", cs.zoom && cs.zoom !== "1" ? `zoom=${cs.zoom}` : "", cs.position !== "static" ? `pos=${cs.position}` : ""].filter(Boolean).join(" ");
          const b = n.getBoundingClientRect();
          if (tf || n === e.parentElement) out.push(`${n.tagName.toLowerCase()}.${String(n.className).split(" ").slice(0, 3).join(".")} [${Math.round(b.left)},${Math.round(b.top)},${Math.round(b.right)},${Math.round(b.bottom)}] ${tf}`);
        }
        const m = document.querySelector(".vx-corner, [data-vivax-corner], .pw-corner");
        if (m) { const q = m.getBoundingClientRect(); out.push(`corner ${m.className} [${Math.round(q.left)},${Math.round(q.top)},${Math.round(q.right)},${Math.round(q.bottom)}]`); }
        out.push(`W=${document.documentElement.clientWidth} H=${innerHeight}`);
        return out.join(" | ");
      });
      console.log(`RPTRACE ${tag(this.c)} ${screen} :: ${d}`);
    }
    this.found[screen] = f;
'''
s=s.replace(old,new); open(p,"w",encoding="utf-8").write(s); print("injected")
