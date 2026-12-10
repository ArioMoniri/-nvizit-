import { deltaTone, describeDelta, fmtDeltaPoints, type DeltaMeaning } from "../format";
import { cx } from "../internal/cx";

export type DeltaProps = {
  value: number;
  meaning: DeltaMeaning;
  unit?: string;
  digits?: number;
  /** Comparison period, e.g. "geçen haftaya göre". */
  suffix?: string;
  className?: string;
};

/** Signed delta (`▲ 3 puan`) coloured by meaning, with a spoken description. */
export function Delta({ value, meaning, unit = "puan", digits, suffix, className }: DeltaProps) {
  const tone = deltaTone(value, meaning);
  return (
    <span className={cx("ov-delta", className)} data-tone={tone}>
      <span aria-hidden="true">{fmtDeltaPoints(value, { unit, digits })}</span>
      <span className="ov-sr-only">
        {describeDelta(value, { unit, digits })}
        {tone === "good" ? ", olumlu" : tone === "bad" ? ", olumsuz" : ""}
      </span>
      {suffix ? <span className="ov-delta__suffix"> {suffix}</span> : null}
    </span>
  );
}
