/**
 * The body map's geometry helpers (pure numbers, no DOM): smooth curves, Bézier outlines, affine maps and the
 * region atlas's trees of curved cuts. Ported from the approved standalone prototype (owner decision 135).
 */

/** A point; a third value 1 marks a sharp corner of an outline. */
export type Pt = [number, number] | [number, number, number];
export type XY = [number, number];
/** An affine map [a b c d e f]: X = a x + c y + e, Y = b x + d y + f. */
export type Mat = [number, number, number, number, number, number];
/** The extent a cut is sampled over and the frame its two half-planes are drawn in. */
export interface Frame {
  X0: number;
  X1: number;
  Y0: number;
  Y1: number;
  sx0: number;
  sx1: number;
  sy0: number;
  sy1: number;
  st: number;
  ov: number;
}
export interface Leaf {
  t?: undefined;
  /** The atlas code (finer than the booth's for the hand and the foot; see ROLLUP). */
  code: string;
  /** The part of the figure it belongs to (what the whole figure zooms into). */
  g: string;
}
export interface Cut {
  t: "y" | "x";
  f: (k: number) => number;
  a: Node;
  b: Node;
}
export interface Placed {
  t: "m";
  M: Mat;
  I: Mat;
  fr: Frame;
  zone: "top" | "bot";
  a: Node;
}
export type Node = Leaf | Cut | Placed;

export const at = <T>(a: readonly T[], i: number): T => a[i] as T;

/** A smooth function through [[k, v], …] (cubic Hermite, Catmull-Rom tangents); flat beyond the ends. */
export function curve(pts: readonly XY[]): (k: number) => number {
  const n = pts.length;
  const m = pts.map((_, i) => {
    const a = at(pts, Math.max(0, i - 1));
    const b = at(pts, Math.min(n - 1, i + 1));
    return (b[1] - a[1]) / (b[0] - a[0]);
  });
  const first = at(pts, 0);
  const last = at(pts, n - 1);
  return (k) => {
    if (k <= first[0]) return first[1];
    if (k >= last[0]) return last[1];
    let i = 0;
    while (k > at(pts, i + 1)[0]) i++;
    const p = at(pts, i);
    const q = at(pts, i + 1);
    const h = q[0] - p[0];
    const t = (k - p[0]) / h;
    const t2 = t * t;
    const t3 = t2 * t;
    return (2 * t3 - 3 * t2 + 1) * p[1] + (t3 - 2 * t2 + t) * h * at(m, i) + (-2 * t3 + 3 * t2) * q[1] + (t3 - t2) * h * at(m, i + 1);
  };
}

/** The points, then their mirror about x = cx (those left of it, in reverse order). */
export const sym = (pts: readonly XY[], cx: number): XY[] => pts.concat(pts.filter((p) => p[0] < cx).reverse().map(([x, y]) => [2 * cx - x, y] as XY));
export const mir = <P extends Pt>(pts: readonly P[], cx = 300): P[] => pts.map((p) => (p.length > 2 ? [2 * cx - p[0], p[1], p[2]] : [2 * cx - p[0], p[1]]) as P);
/** a: above y = f(x), b: below. */
export const Yn = (pts: readonly XY[], a: Node, b: Node): Cut => ({ t: "y", f: curve([...pts].sort((p, q) => p[0] - q[0])), a, b });
/** a: left of x = f(y), b: right. */
export const Xn = (pts: readonly XY[], a: Node, b: Node): Cut => ({ t: "x", f: curve(pts.map(([x, y]) => [y, x] as XY).sort((p, q) => p[0] - q[0])), a, b });
export const X3 = (pts: readonly XY[], cx: number, l: Node, m: Node, r: Node): Cut => Xn(pts, l, Xn(mir(pts, cx), m, r));
export const leaf = (code: string, g: string): Leaf => ({ code, g });

export const mul = (A: Mat, B: Mat): Mat => [A[0] * B[0] + A[2] * B[1], A[1] * B[0] + A[3] * B[1], A[0] * B[2] + A[2] * B[3], A[1] * B[2] + A[3] * B[3], A[0] * B[4] + A[2] * B[5] + A[4], A[1] * B[4] + A[3] * B[5] + A[5]];
export const inv = (M: Mat): Mat => {
  const [a, b, c, d, e, f] = M;
  const k = a * d - b * c;
  return [d / k, -b / k, -c / k, a / k, (c * f - d * e) / k, (b * e - a * f) / k];
};
export const ap = (M: Mat, x: number, y: number): XY => [M[0] * x + M[2] * y + M[4], M[1] * x + M[3] * y + M[5]];
export const MIRM: Mat = [-1, 0, 0, 1, 600, 0];
export const mnode = (M: Mat, fr: Frame, zone: "top" | "bot", a: Node): Placed => ({ t: "m", M, I: inv(M), fr, zone, a });
export const ssf = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
export const rad = (d: number) => (d * Math.PI) / 180;

/** The leaf a point falls in. */
export function classify(root: Node, x: number, y: number): Leaf {
  let node: Node = root;
  for (;;) {
    if (node.t === "y") node = y < node.f(x) ? node.a : node.b;
    else if (node.t === "x") node = x < node.f(y) ? node.a : node.b;
    else if (node.t === "m") {
      [x, y] = ap(node.I, x, y);
      node = node.a;
    } else return node as Leaf;
  }
}

/** Whether the point's way down the tree passes the cut `target` (a cut bounds only its own cell). */
export function reaches(root: Node, x: number, y: number, target: Node): boolean {
  let node: Node = root;
  for (;;) {
    if (node === target) return true;
    if (node.t === "y") node = y < node.f(x) ? node.a : node.b;
    else if (node.t === "x") node = x < node.f(y) ? node.a : node.b;
    else if (node.t === "m") {
      [x, y] = ap(node.I, x, y);
      node = node.a;
    } else return false;
  }
}

const tanAt = (P: readonly Pt[], i: number, closed: boolean): XY => {
  const n = P.length;
  const p = at(P, i);
  if (p[2]) return [0, 0];
  if (!closed && (i === 0 || i === n - 1)) return [0, 0];
  const a = at(P, (i - 1 + n) % n);
  const b = at(P, (i + 1) % n);
  return [(b[0] - a[0]) / 6, (b[1] - a[1]) / 6];
};

/** Catmull-Rom → cubic Bézier path data. */
export function smoothPath(P: readonly Pt[], closed: boolean): string {
  const n = P.length;
  const f = (v: number) => v.toFixed(2);
  const p0 = at(P, 0);
  let d = `M${f(p0[0])} ${f(p0[1])}`;
  for (let i = 0; i < (closed ? n : n - 1); i++) {
    const p = at(P, i);
    const q = at(P, (i + 1) % n);
    const t0 = tanAt(P, i, closed);
    const t1 = tanAt(P, (i + 1) % n, closed);
    d += `C${f(p[0] + t0[0])} ${f(p[1] + t0[1])} ${f(q[0] - t1[0])} ${f(q[1] - t1[1])} ${f(q[0])} ${f(q[1])}`;
  }
  return closed ? d + "Z" : d;
}

/** Points along the same closed Bézier outline, about `step` apart. */
export function outlineSamples(P: readonly Pt[], step: number): XY[] {
  const n = P.length;
  const out: XY[] = [];
  for (let i = 0; i < n; i++) {
    const p = at(P, i);
    const q = at(P, (i + 1) % n);
    const t0 = tanAt(P, i, true);
    const t1 = tanAt(P, (i + 1) % n, true);
    const c1 = [p[0] + t0[0], p[1] + t0[1]] as XY;
    const c2 = [q[0] - t1[0], q[1] - t1[1]] as XY;
    const L = Math.hypot(q[0] - p[0], q[1] - p[1]) + 1e-9;
    const k = Math.max(1, Math.ceil(L / step));
    for (let j = 0; j < k; j++) {
      const t = j / k;
      const u = 1 - t;
      out.push([u * u * u * p[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t * t * t * q[0], u * u * u * p[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t * t * t * q[1]]);
    }
  }
  return out;
}

/** Ramer–Douglas–Peucker: fewer points, the same curve (within eps). */
export function rdp<P extends XY | number[]>(P: readonly P[], eps: number): P[] {
  if (P.length < 3) return [...P];
  const a = at(P, 0);
  const b = at(P, P.length - 1);
  const ax = a[0] as number;
  const ay = a[1] as number;
  const dx = (b[0] as number) - ax;
  const dy = (b[1] as number) - ay;
  const L = Math.hypot(dx, dy) || 1e-9;
  let i0 = 0;
  let dm = 0;
  for (let i = 1; i < P.length - 1; i++) {
    const p = at(P, i);
    const d = Math.abs(((p[0] as number) - ax) * dy - ((p[1] as number) - ay) * dx) / L;
    if (d > dm) {
      dm = d;
      i0 = i;
    }
  }
  return dm <= eps ? [a, b] : rdp(P.slice(0, i0 + 1), eps).slice(0, -1).concat(rdp(P.slice(i0), eps));
}

export const closeHalf = (half: readonly Pt[], cx: number): Pt[] => half.concat(half.slice(1, -1).reverse().map((p) => (p.length > 2 ? [2 * cx - p[0], p[1], p[2]] : [2 * cx - p[0], p[1]]) as Pt));

/**
 * Point in a polygon, fast: the polygon's crossings per horizontal row (`dy` apart), so a query is one row and
 * a binary search. Exact to dy/2 vertically, which is well under a screen pixel at every zoom.
 */
export class Scan {
  private readonly rows: Float64Array[] = [];
  private readonly y0: number;
  constructor(
    polys: readonly (readonly XY[])[],
    private readonly dy = 0.125,
  ) {
    let lo = Infinity;
    let hi = -Infinity;
    for (const P of polys)
      for (const p of P) {
        lo = Math.min(lo, p[1]);
        hi = Math.max(hi, p[1]);
      }
    this.y0 = lo;
    const n = Math.max(1, Math.ceil((hi - lo) / dy) + 1);
    const acc: number[][] = Array.from({ length: n }, () => []);
    for (const P of polys)
      for (let i = 0; i < P.length; i++) {
        const a = at(P, i);
        const b = at(P, (i + 1) % P.length);
        if (a[1] === b[1]) continue;
        const [p, q] = a[1] < b[1] ? [a, b] : [b, a];
        for (let r = Math.ceil((p[1] - lo) / dy - 0.5); r <= Math.floor((q[1] - lo) / dy - 0.5); r++) {
          const y = lo + (r + 0.5) * dy;
          if (y < p[1] || y >= q[1] || r < 0 || r >= n) continue;
          at(acc, r).push(p[0] + ((y - p[1]) / (q[1] - p[1])) * (q[0] - p[0]));
        }
      }
    this.rows = acc.map((xs) => Float64Array.from(xs.sort((u, v) => u - v)));
  }
  inside(x: number, y: number): boolean {
    const r = Math.floor((y - this.y0) / this.dy);
    const xs = this.rows[r];
    if (!xs) return false;
    let lo = 0;
    let hi = xs.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if ((xs[mid] as number) < x) lo = mid + 1;
      else hi = mid;
    }
    return lo % 2 === 1;
  }
}
