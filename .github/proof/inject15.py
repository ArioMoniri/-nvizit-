import sys
# PROOF ONLY (C-VIVA): KEYFROST=on|off forces the keys' frost in designRegression (stills for C-MED).
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a="  await installMotionProbe(page);\n"
assert s.count(a)==1
s=s.replace(a,a+'''  if (process.env.KEYFROST) await page.addInitScript((v) => { (window as unknown as { __ONVIZIT_KEYFROST__?: string }).__ONVIZIT_KEYFROST__ = v; }, process.env.KEYFROST);
''')
open(p,"w",encoding="utf-8").write(s); print("keyfrost switch injected")
