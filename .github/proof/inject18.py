import sys
# PROOF ONLY (C-VIVA), after inject13: ROWDUMP on every look of a screen that is not upright (landscape, square,
# phone): the box of .sg-top, every element inside it, the island and the lane, plus her words' box, rounded to
# 0.1 px, as one line to diff between two heads.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a="      console.log(`RPCHECK ${tag(this.c)} ${screen} :: ${d}`);\n"
assert s.count(a)==1
b=a+'''      const dump = await page.evaluate(() => {
        const W = document.documentElement.clientWidth, H = document.documentElement.clientHeight;
        if (W < H && W >= 700) return "";
        const r = (e: Element) => { const b = e.getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map((v) => Math.round(v * 10) / 10).join(","); };
        const top = document.querySelector(".stg .sg-top");
        const parts: string[] = [];
        if (top) { parts.push("top " + r(top)); top.querySelectorAll("*").forEach((e, i) => parts.push(i + ":" + e.tagName + "." + (e.getAttribute("class") || "").split(" ")[0] + " " + r(e))); }
        for (const q of [".sg-chip.sg-notch", ".sg-qmark-tip--lane", ".sg-say"]) { const e = document.querySelector(q); if (e) parts.push(q + " " + r(e)); }
        return parts.join(" | ");
      });
      if (dump) console.log(`ROWDUMP ${tag(this.c)} ${screen} :: ${dump}`);
'''
s=s.replace(a,b); open(p,"w",encoding="utf-8").write(s); print("row dump injected")
