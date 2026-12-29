import sys
# PROOF ONLY (C-VIVA): RPWAIT=ms waits before each design look's readback and screenshot (settled or mid-change?).
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a="    {\n      const d = await page.evaluate(() => {\n        const e = document.querySelector<HTMLElement>(\".rp-entry\");"
assert s.count(a)==1, "anchor"
s=s.replace(a,"    if (process.env.RPWAIT) await page.waitForTimeout(Number(process.env.RPWAIT));\n"+a)
open(p,"w",encoding="utf-8").write(s); print("wait injected")
