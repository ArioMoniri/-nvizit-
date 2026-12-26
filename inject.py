import sys
p=sys.argv[1]; s=open(p,encoding="utf-8").read()
a='      test.info().annotations.push({ type: `${size.name} ${lang}`, description: JSON.stringify(m) });\n'
b=a+'''      {
        const later = await page.evaluate(async () => {
          const t = document.querySelector<HTMLElement>(".sg-say .sg-say__turn");
          const root = document.querySelector<HTMLElement>(".stg");
          const read = () => ({ s: t ? t.scrollHeight - t.clientHeight : -1, kbf: root?.style.getPropertyValue("--kbf"), fit: root?.style.getPropertyValue("--say-fit") });
          const out = [read()];
          for (let i = 0; i < 3; i++) { await new Promise((r) => setTimeout(r, 1000)); out.push(read()); }
          return out;
        });
        console.log("KBQ " + JSON.stringify({ case: `${size.name} ${lang}`, turnScroll: m.turnScroll, kbf: m.kbf, fit: m.fit, turnH: m.turn ? m.turn.b - m.turn.t : null, lineB: m.line?.b, turnB: m.turn?.b, sheetT: m.sheet?.t, later }));
      }
'''
assert s.count(a)==1; open(p,"w",encoding="utf-8").write(s.replace(a,b)); print("injected")
