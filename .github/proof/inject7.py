import sys
# PROOF ONLY (C-VIVA): at the options step of the stage happy path, log what the settle guard sees at the finger's
# pointerdown on «Terleme» (running animations on the tile and its ancestors, with property, progress and
# local time) and whether the choice registered.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
old='  await page.getByRole("button", { name: "Terleme" }).click();\n'
assert s.count(old)==1, "anchor"
new='''  await page.evaluate(() => {
    const w = window as unknown as { __tap: string[] };
    w.__tap = [];
    document.addEventListener("pointerdown", (e) => {
      const t0 = performance.now();
      const out: string[] = [];
      for (let n = e.target as Element | null; n; n = n.parentElement) {
        for (const a of n.getAnimations ? n.getAnimations() : []) {
          const tm = a.effect?.getComputedTiming();
          const tp = (a as Animation & { transitionProperty?: string }).transitionProperty ?? (a as Animation & { animationName?: string }).animationName ?? "?";
          out.push(`${n.tagName.toLowerCase()}.${String(n.className).split(" ").slice(0, 2).join(".")}:${tp}:${a.playState}:p=${Number(tm?.progress ?? -1).toFixed(2)}:t=${Math.round(Number(tm?.localTime ?? -1))}/${Math.round(Number(tm?.endTime ?? -1))}`);
        }
      }
      w.__tap.push(`down at ${Math.round(t0)} on ${(e.target as Element).closest(".sg-opt")?.textContent ?? "-"} | ${out.join(" ; ") || "no animations"}`);
    }, true);
  });
  await page.getByRole("button", { name: "Terleme" }).click();
  await page.waitForTimeout(400);
  const tap = await page.evaluate(() => (window as unknown as { __tap: string[] }).__tap);
  const st = await page.getByRole("button", { name: "Terleme" }).evaluate((b) => `pressed=${b.getAttribute("aria-pressed")} checked=${b.getAttribute("aria-checked")} cls=${b.className}`);
  const dv = await page.getByRole("button", { name: "Devam" }).evaluate((b) => `devamDisabled=${(b as HTMLButtonElement).disabled}`);
  console.log(`TAPTRACE ${tap.join(" || ")} || ${st} ${dv}`);
'''
s=s.replace(old,new); open(p,"w",encoding="utf-8").write(s); print("injected")
