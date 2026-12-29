# PROOF ONLY (C-UI): log, per frame where anything changes, what the kb fit reads (KB-IN), in the centred test.
import sys
p = sys.argv[1]; s = open(p).read()
a = "              const t = performance.now() - t0;\n              minFit = Math.min(minFit, fit);\n"
assert s.count(a) == 1
b = a + """              {
                const w = window as unknown as { __kbin?: string[]; __kbsig?: string };
                const col = document.querySelector<HTMLElement>(".sg-say");
                const vv = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
                const sh = document.querySelector<HTMLElement>(".sg-dock.is-kb");
                const cr = col ? col.getBoundingClientRect() : null;
                const vr = vv ? vv.getBoundingClientRect() : null;
                const st = root ? root.style : null;
                const g = (k: string) => (st ? st.getPropertyValue(k) : "");
                const sig = [fit, g("--kbf"), g("--cap"), g("--kb-lend"), turn ? turn.clientWidth : -1, turn ? turn.scrollHeight : -1, turn ? turn.clientHeight : -1,
                  cr ? `${Math.round(cr.left)},${Math.round(cr.top)},${Math.round(cr.width)}x${Math.round(cr.height)}` : "-",
                  vr ? `${Math.round(vr.left)},${Math.round(vr.top)},${Math.round(vr.width)}` : "-", vv ? getComputedStyle(vv).visibility : "-",
                  root?.dataset.peek ?? "-", root?.dataset.glide !== undefined ? "g" : "", g("--abx"), g("--aby"), g("--abs"), g("--vtk"), g("--ctk"),
                  sh ? Math.round(sh.getBoundingClientRect().top) : -1,
                  col ? col.offsetTop : -1, (() => { const x = document.querySelector<HTMLElement>(".sg-sheet"); return x ? x.offsetTop : -1; })(),
                  (() => { const x = document.querySelector<HTMLElement>(".sg-say .sg-listen"); return x ? x.offsetHeight : -1; })(),
                  document.documentElement.dataset.keyFrost ?? "on",
                  root ? ["stage", "kb", "island", "tip"].map((k) => `${k}=${root.dataset[k] ?? "~"}`).join(",") : "-",
                  root ? getComputedStyle(root).getPropertyValue("--st").trim() : "-",
                  (() => { const x = document.querySelector<HTMLElement>(".sg-say"); return x ? getComputedStyle(x).top : "-"; })(),
                  (() => { const x = document.querySelector<HTMLElement>(".sg-dock"); return x ? `${x.dataset.d ?? "~"}:${x.className}` : "-"; })(),
                  (turn?.textContent ?? "").length,
                  document.querySelector("[data-testid=mic-reason]") ? "REASON" : "-",
                  document.querySelector(".sg-notch [data-tier], .sg-notch .sg-won") ? "NOTE" : "-"].join("|");
                if (sig !== w.__kbsig) { (w.__kbin ??= []).push(`${Math.round(t)}|${sig}`); w.__kbsig = sig; }
              }
"""
s = s.replace(a, b)
c = "      const tr = await trace; // the sheet's slide, her step aside, the layout's passes\n"
assert s.count(c) == 1
s = s.replace(c, c + """      {
        const kin = await page.evaluate(() => (window as unknown as { __kbin?: string[] }).__kbin ?? []);
        console.log(`KB-IN ${size.name} ${lang} minFit=${tr.minFit} late=${tr.lateScroll} t|fit|kbf|cap|lend|turnW|turnSH|turnCH|say|viva|vis|peek|glide|abx|aby|abs|vtk|ctk|sheetTop|sayOT|sheetOT|listenH|frost|data|--st|sayTop|dock|textLen|reason|note`);
        for (const l of kin) console.log(`KB-IN ${size.name} ${lang} ${l}`);
      }
""")
d = "      const page = await ctx.newPage();\n"
assert s.count(d) >= 1
s = s.replace(d, d + "      if (process.env.KF) await page.addInitScript((v) => { (window as unknown as { __ONVIZIT_KEYFROST__?: string }).__ONVIZIT_KEYFROST__ = v; }, process.env.KF);\n", 1)
open(p, "w").write(s); print("patched")
