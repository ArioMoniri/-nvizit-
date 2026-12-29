import sys
# PROOF ONLY (C-VIVA): (NOBF/NOMT: test-only measures by a constructed stylesheet, read back as KBQ-CSS) a per-frame trace from page load of every input the landscape-typing fit reads, so the
# frames before the tap (the screen coming in) show which one moved when the fit first shrank. Changes only.
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a='  await page.goto("/");\n'
b='''  if (process.env.NOBF || process.env.NOMT) await page.addInitScript((m) => {
    const css = (m.bf ? "*, *::before, *::after { backdrop-filter: none !important; -webkit-backdrop-filter: none !important; }" : "") + (m.mt ? ".mt-layer, .mt-scope { display: none !important; }" : "");
    const put = () => { const sh = new CSSStyleSheet(); sh.replaceSync(css); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sh]; };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", put); else put();
  }, { bf: !!process.env.NOBF, mt: !!process.env.NOMT });
  await page.addInitScript(() => {
    const w = window as unknown as { __entry: string[] };
    w.__entry = [];
    let last = "";
    const r = (n: Element | null) => { if (!n) return "-"; const b = n.getBoundingClientRect(); return `${Math.round(b.left)},${Math.round(b.top)},${Math.round(b.width)}x${Math.round(b.height)}`; };
    const tick = () => {
      const stg = document.querySelector<HTMLElement>(".stg");
      if (stg) {
        const st = stg.style;
        const turn = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
        const sheet = document.querySelector<HTMLElement>(".sg-sheet");
        const dock = document.querySelector<HTMLElement>(".sg-dock:not(.is-gone)");
        const echo = document.querySelector<HTMLElement>(".sg-say .sg-echo");
        const listen = document.querySelector<HTMLElement>(".sg-say .sg-listen");
        const v = document.querySelector<HTMLElement>(".sg-viva:not(.sg-rest)");
        const k = [
          st.getPropertyValue("--say-fit") || "1", st.getPropertyValue("--kbf") || "-", st.getPropertyValue("--cap") || "-", st.getPropertyValue("--kb-lend") || "-",
          stg.dataset.kb !== undefined ? "kb" : "", stg.dataset.glide !== undefined ? "g" : "", stg.dataset.peek ?? "", stg.dataset.sheet ?? "", stg.dataset.m ?? "",
          turn ? `${turn.clientWidth}/${turn.scrollHeight}/${turn.clientHeight}` : "-",
          r(document.querySelector(".sg-say")), r(turn), echo ? echo.offsetHeight : "-", listen ? `${listen.offsetHeight}:${getComputedStyle(listen).visibility[0]}` : "-",
          sheet ? `${sheet.offsetTop}/${sheet.offsetHeight}` : "-", r(dock), dock ? dock.className.replace(/\\s+/g, ".") : "-",
          r(document.querySelector(".sg-top")), r(document.querySelector(".sg-rest")), v ? `${r(v)}:${getComputedStyle(v).visibility[0]}` : "-",
          st.getPropertyValue("--abs") || "-", st.getPropertyValue("--ctx") || "-", st.getPropertyValue("--cty") || "-", st.getPropertyValue("--ctk") || "-",
        ].join("|");
        if (k !== last) { w.__entry.push(`${Math.round(performance.now())}|${k}`); last = k; }
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.goto("/");
'''
assert s.count(a)==1; s=s.replace(a,b)
a2='      console.log(`KBQ-WAIT ${size.name} ${lang} t:fit:hidden:gap:lend ${wait}`);\n'
b2=a2+'''      {
        const en = await page.evaluate(() => (window as unknown as { __entry: string[] }).__entry.slice(0, 400));
        const css = await page.evaluate(() => { const d = document.querySelector(".sg-dock"); const k = document.querySelector(".sg-osk .sg-key"); const m = document.querySelector(".mt-layer"); return `dockBF=${d ? getComputedStyle(d).backdropFilter : "-"} keyBF=${k ? getComputedStyle(k).backdropFilter : "-"} mtLayer=${m ? getComputedStyle(m).display : "none-in-dom"} sheets=${document.adoptedStyleSheets.length}`; });
        console.log(`KBQ-CSS ${size.name} ${lang} ${css}`);
        console.log(`KBQ-ENTRY ${size.name} ${lang} minFit=${tr.minFit} t|fit|kbf|cap|lend|kb|glide|peek|sheet|m|turn w/sh/ch|say|turnRect|echoH|listen|sheet top/h|dock|dockCls|top|rest|viva|abs|ctx|cty|ctk`);
        for (const l of en) console.log(`KBQ-E ${size.name} ${lang} ${l}`);
      }
'''
assert s.count(a2)==1; s=s.replace(a2,b2); open(p,"w",encoding="utf-8").write(s); print("entry trace injected")
