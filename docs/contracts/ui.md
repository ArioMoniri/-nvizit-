# UI contract (`@onvizit/ui`)

The design-system owner implements these exports. App owners code against these names. If an app needs something missing, add it locally in the app under `src/components/` and note it in the PR; the design-system owner promotes it later.

## Tokens (`@onvizit/ui/tokens.css`, also `tokens` JS object)

CSS variables, light and dark (`[data-theme="dark"]` and `prefers-color-scheme`):

- Colour roles: `--c-blue` (action), `--c-green` (ok/done), `--c-orange` (waiting/warning), `--c-red` (alarm, RED only), `--c-indigo` (platform), `--c-teal` (info), `--c-pink` (hospital module accent), `--c-brown` (archive). Each has `-fg` (text on canvas), `-bg` (tint), `-on` (text on solid). All pairings WCAG 2.2 AA.
- Neutrals: `--c-canvas`, `--c-surface`, `--c-surface-glass`, `--c-hairline`, `--c-text`, `--c-text-2`, `--c-text-3`.
- Radii: `--r-card: 22px`, `--r-pill: 999px`, `--r-control: 14px`.
- Shadows: `--shadow-card`, `--shadow-float`.
- Type: `--font-sans: "Manrope"`; scale `--t-title` (36px/800, tracking -0.02em), `--t-card` (17px/700), `--t-body` (16px/500), `--t-meta` (13px/600). Tabular numerals on every figure.
- Motion: `--ease-out: cubic-bezier(.2,.8,.2,1)`, `--ease-spring`, `--dur-1: 120ms`, `--dur-2: 220ms`, `--dur-3: 420ms`. All motion disabled under `prefers-reduced-motion`.
- Module accents: `--accent` set per app (`patient` = blue, `clinician` = pink, `ops` = indigo).

## Components (`@onvizit/ui`)

`Card` (squircle, hairline, soft shadow; `variant="focal"`), `PageHeader` (meta line, title, segmented range, one primary button, gradient wash), `GlassNav` (floating pill: context switcher, tabs, ⌘K search, notifications, avatar), `SegmentedControl`, `Button` (`primary|secondary|ghost|danger`, min 44 px), `KpiCard` (label, value, context, sparkline, href), `FocalCard` (sentence headline with `<Highlight>`; KPI trio; chart slot), `EventFeed`, `CompareTable` (inline bars, signed delta in points, `meaning="good-up|good-down"`), `SourceFooter` (source + last updated; required on every data page), `Skeleton`, `InlineError` (reason + retry), `EmptyState` (what appears here, what produces it), `StatusBadge` (icon + label + colour; never colour alone), `Drawer`, `CommandPalette`, `Toast`, `ProgressHonest` (monotone), `AnswerButton` (large booth button), `VoiceOrb` (live audio level visual), `Typewriter` (streams words as they arrive), `ChatBubble`, `SignaturePad`, `Checkbox`, `TextField`, `NumberUnitField` (`useGrouping:false`, number + unit in a nowrap span), `ModeSwitch` (Sesli ⇄ Yazılı).

Formatting helpers (`@onvizit/ui/format`): `fmtPercent` (`%82`), `fmtTime` (`14:20`), `fmtDate` (`9 Aralık 2026`), `fmtClinical(n, unit)`, `fmtDeltaPoints` (`▲ 3 puan`), `fmtRelativeAge`.

## Charts (`@onvizit/ui/charts`, built on visx)

`AnomalyBand`, `ForecastBand`, `StackedArea`, `HeatMap`, `Histogram` (with p50/p95/p99 lines), `Timeline` (Gantt-style), `Sparkline`, `Funnel`. Each has `ariaLabel`, a `table` fallback toggle, a `now` marker prop, and renders `EmptyState` on empty data.
