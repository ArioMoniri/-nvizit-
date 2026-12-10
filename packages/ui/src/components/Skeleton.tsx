import { cx } from "../internal/cx";

export type SkeletonProps = {
  variant?: "text" | "card" | "kpi" | "chart" | "row";
  /** Number of text lines (variant `text`) or rows (variant `row`). */
  lines?: number;
  /** Announced to assistive tech; defaults to "Yükleniyor". */
  label?: string;
  className?: string;
};

/** Shape-matched placeholder while data loads. Shimmer stops under reduced motion. */
export function Skeleton({ variant = "text", lines = 3, label = "Yükleniyor", className }: SkeletonProps) {
  const count = variant === "text" || variant === "row" ? Math.max(1, lines) : 1;
  return (
    <div className={cx("ov-skeleton", `ov-skeleton--${variant}`, className)} role="status" aria-live="polite" aria-busy="true">
      <span className="ov-sr-only">{label}</span>
      {variant === "kpi" ? (
        <>
          <span className="ov-skeleton__bar" style={{ width: "40%" }} />
          <span className="ov-skeleton__bar ov-skeleton__bar--xl" style={{ width: "60%" }} />
          <span className="ov-skeleton__bar" style={{ width: "80%" }} />
        </>
      ) : variant === "chart" ? (
        <span className="ov-skeleton__block" />
      ) : variant === "card" ? (
        <>
          <span className="ov-skeleton__bar" style={{ width: "35%" }} />
          <span className="ov-skeleton__bar ov-skeleton__bar--lg" style={{ width: "70%" }} />
          <span className="ov-skeleton__block ov-skeleton__block--sm" />
        </>
      ) : (
        Array.from({ length: count }, (_, i) => (
          <span key={i} className="ov-skeleton__bar" style={{ width: i === count - 1 && count > 1 ? "62%" : "100%" }} />
        ))
      )}
    </div>
  );
}
