"use client";
import { ChartFrame, numTick, type ChartBaseProps } from "./ChartFrame";
import { fmtPercent } from "../format";
import type { ColorRole } from "../tokens";

export type FunnelStep = { label: string; value: number };

export type FunnelProps = ChartBaseProps & {
  steps: ReadonlyArray<FunnelStep>;
  role?: ColorRole;
};

/** Ordered drop-off: horizontal bars with step-to-step conversion written out (not implied by colour). */
export function Funnel({ steps, role = "blue", ...base }: FunnelProps) {
  const first = steps[0]?.value ?? 0;
  const rowH = 44;
  const h = base.height ?? Math.max(100, steps.length * rowH + 8);
  return (
    <ChartFrame
      {...base}
      height={h}
      isEmpty={steps.length === 0 || first <= 0}
      table={() => ({
        columns: ["Adım", "Sayı", "Önceki adıma göre", "Başlangıca göre"],
        rows: steps.map((s, i) => [
          s.label,
          numTick(s.value),
          i === 0 ? "—" : fmtPercent(steps[i - 1]!.value > 0 ? s.value / steps[i - 1]!.value : 0),
          fmtPercent(first > 0 ? s.value / first : 0),
        ]),
      })}
    >
      {(width) => {
        const labelW = Math.min(180, width * 0.32);
        const barMax = Math.max(10, width - labelW - 120);
        return (
          <g className="ov-funnel">
            {steps.map((s, i) => {
              const y = i * rowH + 4;
              const w = Math.max(2, (s.value / first) * barMax);
              const conv = i === 0 ? null : steps[i - 1]!.value > 0 ? s.value / steps[i - 1]!.value : 0;
              return (
                <g key={s.label}>
                  <text x={0} y={y + rowH / 2 - 4} dominantBaseline="middle" className="ov-funnel__label">
                    {s.label}
                  </text>
                  <rect x={labelW} y={y + 6} width={w} height={rowH - 20} rx={8} style={{ fill: `var(--c-${role})`, fillOpacity: 1 - i * (0.5 / Math.max(1, steps.length - 1)) }} />
                  <text x={labelW + w + 8} y={y + rowH / 2 - 4} dominantBaseline="middle" className="ov-funnel__value">
                    {numTick(s.value)}
                    {conv !== null ? ` · ${fmtPercent(conv)}` : ""}
                  </text>
                </g>
              );
            })}
          </g>
        );
      }}
    </ChartFrame>
  );
}
