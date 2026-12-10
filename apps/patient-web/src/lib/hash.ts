/** Short, readable document code from a sha256 hex: first 8 hex chars as `ABCD-1234`. */
export function shortHash(hash: string): string {
  const h = hash.replace(/^sha256:/i, "").replace(/[^a-f0-9]/gi, "").slice(0, 8).toUpperCase();
  return h.length === 8 ? `${h.slice(0, 4)}-${h.slice(4)}` : h;
}
