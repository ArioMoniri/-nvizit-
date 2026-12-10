/** A check that draws itself (ring, then stroke). Static under reduced motion. Decorative. */
export function CheckDraw({ size = 28, tone = "green" }: { size?: number; tone?: "green" | "accent" }) {
  return (
    <svg className={`pw-check pw-check--${tone}`} width={size} height={size} viewBox="0 0 52 52" aria-hidden="true" focusable="false">
      <circle className="pw-check__bg" cx="26" cy="26" r="24" />
      <circle className="pw-check__ring" cx="26" cy="26" r="23" fill="none" strokeWidth="3" pathLength={1} />
      <path className="pw-check__tick" d="M15 27l7 7 15-16" fill="none" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" pathLength={1} />
    </svg>
  );
}
