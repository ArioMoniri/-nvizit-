/**
 * What one place question offers on the body map: the server's regions (signed codes and plain names, in the
 * session's language) mapped onto the atlas.
 *
 * - A leaf of the drawing records as its booth code (`boothOf`: the finer hand and foot parts roll up). It is a
 *   region of its own only when the finer name is signed (`fine`, the draft words of the localisation overlay once
 *   the owner signs them); until then the leaves of one booth code are one region with the signed broader name
 *   ("Sağ elin parmakları"), so what the patient sees filled is what is sent.
 * - A leaf whose code is not offered falls back to the part's summary when that is offered ("Sağ el", "Sağ ayak",
 *   "Bütün baş", "Bütün karın"); else it is drawn but inert (greyed, not tappable).
 * - On the whole figure a part zooms into its view when that view has an offered region of its own, else it is
 *   picked at once as its summary when that is offered, else it is inert.
 */
import { BODYF, FOOTF, HANDF, ZOOM, atlas, boothOf, inView, type Atlas, type Face, type ViewKey } from "./atlas";
import type { Offer } from "./mapView";

export interface OfferedRegion {
  code: string;
  label: string;
  zone?: number | null;
}

const facesOf = (K: ViewKey): readonly Face[] => (/^hand/.test(K) ? HANDF : /^foot/.test(K) ? FOOTF : BODYF);

function summaryOf(leaf: string, group: string): string | null {
  if (/^(el|ayak)_(sag|sol)$/.test(group)) return group;
  if (group === "bas") return /^boyun_/.test(leaf) ? null : "bas_tum";
  if (group === "karin_g") return /^karin_/.test(leaf) ? "karin_tum" : null;
  return null;
}
const partSummary = (group: string): string | null => (/^(el|ayak)_(sag|sol)$/.test(group) ? group : group === "bas" ? "bas_tum" : group === "karin_g" ? "karin_tum" : null);

/** The codes that are only ever keys beside the map ("the whole head / abdomen / body"). */
export const WHOLE_KEYS = new Set(["bas_tum", "karin_tum", "tum_vucut"]);

export class MapOffer implements Offer {
  readonly A: Atlas;
  private readonly offered: Map<string, OfferedRegion>;
  private readonly fine: Map<string, string>;
  private readonly regionCache = new Map<string, string | null>();
  private readonly partCache = new Map<string, { zoom: ViewKey } | { pick: string } | null>();

  /** A pack's body-place question (bodymap/sites.ts): a leaf records as that question's option code instead. */
  private readonly rollup: ((leaf: string) => string | null) | undefined;

  constructor(regions: readonly OfferedRegion[], fine: readonly { code: string; label: string }[] = [], child = false, rollup?: (leaf: string) => string | null) {
    this.A = atlas(child);
    this.rollup = rollup;
    this.offered = new Map(regions.map((r) => [r.code, r]));
    this.fine = new Map(fine.map((f) => [f.code, f.label]));
  }

  /** The code a leaf records as: the question's option (rollup) or the booth code. */
  private rec(leaf: string): string {
    return this.rollup ? (this.rollup(leaf) ?? leaf) : boothOf(leaf);
  }
  has(code: string) {
    return this.offered.has(code);
  }
  region(leaf: string): string | null {
    if (this.regionCache.has(leaf)) return this.regionCache.get(leaf) ?? null;
    const b = this.rec(leaf);
    let r: string | null = null;
    if (this.rollup) r = b && this.offered.has(b) ? b : null;
    else if (this.offered.has(b)) r = b !== leaf && this.fine.has(leaf) ? leaf : b;
    else {
      const s = summaryOf(leaf, this.A.group[leaf] ?? "");
      r = s && this.offered.has(s) ? s : null;
    }
    this.regionCache.set(leaf, r);
    return r;
  }
  part(group: string): { zoom: ViewKey } | { pick: string } | null {
    if (this.partCache.has(group)) return this.partCache.get(group) ?? null;
    let out: { zoom: ViewKey } | { pick: string } | null = null;
    const K = ZOOM[group];
    if (K && this.rollup) {
      // a part all of whose places are one option ("Baş", "Sağ el"): picked at once, no zoom
      const codes = new Set<string>();
      for (const f of facesOf(K)) for (const l of this.A.leaves[f]) if (inView(K, l.code, l.g)) { const r = this.region(l.code); if (r) codes.add(r); }
      const only = codes.size === 1 ? [...codes][0] : undefined;
      out = codes.size > 1 ? { zoom: K } : only !== undefined ? { pick: only } : null;
    } else if (K) {
      const own = facesOf(K).some((f) => this.A.leaves[f].some((l) => inView(K, l.code, l.g) && this.offered.has(this.rec(l.code)) && l.code !== group));
      const sum = partSummary(group);
      if (own) out = { zoom: K };
      else if (sum && this.offered.has(sum)) out = { pick: sum };
    }
    this.partCache.set(group, out);
    return out;
  }
  /** Whether a view has anything to tap. */
  usable(K: ViewKey, f: Face): boolean {
    return this.A.leaves[f].some((l) => inView(K, l.code, l.g) && this.region(l.code));
  }
  /** The patient's name of a display code: the signed name, or the finer name once signed. */
  label(code: string): string {
    return this.fine.get(code) ?? this.offered.get(code)?.label ?? this.offered.get(boothOf(code))?.label ?? code;
  }
  isFine(code: string) {
    return this.fine.has(code);
  }
  /** The booth codes the display codes record as (each once, in order). */
  booth(codes: readonly string[]): string[] {
    return [...new Set(codes.map((c) => (this.offered.has(c) ? c : boothOf(c))))];
  }
  /** The display codes that stand for a booth code (a preset or a parent's list): its finer parts if they are shown. */
  displayOf(code: string): string[] {
    const out = new Set<string>();
    for (const f of [...BODYF, ...FOOTF, ...HANDF]) for (const l of this.A.leaves[f]) if (this.rec(l.code) === code && this.region(l.code)) out.add(this.region(l.code) as string);
    return out.size ? [...out] : [code];
  }
  /** Offered codes the drawing has no place for (or that mean a whole part): keys beside the map. */
  loose(): OfferedRegion[] {
    const reach = new Set<string>();
    for (const f of [...BODYF, ...FOOTF, ...HANDF])
      for (const l of this.A.leaves[f]) {
        const r = this.region(l.code);
        if (r) reach.add(boothOf(r));
      }
    for (const g of Object.keys(ZOOM)) {
      const p = this.part(g);
      if (p && "pick" in p) reach.add(p.pick);
    }
    return [...this.offered.values()].filter((r) => WHOLE_KEYS.has(r.code) || !reach.has(r.code));
  }
  zoneOf(code: string): number | null {
    return this.offered.get(boothOf(code))?.zone ?? null;
  }
  regions(): OfferedRegion[] {
    return [...this.offered.values()];
  }
}
