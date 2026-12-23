# Admin panel redesign (owner decision 150): the "unslop" pass

Status: approved by the owner (decision 150). Implemented in order: tokens and shell, then İzleme, Bağlantılar and Sorular (`claude/admin-redesign`); Kayıtlar and the other lists, Ayarlar, SQL gezgini and the search palette follow once their open branches have landed (#327 monitoring, the lists branch, #324 SQL explorer, #319 search, #325 step verifiers).

The approved mockups (2x, 1280×800 and 1920×1080) and the HTML prototypes they were drawn from were reviewed outside the repository; the implementation's own screenshots are kept by `tests/static/redesign.spec.ts` (`ONVIZIT_REDESIGN_SHOTS`).

Credit: rules and token values adapted from [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (@heydamir), CC BY 4.0. The same credit line is in the header comments of `apps/ops-web/src/app/tokens.css` and `apps/ops-web/src/app/redesign.css`.

---

## 1. Sources

**UI unslop:** [heydamir/unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky, CC BY 4.0. I read `skills/unslop/SKILL.md`, `references/signs.md` and `references/tokens.md` as reference data. The repo was not cloned into ours. Any code taken from it must keep the credit line: "unslop by Damir Sokolovsky (@heydamir), CC BY 4.0".

**Writing unslop (for copy only):** [theclaymethod/unslop](https://github.com/theclaymethod/unslop) is a different project with the same name. It covers prose. Related projects: [hardikpandya/stop-slop](https://github.com/hardikpandya/stop-slop) and [petergyang/no-ai-slop](https://github.com/petergyang/no-ai-slop). The copy rules in 2.4 come from heydamir's Copy pass, so none of these is needed for this work.

**Owner's design language: liquid glass and squircles.** The sources are `apps/patient-web/src/stage/Glass.tsx`, `src/app/chat-glass.css`, the `Tick` mark in `src/stage/icons.tsx`, and the `--r-squircle-*`, `--squircle-shape: superellipse(1.6)` and `--glass-*` tokens in `packages/ui`. This is a deliberate brand choice and is not treated as slop. Where unslop warns about glassmorphism, this pass applies the intent of that warning without removing glass:
- Glass is used only on floating layers.
- Text on glass sits on a solid plate or meets AA contrast.
- Glass is never used as decoration on data.

## 2. Rules adopted

### Direction (unslop's five lines)
- **Product:** the hospital's own control room for the pre-visit kiosk. Operators, content authors and clinical approvers use it to watch visits and connections and to keep signed clinical questions and media in order.
- **Character:** exact, calm, accountable. It is a night-shift tool that people read for hours, and every action is audited.
- **World:** a nurse-station monitor and a lab instrument panel. Surfaces are neutral graphite. Colour comes only from the brand blue and from clinical status.
- **Moments:** (1) the main Ziyaretler chart, with a brand-blue line and yesterday as a dashed neutral line; (2) each endpoint's 24-hour availability strip on Bağlantılar.
- **Signature:** a live status dot followed by a mono timestamp (for example `● 11:58`), used wherever something has a state. Clinical "kırmızı" gets its own small red square so it is never confused with a technical error dot.

### Concrete rules for this panel
1. **No colour wash on the page.** Remove the lavender and indigo radial `--wash` in `packages/ui/components.css:157` from the admin shell. The patient booth keeps its gradient canvas. Admin pages use a flat `#f6f6f7`.
2. **One neutral ramp and three text roles:** `#18181b` (primary), `#50505a` (secondary), `#6b6b74` (muted, AA on white). Hairlines are 8% ink and stronger hairlines 15%.
3. **One accent:** the brand blue `#0062d6`, the same blue as the booth and the Önvizit mark. Use it for the primary action, the active nav icon, selection and the leading chart series. Use indigo nowhere in admin. Today it is the default chart and nav colour.
4. **Semantic colours carry meaning only and are toned down:** ok `#1f9d4c`, error `#d92d2d`, warning `#b45309`. Status is shown as a 7px dot plus a word, never as a filled pill.
5. **Type:** keep Manrope, which is the brand face. Use weights 400, 500 and 600 only. Today the panel uses 650, 700 and 800, with a weight-800 30px `ov-kpi__value` and a 44px `ops-bignum`.
   - Hierarchy comes from size and colour.
   - Page titles are 24/32 at weight 500.
   - Card titles are 14/20 at weight 600.
   - Body text is 14/20, table cells 13/20, meta 12/16.
   - Figures, IDs, durations and timestamps use a mono with tabular figures. The mockups use JetBrains Mono. For the build, self-host an OFL mono or keep `--ops-mono`.
6. **Sentence case everywhere.** Drop `text-transform: uppercase` and tracking from `.ops-sidebar` group labels (İZLEME, KLİNİK İÇERİK), stat labels (ZİYARET, KIRMIZI), the filter bar label and the "SORULAR / ICD KODLARI" groups in the search results.
7. **Squircle radii, scaled for a dense tool:** controls 10, cards 16, floating layers 22, chips 6. All use `corner-shape: superellipse(1.6)` behind `@supports`, as the booth does. Nest the radii: a plate inside a 22px glass drawer with 8px padding gets 14. No element becomes a pill, except the notification count.
8. **Glass only on floating layers:**
   - the top bar (white at 72%, `blur(24px) saturate(190%)`, `--glass-highlight`);
   - drawers, dialogs, menus, popovers, chart tooltips and the search palette (white at 80% plus `--elev-3`).
   - Data inside glass sits on solid white plates.
   - Cards, tables, forms and the sidebar are solid.
   - Keep the existing reduced-transparency and forced-colours fallbacks.
9. **Density:**
   - Controls are 32 tall: buttons, fields, segmented controls and nav rows.
   - Table rows are 40, with 2–4px gaps between nav rows.
   - Today's buttons and fields are 44px and segment items are pill-shaped.
   - The route matrix checks overlap and the 44px hit area only for controls drawn under 24px, so 32px controls pass. Add a `::after` hit extension only where a control is smaller than 24px, such as an icon-only close button inside a table.
10. **Spacing on a 4px grid:** page padding 24/32, card padding 20, 16 between cards, 4 between a label and its control, 12 inside toolbars.
11. **Stat cards are numbers:** a label, a figure and a change that says what it compares to ("dünden 9 fazla", "dün %11,2", "hedef 800 ms"). The four stats share one strip with hairlines between them, not four floating cards. If the API has no previous period, show the window instead ("son 24 sa"). Do not invent a delta.
12. **Chart hierarchy:**
    - One main chart, at least two thirds wide and about 300 tall.
    - Next to it goes a list, not a second chart of the same size.
    - Secondary data is shown as ranked lists with thin bars or one stacked bar.
    - Remove the 5-colour spaghetti line chart in "Model gecikmesi" and the equal-thirds grid of charts.
    - Each chart gets one accent. Other series use neutral steps.
    - Axis labels are mono, muted, 11px, drawn in HTML so they don't scale with the SVG.
13. **Copy** (heydamir's Copy pass plus theclaymethod's prose rules):
    - Subtitles are one line, stating facts. The current two- and three-line paragraphs under each h1 become one line, and the rest moves to a quiet footnote.
    - No trailing periods on labels.
    - Changes name their comparison.
    - Placeholders are short ("Ara", not "Soru metni, etiket ya da kimlik" in a 200px box).
    - The top bar shows `yonetici-a` and "5 rol" instead of the full list of roles truncated with an ellipsis.
14. **Icons:** one line set at 16px with a 1.5 stroke (lucide-shaped, as now), coloured by text role. The active item is coloured by the accent. No icons in card titles: the current "Bölümler" and "Dahiliye" headings in Sorular carry tinted icons.
15. **Motion:**
    - Remove `.ov-kpi--link:hover { transform: translateY(-2px) }` and the spring easing.
    - Use one curve, `cubic-bezier(0.22,1,0.36,1)`, at 120–180ms for hover, 160–220ms for menus and 300ms for drawers.
16. **Brand:** replace the gear-in-blue-tile logo with the real Önvizit mark (`Tick` in `icons.tsx`, squircle + bubble + check) and the word "Önvizit". "Yönetim" goes in muted text.

## 3. Mobbin references

All are web, shipped products. 

| Page type | Reference | What to borrow |
|---|---|---|
| Monitoring dashboard | [Cloudflare Workers metrics](https://mobbin.com/screens/c7df115b-d9fc-4882-90a1-6399623e1fe8) | A row of compact stats over one wide chart. A table beside the chart, not another chart. A range selector at the top right. |
| | [Render metrics](https://mobbin.com/screens/ee664fb8-04ae-45af-8adc-f980b20698eb) | An event timeline next to the chart, with mono times and status glyphs. Became "Son olaylar". |
| | [Neon monitoring](https://mobbin.com/screens/6df35477-9553-4412-9858-1a40b6e760c6) | Sub-tabs under the title, a compact segmented time range and a quiet Refresh button. |
| Connection / integration status | [Sana connected integrations](https://mobbin.com/screens/43ad922f-1e98-42ae-ba6d-1462bfb7144f) | A plain table with a "Connection status" column of text, not pills. |
| | [WRITER connectors](https://mobbin.com/screens/90180e84-8a4b-4261-a740-c867c7310dbf) | A dot plus a word for status ("Error"), and a status filter next to search. |
| | [Apollo integrations](https://mobbin.com/screens/4d8f6c81-5562-4a49-ae10-49f830806ee7) | Grouped "Connected (3) / Available" sections with counts, and settings sub-navigation in the sidebar. |
| Long tables with filters and a drawer | [Mercury transactions](https://mobbin.com/screens/2a9877cf-2b59-42c1-b143-ae4ee6e27841) | Filter chips in one row, a quiet summary above the table, and a right drawer that keeps the table visible. |
| | [Navattic visitors](https://mobbin.com/screens/1ef8248f-ac5c-4c7b-b44c-e7db3f8d9ed3) | An applied-filter chip row with "Clear", and a key/value drawer. |
| | [Customer.io data index](https://mobbin.com/screens/e76ab859-650f-45e2-9008-e5acb6ccbf2b) | Tabs inside the drawer (Usage / Activity) and a sticky footer with the drawer's actions. |
| Settings with sub-nav | [Sentry integrations](https://mobbin.com/screens/783e512c-5ec6-4e67-b218-34d29583e3e5) | A grouped settings nav (Account / Organization / Developer) and one dense list per page. |
| | Apollo (above) | Sub-nav rows at 28–32px with a search above them. This replaces the 54px Ayarlar group cards with counts underneath. |
| Audit log | [Tines audit logs](https://mobbin.com/screens/60467b81-87b3-4b89-a154-f808ac0c5fec) | Time, member, operation, source, status and error as plain columns, with search at the top right. |
| | [Snowflake query history](https://mobbin.com/screens/ad4cad64-a7ce-44d9-8be6-ffe9ceb1619f) | Filter pills with values ("User ALEXSMITH ×"), a duration bar in a column, Success/Failed chips. |
| | [Gumloop activity](https://mobbin.com/screens/56b76a1c-1083-4220-a4a1-2c340e80fe23) | A 24-hour success/error bar strip above the log, the same idea as our availability strip. |
| SQL console | [Supabase SQL editor](https://mobbin.com/screens/61b54fd0-2ff2-41b0-8719-1dad0937ca7a) | Saved queries in a left list, editor over results, and a results bar with Results / Explain / Export and the source on the right. |
| | [Databricks SQL editor](https://mobbin.com/screens/a64f13a8-5d70-4993-a297-4919a08d7290) | The run button with a row-limit indicator, and a footer with "4 s 890 ms · 10 rows returned". |
| | [Braintrust SQL sandbox](https://mobbin.com/screens/4a64336f-c580-410e-a8e6-c65c4b5ab4b1) | A minimal single-pane editor, with row count, size and time in the results header. |
| Global search / command palette | [Devin](https://mobbin.com/screens/e37a4e69-9a61-4f36-803d-edbd89c1229d) | Results as breadcrumb paths (Settings › Review › …) and a keycap footer (↑↓ Navigate, esc Close, ↵ Open). |
| | [Supabase](https://mobbin.com/screens/9b4725f5-e038-4fc7-98ad-64a59f74b4d7) | Group labels in sentence case with a shortcut keycap on each row. |
| | [Causal](https://mobbin.com/screens/f8956875-eefe-4d10-9499-1325950e40c2) | Create / General / Navigation groups, an icon column and a ↵ hint on the focused row. |

## 4. Audit (design critique)

**Overall impression.** The panel is accessible and honest about privacy. Copy, audit notes and AA tokens are all good. It looks generated for four reasons:
- a lavender radial wash behind everything;
- indigo as the default data colour;
- uppercase tracked overlines;
- every control at 44px with pill-shaped segment containers, so even simple lists are low-density stacks of large white cards.

The biggest opportunity is density and hierarchy. At 1280×800 the Sorular table starts below the fold, and the Bağlantılar table wraps every date and duration onto two lines.

### Usability
| Finding | Severity | Recommendation |
|---|---|---|
| Sorular: six full-width action buttons stack above the table and push it below the fold | 🔴 Critical | Keep the selection actions in a selection bar. Move bulk and department-wide actions into a "Toplu işlem" menu (glass popover). |
| Bağlantılar: dates and "38 ms / 240 ms" wrap onto two lines; four columns compete | 🟡 Moderate | Use `nowrap` and mono tabular figures. Merge p50/p95 into one right-aligned column with the unit in the header. Show times as `11:58` and put the day in the drawer. |
| Kayıtlar: five filters as full-width stacked fields at 44px, so the list sits below the fold | 🟡 Moderate | Use one filter row of 32px chips and selects (Mercury/Snowflake). The date range becomes one control. |
| Search palette: six filter selects take half the dialog before any result shows | 🟡 Moderate | Put filters behind a "Süzgeç" chip row under the field. Results come first, with breadcrumb paths and a keycap footer (Devin). |
| Header: the full role list is truncated ("Kayıt görün…") | 🟢 Minor | Move the account to the sidebar footer as "yonetici-a / 5 rol", with the roles in a menu. |
| İzleme: the native `<select>` for auto-refresh is unstyled next to the custom controls | 🟢 Minor | Use the same 32px field-select style. |

### Visual hierarchy
- **What draws the eye first:** the lavender glow and the indigo filled area chart. It should be the four figures and the trend line.
- **Reading flow:** title, then a three-line paragraph, then a range bar, then four cards, then three equal charts. Nothing leads, because every chart is the same size and weight.
- **Emphasis:** weight-800 figures, uppercase labels and weight-650/700 card titles all shout at the same level. Hierarchy should come from size and colour at weights 400–600.

### Consistency
| Element | Issue | Recommendation |
|---|---|---|
| Radius | 10 / 16 / 24 / 999 mixed. Segment controls are pills inside pills. | Squircle scale 6 / 10 / 16 / 22 with nested radii |
| Colour | Indigo for charts and nav, blue for buttons, lavender wash | Brand blue only. Neutrals for everything else. |
| Type weights | 450, 500, 600, 650, 700, 800 | 400 / 500 / 600 |
| Elevation | Glass rim and shadow on solid cards; hover lift on KPIs | Solid cards with a hairline. Glass and elevation only on floating layers. |
| Status | Filled pills ("● Çalışıyor" on green), orange "Uygulanma" pills | A dot and a word. Notes like "Uygulanma: yeniden başlatmada" become quiet muted text. |

### Accessibility
- **Colour contrast:** keep the AA token checks. New muted text `#6b6b74` on white is about 5.3:1. Error ink `#b91c1c` on white is about 6.5:1. Glass layers keep a ≥72% white fill, and their data sits on solid plates.
- **Targets:** 32px controls pass the route matrix (only controls under 24px need the 44px extension). Keep the 2px focus ring with a 2px gap.
- **Readability:** body text drops from 15 to 14 and tables to 13. Line height is 20 and no text is under 11px.

### What works well
- Privacy notes are accurate and specific ("hasta bilgisi yok, 90 gün saklanır").
- Tables have real headers and "Tablo olarak göster" exists for every chart.
- The nav groups are sensible, with counts and a TEST mark.
- AA-checked tokens are already the single source of colour.

## 5. Tokens (proposed `apps/ops-web/src/app/tokens.css`, admin only)

```
--bg #f6f6f7  --card #fff  --raised #f2f2f4  --side #f0f0f2
--line rgba(23,23,26,.08)  --line-strong rgba(23,23,26,.15)
--t1 #18181b  --t2 #50505a  --t3 #6b6b74
--accent #0062d6 (= --c-blue)  --accent-wash rgba(0,98,214,.07)
--ok #1f9d4c  --bad #d92d2d / ink #b91c1c  --warn #b45309
--r-chip 6  --r-ctl 10  --r-card 16  --r-float 22   corner-shape: var(--squircle-shape)
--h-ctl 32  --row 40  --nav-row 32  --topbar 52  --sidebar 240
type: title 500 24/32 · h2 600 14/20 · body 400 14/20 · cell 400 13/20 · meta 400 12/16 · figure 500 28/36 tnum
glass: fill rgba(255,255,255,.72–.80) + blur(24px) saturate(190%) + --glass-highlight + --elev-3 (floating only)
motion: cubic-bezier(.22,1,.36,1); 150ms hover, 200ms menus, 300ms drawers
```

## 6. Changes per page

### Shell (every page)
- **Sidebar:** 240px wide on a solid `#f0f0f2`, rows 32px tall with 2px gaps. Group labels are sentence-case 12px muted text, 16 above and 4 below.
  - The active row is a white squircle with a hairline and an accent-coloured icon.
  - Counts are mono and right-aligned. A failing connection shows its count in red.
  - The account sits in the footer.
  - Replace the gear tile with the Önvizit mark.
- **Top bar:** 52px of glass. Breadcrumb, then search ("Ara" with a `/` keycap), the bell with its count and a TR/EN text toggle. Drop the "Çıkış" button; sign-out moves into the account menu.
- **Page header:** h1 at 24/500 with a one-line muted subtitle. Tools sit on the right, aligned to the subtitle's baseline.
- **Remove:** the background wash, the KPI hover lift and all uppercase tracking.

### İzleme · Gösterge paneli (mockup)
1. The range control becomes one compact segmented control (1 sa / 24 sa / 7 gün / 30 gün / Özel), followed by "Yenileme: kapalı" as a field-select and an icon refresh button.
2. The four KPIs go into one stat strip, each with a comparison line. "Kırmızı" gets the red square and "son 11:42 · Kardiyoloji".
3. The main chart, Ziyaretler, spans two thirds of the width:
   - today as a brand-blue line with a faint fill, yesterday as a dashed neutral line;
   - a glass tooltip;
   - a legend and the "Tablo" link in the card header.
4. The right third holds "Uç noktalar" (a dot, the name and p95 in mono) and "Son olaylar", a timeline drawn from the notifications and telemetry that already exist.
5. The second row has three different kinds of block:
   - "Model gecikmesi" as a ranked list with thin bars, the slowest task in the accent;
   - "Hata oranları" as a ranked list, with errors in red;
   - "Tamamlama" as one stacked bar with two counts.
6. Cevap→sonraki soru, Kırmızı over time and the media queue move below the fold as the same small blocks, or into Hizmet hedefleri.

### Bağlantılar (mockup)
1. The tabs (Uç noktalar 6 · Çağrı ayrıntıları · Sertifikalar 1) become an underline style under the header. Today they are a pill segmented control in a card.
2. The card header reads "6 uç nokta  ● 5 çalışıyor  ● 1 hata", with a "Tüm hizmetler" filter.
3. The table, with 40px rows:
   - Columns: Uç nokta, Kimlik (mono `api/appointments`, hidden under 1400px), Durum (dot and word), **Son 24 saat** (48 ticks: green, amber or red), p50 / p95 ms, Hata 1 sa, Çağrı 24 sa, Son hata (mono `503 · 11:58` in red) and a chevron.
   - The per-row "Ayrıntılar" buttons go. The whole row opens the drawer.
4. The drawer is glass, 460px wide, and pushes the table rather than covering it. It contains:
   - a key/value plate;
   - a 15-minute bar strip with errors in red;
   - the last 4 calls, in mono;
   - a "Tüm çağrılar" button that opens the Çağrı ayrıntıları tab, filtered to this endpoint.
5. The privacy note moves to one muted footnote under the card.

### Sorular (mockup)
1. The department list is a dense list of 32px rows, with the name and a mono count. The selection is accent-washed. A "Bölüm ara" field sits on top. The card-title icons go.
2. The card header reads "Dahiliye · 146 soru · paket 9f3c1a2", with the language select on the right. Media status is one muted line with an "Ayarlar" link.
3. **Toolbar:** a search field, then counted filter segments (Tümü 146 / Taslak bekleyen 6 / Sesi eski 25 / Videosu yok 0), then "Sütunlar" and "Toplu işlem ▾". Below 1400px the search wraps onto its own line.
4. **Selection bar:** when rows are checked, an accent-washed bar shows "2 seçili · Sesi yenile · Videoyu yenile · Seçimi kaldır". This replaces the always-visible, mostly disabled buttons.
5. **"Toplu işlem" glass menu:**
   - Seçilen: Sesi yenile, Videoyu yenile;
   - Dahiliye: Eski sesleri yenile 25, Eksikleri tamamla 0, Daha yüksek kalitede yeniden üret;
   - Tüm bölümler: Daha yüksek kalitede yeniden üret 2.184.
   - Show the counts so the cost is visible before clicking.
6. **Table, with 40px rows:**
   - Columns: checkbox, Kimlik (mono), Soru (truncated, with a "■ Kırmızı" mark), Bölüm, Tür, Ses (Hazır / Eski / Yok as a dot and word), Video, Taslak, Dil and a chevron to the editor.
   - Below 1400px, Tür, Video and Dil hide.
   - The footer is a "1–25 / 146" pager.
7. "Bu tabloda ara", "Sütun süzgeçleri" and "Kayıtlı süzgeçler / Süzgeci kaydet" fold into the toolbar: the search field and Sütunlar, with saved filters as a menu item.

### Kayıtlar, Görüşme izleri, Satır bildirimleri, Test hastaları, Bölüm formları
- Use the same list pattern as Sorular: a filter chip row (date range, Bölüm, Kırmızı, Durum), a 40px table, row click opening a glass drawer, and a pager.
- The audit notice becomes one muted line with an info glyph, not a boxed banner.
- References: Mercury, Navattic, Snowflake.

### Ayarlar
- **Left sub-nav:** 32px rows with the group name and a mono count on the right. Today each row is two lines in a 54px card.
- **Right:** one dense list per group. Each setting row has three parts:
  - the name;
  - the key (mono, muted) and a one-line description;
  - the control.
- "Yeniden başlatmada uygulanır" settings are a sub-group with a quiet heading and a muted "yeniden başlatmada" tag. Drop the orange-tinted box with orange pills.
- Settings search sits at the top of the sub-nav (Sentry/Apollo).

### SQL gezgini
- Use the full width with three columns:
  - Görünümler: a 240px tree with mono names and the masked count as muted mono text, not a grey pill;
  - the editor;
  - Kayıtlı / Geçmiş, collapsible into a right panel.
- The SELECT tags become a hover action icon.
- The editor gets a toolbar (Çalıştır, primary, with a ⌘↵ keycap). Results use a header bar ("6 satır · 14 ms · Kopyala · CSV · JSON") with mono cells (Supabase/Databricks).
- The HTTP warning stays as one thin bar under the top bar (it is a real warning), coloured amber, with no box shadow.

### Search palette (⌘K or /)
- A glass dialog, 640px wide, with the field at the top.
- The filters (Tür, Bölüm, tarih, Kırmızı, Tamamlanma) collapse into a chip row that is empty until used.
- Results are grouped by sentence-case labels with counts ("Sorular 1", "ICD kodları 3"). Rows are 36px, each with a path breadcrumb ("Kardiyoloji › Göğüs ağrısı").
- A keycap footer reads ↑↓ Gez · ↵ Aç · esc Kapat.
- The privacy line ("ad ya da T.C. ile asla…") stays as one muted line under the field.

## 7. Top 8 changes
1. Drop the lavender wash and indigo. Use flat neutral graphite surfaces with brand blue `#0062d6` as the single accent.
2. Restrict glass to floating layers (top bar, drawers, menus, tooltips, palette). Data surfaces are solid. Use squircle radii 6 / 10 / 16 / 22 with `superellipse(1.6)`.
3. Go to density: 32px controls, 32px nav rows and 40px table rows. Replace pill segment controls with compact squircle segments.
4. Type at weights 400–600 only, sentence case everywhere, 24/500 titles, mono tabular figures for times, IDs, ms and counts.
5. İzleme: one stat strip with comparisons, then one main chart (today against yesterday) beside an endpoints and events list, then ranked lists instead of equal chart cards and spaghetti lines.
6. Bağlantılar: a nowrap mono table with a 24-hour availability strip per endpoint, and a row click that opens a glass drawer pushing the table aside.
7. Sorular and the other lists: a selection bar plus a "Toplu işlem" glass menu with counts, replacing the six stacked buttons. One filter toolbar, then the table above the fold.
8. Shell: the Önvizit mark replaces the gear tile, the account moves to the sidebar footer, search sits in the glass top bar, and the account menu replaces "Çıkış". Remove the hover lift and spring motion.

## 8. Implementation notes
- Ship the tokens first: `tokens.css` and the ops-only overrides of the `--wash` and `ov-*` weights. Then do the shell, then one page per PR. Re-run the route matrix (`tests/static/routes.spec.ts`) and axe at 360 / 768 / 1280 / 1920 after each step.
- Keep the booth untouched. Override the shared `ov-*` component weights and radii only under `.ops-app` / `.onp-app`.
- Prototype data is plausible but partly invented: the comparisons, events, department counts beyond those shown and the package hash. The build must use API values and omit a comparison when the API has none.
- Credit: any copied unslop text or values keep "unslop by Damir Sokolovsky (@heydamir), CC BY 4.0".
