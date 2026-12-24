/**
 * Pack revision 41 (owner decision 214): what the children page records. Each count is its own answer of its
 * item. The coordinator's conservative reading (2026-12-23; decision 214 does not cover it): "Tamam" with every
 * counter still at 0 after "Evet" records the counts as not answered ("unknown"), never "has children, 0
 * daughters, 0 sons"; "has children: yes" stands. No new wording.
 */
export type PageAnswer = number | "unknown";

export function pageAnswers(counts: Record<string, number>): Record<string, PageAnswer> {
  const values = Object.values(counts);
  const none = values.length > 0 && values.every((n) => n === 0);
  return Object.fromEntries(Object.entries(counts).map(([item, n]) => [item, none ? "unknown" : n]));
}
