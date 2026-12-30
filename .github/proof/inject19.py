import sys
p=sys.argv[1]; s=open(p).read()
anchor='      expect(m.lane).toBe(true);'
add='''      console.log("MICDUMP " + JSON.stringify(await page.evaluate(() => {
        const bx = (e: Element) => { const b = e.getBoundingClientRect(); return [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)]; };
        const tip = document.querySelector('[data-testid="mic-reason"]') as HTMLElement;
        const rows = [...document.querySelectorAll('.sg-top, .sg-top > *, .sg-top .rp-entry, .sg-top .rp-entry *')].map((e) => [String((e as HTMLElement).className).slice(0, 50), ...bx(e)]);
        const stg = document.querySelector('.stg');
        return { rem: parseFloat(getComputedStyle(document.documentElement).fontSize), stage: stg?.getAttribute('data-stage'), m: stg?.getAttribute('data-m'), attrs: stg ? [...stg.attributes].map((a) => a.name).join(' ') : '', tipTop: getComputedStyle(tip).insetBlockStart, tipPos: getComputedStyle(tip).position, tip: bx(tip), say: document.querySelector('.sg-say') ? bx(document.querySelector('.sg-say')!) : null, rows };
      })));
'''
assert anchor in s
s=s.replace(anchor, add+anchor,1); open(p,'w').write(s)
