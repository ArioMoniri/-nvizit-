# @onvizit/ui

Design system for the three Önvizit apps (booth, clinician, ops): tokens, React 19 components, visx charts and
tr-TR formatting. Turkish-first, WCAG 2.2 AA, reduced-motion aware. Contract: `docs/contracts/ui.md`.

## Use in a Next.js 16 app

```jsonc
// package.json
"dependencies": { "@onvizit/ui": "workspace:*" }
```
```ts
// next.config.ts
const nextConfig = { transpilePackages: ["@onvizit/ui"] };
export default nextConfig;
```
```tsx
// app/layout.tsx
import "@onvizit/ui/tokens.css"; // fonts (self-hosted Manrope), tokens, component + chart styles
export default function RootLayout({ children }) {
  return (
    <html lang="tr" data-module="ops"> {/* patient | clinician | ops sets --accent + header wash */}
      <body>{children}</body>
    </html>
  );
}
```
```tsx
import { PageHeader, KpiCard, StatusBadge, SourceFooter } from "@onvizit/ui";
import { AnomalyBand } from "@onvizit/ui/charts";
import { fmtPercent, fmtClinical, fmtDeltaPoints } from "@onvizit/ui/format";
```

Theme: `data-theme="light" | "dark"` on `<html>`, or leave unset to follow the OS. `data-motion="reduce"` forces reduced
motion. Interactive components carry `"use client"`; `format` and `tokens` are server-safe.

## Rules baked in

- Colour roles: blue action, green ok, orange waiting, **red alarm only**, indigo platform, teal info, pink hospital,
  brown archive. Each has `-fg`, `-bg`, `-on`. Only pairings listed in `contrastPairs` (src/tokens.ts) are allowed;
  `tests/contrast.test.ts` fails below 4.5:1 (text) / 3:1 (UI).
- `StatusBadge` always renders icon + label. Deltas are coloured by meaning (`deltaTone`), never by direction.
- Every chart takes `ariaLabel`, has a table toggle, renders `EmptyState` on empty data; time charts take `now`.
- Targets ≥ 44 px (booth answers 72 px), visible focus rings, full keyboard support.
- Motion: see [MOTION.md](./MOTION.md).

## Scripts

| | |
|---|---|
| `pnpm typecheck` | `tsc --noEmit` |
| `pnpm test` | vitest + Testing Library + axe-core (zero violations), contrast and formatting tests |
| `pnpm build` | tsup → `dist/` (ESM + d.ts + CSS + fonts), for CI/Storybook consumers |
| `pnpm storybook` / `pnpm build-storybook` | Storybook 9 (react-vite), theme + module toolbar |
| `pnpm test:visual` | Playwright screenshots of every story, light + dark, against `storybook-static` (`--trace off`) |
| `pnpm test:visual:update` | rewrite baselines in `tests/visual/__screenshots__` |

Stories marked `no-visual` (live animations) are skipped by visual tests. Fixtures live in `tests/fixtures` and are
never imported from `src/` components.
