import sys
p=sys.argv[1]; s=open(p).read()
anchor='      expect(m.lane).toBe(true);'
add='''      console.log("MICDUMP " + JSON.stringify(await page.evaluate(() => {
        const bx = (e: Element) => { const b = e.getBoundingClientRect(); return [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)]; };
        const tip = document.querySelector('[data-testid="mic-reason"]') as HTMLElement;
        const rows = [...document.querySelectorAll('.sg-top, .sg-top > *, .sg-top .rp-entry, .sg-top .rp-entry *')].map((e) => [String((e as HTMLElement).className).slice(0, 50), ...bx(e)]);
        const stg = document.querySelector('.stg');
        const vx = document.querySelector(".vx-corner"); const pe = document.querySelector(".sg-top .rp-entry"); const pb = pe ? pe.getBoundingClientRect() : null; const hitEl = pb ? document.elementFromPoint(pb.x + pb.width / 2, pb.y + pb.height / 2) : null; const tb = tip.getBoundingClientRect(); return { vx: vx ? bx(vx) : null, pillHit: !!(hitEl && pe && pe.contains(hitEl)), clearPill: pb ? Math.round(tb.top - pb.bottom) : null, clearVx: vx ? Math.round(Math.min(Math.abs(tb.top - vx.getBoundingClientRect().bottom), 999)) : null, tipOnScreen: tb.top >= 0 && tb.bottom <= innerHeight && tb.left >= 0 && tb.right <= innerWidth, symm: pb ? Math.round((pb.left) - (innerWidth - pb.right)) : null, rem: parseFloat(getComputedStyle(document.documentElement).fontSize), stage: stg?.getAttribute('data-stage'), m: stg?.getAttribute('data-m'), attrs: stg ? [...stg.attributes].map((a) => a.name).join(' ') : '', tipTop: getComputedStyle(tip).insetBlockStart, tipPos: getComputedStyle(tip).position, tip: bx(tip), say: document.querySelector('.sg-say') ? bx(document.querySelector('.sg-say')!) : null, rows };
      })));
'''
assert anchor in s
s=s.replace(anchor, add+anchor,1); open(p,'w').write(s)
