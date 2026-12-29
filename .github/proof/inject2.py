import sys
# PROOF ONLY: a per-frame trace of Viva's place (.stg data-peek) and her figure's visibility, from page load;
# each presence() sample first prints the changes since the last one ("TRACE"), so a one-frame "gone" after the tap shows.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a='  await page.goto("/");\n'
b='''  await page.addInitScript(() => {
    const w = window as unknown as { __trace: { t: number; peek: string; vis: string }[] };
    w.__trace = [];
    let last = "";
    const tick = () => {
      const stg = document.querySelector<HTMLElement>(".stg");
      const f = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
      const peek = stg?.dataset.peek ?? "";
      const vis = f ? getComputedStyle(f).visibility : "none";
      const key = peek + "|" + vis;
      if (key !== last) { w.__trace.push({ t: Math.round(performance.now()), peek, vis }); last = key; }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.goto("/");
'''
assert s.count(a)==1; s=s.replace(a,b)
a2='  await page.waitForTimeout(900);\n'
b2='''  await page.waitForTimeout(900);
  {
    const tr = await page.evaluate(() => { const w = window as unknown as { __trace: unknown[] }; const t = w.__trace; w.__trace = []; return t; });
    console.log("TRACE " + JSON.stringify({ size: size.name, screen, tr }));
  }
'''
assert s.count(a2)==1; s=s.replace(a2,b2); open(p,"w",encoding="utf-8").write(s); print("trace injected")
