import sys
# PROOF ONLY (C-VIVA): at every design look, check the report pill: fully on the screen, clear of the Vivax corner,
# no taller than its row, and its label's lines; logged as RPCHECK (ok or the problem) with the size/language.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
old="    this.found[screen] = f;\n"
assert s.count(old)==1, "anchor"
new='''    {
      const d = await page.evaluate(() => {
        const e = document.querySelector<HTMLElement>(".rp-entry");
        if (!e || e.offsetWidth === 0) return "none";
        const W = document.documentElement.clientWidth;
        const r = e.getBoundingClientRect();
        const row = e.closest(".sg-top")?.getBoundingClientRect();
        const m = document.querySelector(".vx-corner")?.getBoundingClientRect();
        const lab = e.querySelector<HTMLElement>(".rp-entry__label");
        const lh = lab ? parseFloat(getComputedStyle(lab).lineHeight) || 1 : 1;
        const lines = lab && lab.offsetHeight > 1 ? Math.round(lab.offsetHeight / lh) : 0;
        const bad: string[] = [];
        if (r.left < -1 || r.right > W + 1) bad.push(`off ${Math.round(r.left)}..${Math.round(r.right)} of ${W}`);
        if (m && r.left < m.right && r.right > m.left && r.top < m.bottom && r.bottom > m.top) bad.push(`corner [${Math.round(m.left)}..${Math.round(m.right)}]`);
        if (row && r.height > row.height + 1) bad.push(`taller ${Math.round(r.height)} > row ${Math.round(row.height)}`);
        if (lines > 2) bad.push(`${lines} lines`);
        return `${bad.length ? "BAD " + bad.join("; ") : "ok"} | pill ${Math.round(r.left)},${Math.round(r.top)} ${Math.round(r.width)}x${Math.round(r.height)} lines=${lines} row ${row ? `${Math.round(row.left)}..${Math.round(row.right)}` : "-"} corner ${m ? `${Math.round(m.left)}..${Math.round(m.right)}` : "-"}`;
      });
      console.log(`RPCHECK ${tag(this.c)} ${screen} :: ${d}`);
    }
    this.found[screen] = f;
'''
s=s.replace(old,new); open(p,"w",encoding="utf-8").write(s); print("injected")
