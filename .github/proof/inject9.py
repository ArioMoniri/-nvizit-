import sys
# PROOF ONLY (C-VIVA): at the options step of the stage happy path, record «Terleme»'s layout box (as the settle
# guard measures it: offset parent's rect + offsets) every frame from when its tile appears to the tap; tap once;
# if the choice did not register, wait 1.2 s and tap again, and log whether the settled re-tap answers.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
old='  await page.getByRole("button", { name: "Terleme" }).click();\n'
assert s.count(old)==1, "anchor"
new='''  await page.evaluate(() => {
    const w = window as unknown as { __box: string[]; __t0: number };
    w.__box = []; w.__t0 = performance.now();
    let last = "";
    const f = () => {
      const el = [...document.querySelectorAll<HTMLElement>(".sg-opt")].find((b) => b.textContent?.includes("Terleme"));
      if (el) {
        const op = el.offsetParent as HTMLElement | null;
        const r = op ? op.getBoundingClientRect() : el.getBoundingClientRect();
        const k = `${Math.round(r.left + el.offsetLeft)},${Math.round(r.top + el.offsetTop)},${el.offsetWidth}x${el.offsetHeight}`;
        if (k !== last) { w.__box.push(`${Math.round(performance.now() - w.__t0)}:${k}`); last = k; }
      }
      if (w.__box.length < 200) requestAnimationFrame(f);
    };
    requestAnimationFrame(f);
    document.addEventListener("pointerdown", () => w.__box.push(`${Math.round(performance.now() - w.__t0)}:DOWN`), true);
  });
  await page.getByRole("button", { name: "Terleme" }).click();
  await page.waitForTimeout(400);
  const terleme = page.getByRole("button", { name: "Terleme" });
  let first = await terleme.getAttribute("aria-pressed");
  let second = "-";
  if (first !== "true") {
    await page.waitForTimeout(1200);
    await terleme.click();
    await page.waitForTimeout(400);
    second = String(await terleme.getAttribute("aria-pressed"));
  }
  const box = await page.evaluate(() => (window as unknown as { __box: string[] }).__box.join(" "));
  console.log(`BOXTRACE first=${first} retap=${second} | ${box}`);
'''
s=s.replace(old,new); open(p,"w",encoding="utf-8").write(s); print("injected")
