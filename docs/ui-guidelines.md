# UI guidelines: deliberate, human-designed interfaces

The owner's standing rule for every screen people use: the helpdesk app (`desk/`) and the
server-rendered portals and pages (`helpdesk/www/`, e.g. the content portal). Read it together
with [engineering-guardrails.md](engineering-guardrails.md), and with the TBO theme in
`desk/src/theme.css` and `AGENTS.md`.

Interfaces must be deliberate, intuitive, fast, accessible, responsive, consistent,
maintainable and visually distinctive. **They must never look like a generic AI-generated
dashboard.**

**Loop:** INSPECT → UNDERSTAND → REUSE → DESIGN → IMPLEMENT → TEST → AUDIT → CLEAN → VERIFY.
Never CREATE → DUPLICATE → PATCH → IGNORE → SHIP.

## 1. Understand before building

For each screen, decide:
- who uses it;
- their primary task and the most important action;
- what must be visible immediately and what is secondary;
- the worst mistake a user could make;
- what follows the primary action;
- what happens on network failure, with empty data, or without permission.

Then give the screen **one purpose, one clear hierarchy, and one dominant primary action**.
Not everything is important.

## 2. Inspect the product first

Before building, search for existing components, tokens, typography, spacing, icons, layouts,
composables and API patterns. Reuse first, extend second, create only for a real need. TBO
building blocks already exist; consolidate them rather than adding more:
- page headers (`LayoutHeader`);
- cards (`HomeCard`);
- stat tiles (`StatTile` in performance, the Overview tiles);
- empty and error states (`TaskyState`);
- badges (`TaskyBadge`);
- charts (`desk/src/pages/performance/chartTheme.ts`);
- settings pages (`SettingsLayoutBase`, `SettingsSection`, `SettingRow`, `SettingsList`; see
  [settings-ui.md](settings-ui.md)).

## 3. Zero duplication, zero dead code, zero needless dependencies

These follow [engineering-guardrails.md](engineering-guardrails.md). If several versions of
one concept exist, pick the canonical one and consolidate when it's safe.

## 4. Design system first

Use the TBO theme:
- **Colours:** v2 tokens `bg-surface-*`, `text-ink-*`, `border-outline-*`; `brand` (the TBO
  logo teal) for the one accent; `highlight` (the logo orange) only for the focus ring and
  the calendars' "today" ring; `success`, `warning`, `danger` and `info` (plus their soft variants) for
  meaning. Values and contrast are in §8.
- **Fonts:** Geist, and Geist Mono with `tabular-nums` for numbers.
- **Radii and icons:** the existing radii; Lucide icons.

Don't invent colours, font sizes, spacing values, radii or shadows. If a new token is truly
needed, add it to the theme, use it consistently, and say why.

## 5. Design all the states

Cover:
- default, hover, focus, active and disabled;
- loading, success and error;
- empty, offline, partial data and permission denied.

The happy path alone is not a finished UI.

## 6. Spacing and layout

- Use a 4px grid: 4, 8, 12, 16, 24, 32, 48.
- Spacing, size and position express importance; don't space every section the same.
- Labels go left and numbers go right. Align icons optically with their text, and group
  related information predictably.
- Avoid needless centring.

## 7. Typography

- Keep to the existing type scale, with readable body text.
- Use `tabular-nums` for statistics, money, counts and times.
- Never truncate a number. Long text may truncate only when the full value stays reachable.

## 8. Colour: one accent plus neutrals

- **Brand** is only for the primary action, the current selection and key interaction
  states.
- **Highlight** (the logo orange) is only a ring or marker: the keyboard `focus-visible`
  ring and the "today" ring on calendars (the Content board's date page, the Content week
  strip and the Work calendar). Never a fill, a button or text, so it can't be read as
  `warning` (brown text on cream).
- **Red** only for errors, destructive actions and overdue work. **Green** only for success
  and done.
- **Never colour alone:** always pair colour with an icon, text or shape. Keep contrast
  accessible.
- **Avoid:** purple-to-blue gradients, gradient text, decorative blobs, rainbow stat cards
  and colour used as decoration. (Pastel icon tiles on stat cards, per-stage pill colours
  and person colours are allowed by the Leads redesign exception below.)

### The TBO palette (2026-11-14: the Leads redesign)

The owner asked for the "Leads (all) — redesigned" mockup across the whole app, with the
mockup's colours winning over the earlier rules. So the brand moved from the logo teal
(`#3a748d`) to the mockup's deeper teal, the neutrals are the mockup's slate grays, and the
page sits on a light gray canvas with white cards. The tokens live in `desk/src/theme.css`
(mirrored in `helpdesk/templates/portal_base.html`).

| Token | Light | Dark |
| --- | --- | --- |
| `brand` | `#17657f` | `#6fb4cf` |
| `brand-hover` | `#125469` | `#8dc5da` |
| `brand-soft` / `brand-soft-border` | `#e6f2f5` / `#cfe5eb` | `#15303b` / `#1f4654` |
| `brand-ink` / `brand-ink-hover` (links, current menu item) | `#17657f` / `#0e4a5e` | `#a6d5e6` / `#c4e4ef` |
| `canvas` (page background) | `#f4f6f8` | `oklch(0.169 0.006 271)` |
| `surface-sidebar` (menu panel) | `#ffffff` | `oklch(0.205 0.008 275)` |
| rail | `#0f172a`, icons `#94a3b8` | unchanged |
| `ink-gray-9` / `-8` / `-7` / `-6` | `#0f172a` / `#1f2937` / `#3b4453` / `#5b6474` | unchanged |
| `outline-gray-1` / `-2` / `-3` | `#eef1f4` / `#e3e7ec` / `#d5dbe2` | unchanged |
| `info` / `success` / `warning` / `danger` | `#1e4fb8` / `#136b4a` / `#8a5300` / `#b42318` | unchanged |
| `violet` (proposal stage) | `#5b32b4` on `#f1eafe` | `#c4b0ff` on `#251d3d` |
| `hot` (lead score) | `#b4410a`, bar `#e8590c` | `#ffad7a`, bar `#f07a35` |
| `person-1` … `person-6` (avatars) | slate-teal, violet, rust, green, blue, slate | lighter tints |
| `highlight` (focus ring, today ring) | `#c8641a` | `#f59a4a` |

WCAG contrast (light): `brand` on white 6.55, `on-brand` on `brand` 6.55, `brand-ink` on
`brand-soft` 5.74, `ink-gray-6` on white 5.97 and on the canvas 5.51, `danger` on
`danger-soft` 5.76, `warning` on `warning-soft` 5.81, `success` on `success-soft` 5.75,
`info` on `info-soft` 6.39, `violet` on `violet-soft` 7.01, the person colours on their
soft fills 6.47–8.35, the rail icons 6.96. Every text pair passes 4.5:1; the highlight
ring passes 3:1 (3.97 on white, 3.66 on the canvas).

### The owner's exception: the Leads redesign everywhere (2026-11-14)

The owner asked for the mockup's look on every page and chose the mockup over the colour
rules above where the two disagreed. What that allows, and nothing beyond it:

- **Stat cards** (`StatTile`): the label top left, the icon on a soft 28 px square at the
  right (`iconTone` picks the tone, so a stat may carry a pastel tile), a 22 px bold value
  and a 12 px line under it.
- **Stage pills** (`stagePillClass` in `pages/leads/leads.ts`): one tone per stage, as the
  mockup draws them — blue new, amber contacted, green meetings and won, violet proposal,
  gray lost; a dot or icon and the stage's name always beside the colour.
- **People** (`PersonAvatar`): initials on one of six person colours, picked by a hash of
  the name so a person keeps theirs everywhere; leads and companies are neutral gray.
- **Page views** (`ViewTabs`): pills in one white strip, the current one filled near-black
  (`surface-gray-10`) with its count. Small in-card toggles stay frappe-ui `TabButtons`,
  now the mockup's segmented look (the checked option white on a light track).
- **Bulk selection**: a near-black bar across the table with outlined white buttons.

### The owner's exception: the sales targets pages (2026-11-22)

The owner sent mockups for Team targets, Your sales targets and Assign sales targets and asked
for the pages to match. What that allows, on those pages only:

- **The hero panel**: one dark summary panel at the top of Team targets and Your sales targets
  (`bg-hero`, white text, `text-hero-muted` for secondary lines; tokens in `theme.css`). On it,
  `hero-fill` (mint) draws the team average and *on track*, `hero-pace` (yellow) the tick for
  today's pace, `warm-fill` *behind*; each always with its count or words beside it. Contrast:
  white on `hero` 12.1, `hero-muted` 7.1, `hero-fill` 6.4 and `hero-pace` 8.1
  (light; higher in dark).
- **A colour per target kind** (`VALUE_TYPE_LOOK`): Amount green, Number blue, Percent violet,
  Text amber, as a card's 4 px top edge, its icon square and its pill. The pill always names
  the kind.
- **Standing colours in the team grid** (`STANDING_LOOK`): reached green, on pace blue, behind
  amber, nothing counted gray, each cell with the standing's icon and its words.


- **Type**: a compact scale (`desk/tailwind.config.js`): every frappe-ui size is about 1 px
  smaller than stock (`text-base` 13 px, `text-sm` 12.5 px, `text-xs` 11.5 px, `text-lg`
  15 px) with no added letter-spacing, the weighted variants included. Arbitrary sizes in
  templates stay at 12–14 px for body text.

- **Header**: `LayoutHeader` with `title` (22 px bold) and a one-sentence `subtitle`; its
  actions are `size="md"` buttons, refresh as an icon button first, the solid primary last.
  Pages with breadcrumbs keep the `left-header` slot.
- **Body**: `flex flex-col gap-4 px-4 pb-8 pt-4 md:px-8` on the canvas, full width. Reading
  and form pages (an article, a settings form, a single document) keep a max width.
- **Cards**: `rounded-xl border border-outline-gray-2 bg-surface-base`, `p-4` inside; a
  card's heading is `text-base font-semibold text-ink-gray-9`. `theme.css` gives every card
  a soft two-layer shadow (none in dark mode), and a card that is a link or button lifts
  1 px with a deeper shadow on hover.
- **Stat rows**: `grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4` of `StatTile`s
  (13 px label, a 28 px icon square, a 22 px figure).
- **Tables** sit in a card: filters in a `border-b px-4 py-4` bar (inputs `size="md"`,
  search first and widest), then the table — headings
  `h-11 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6`,
  rows `border-b border-outline-gray-1 hover:bg-surface-gray-1` at 56–64 px, cells `px-3`
  with `pl-4` at the edges — then a `border-t px-4 py-3.5` footer ("Showing 1–20 of 386"
  and Previous / Next). The row's main action is a 36 px `brand-soft` icon button; the
  rest sit in an ellipsis menu.
- **Lists that aren't tables**: a card with `divide-y divide-outline-gray-1` rows, `px-4
  py-3`.
- **Empty, error and loading** states sit inside the card they replace (`TaskyState`
  with `py-10`; skeletons in `bg-surface-gray-3`).
- **Fields** are white with a slate border and 10 px corners; focus is the brand border
  with a soft brand ring (`theme.css` restyles frappe-ui's subtle inputs). Secondary
  buttons are white and outlined.
- **Menu**: the dark 64 px rail, then the white panel — the workspace name, search, the
  groups under 11 px uppercase headings, 36 px rows (the current one `brand-soft`), counts
  as brand pills, and the "Needs your attention" card at the foot.

### The owner's exception: the HR dashboard (2026-12-18)

The owner sent a mockup of the HR dashboard (`Main.dc.html`) and asked for the HR module to
follow it. What that allows, on HR → HR dashboard, the HR step pages and an employee's page only:

- **The hero panel**: the dark `bg-hero` panel of the targets pages at the top of the HR
  dashboard, with `text-hero-muted` secondary lines, a white button for the monthly report
  and white-on-glass chips. A chip that waits on HR (leave to approve) is `warning-soft`
  with an icon. Three faint rings (12% white, behind the text, hidden on phones) are the
  mockup's decoration and the only decoration allowed.
- **An employee's page** (2026-12-30): the same `bg-hero` panel, without the rings, at the top of
  a saved Employee's record page, holding their photo, name and status, with a white **Send
  email** button and a white camera button on the photo.
- **A colour per phase** of the employee journey, from the `--cc-*` palette: Hire violet,
  Work cyan, Grow blue, Pay & exit green. It marks the phase pill, the step's number in the
  journey, each step card's top edge, icon square, step label and chart bars. The phase or
  step is always named beside the colour. Filled pills and numbers use `--cc-card` for their
  text: white on the deep light colours, navy on the neon dark ones.
- **The Leave calendar** (2026-12-30, a design the owner approved): a light hero panel
  (`hero-soft`) and a soft colour per leave type (`--leave-1…6`, each with `-soft`), on the
  leave's bar, filter and details, always beside the type's or person's name.
- Unchanged: brand teal for links (**Open**) and the current menu item, status colours only
  with their meaning (present green, on leave blue, half day amber), the highlight orange
  for focus.

### The owner's exception: the command center look, everywhere (2026-11-25)

The owner sent photos of a neon "command center" sales dashboard, had Sales → Team dashboard
built like it, then asked for **the same look across the whole app: neon on a near-black canvas
in the dark theme, and the same design light in the light theme**. The owner chose it over the
colour rules above where they disagree. What it allows, and nothing beyond it:

- **Surfaces** (`theme.css`): light, white cards on a cool `#eef2f7` canvas with `#e1e7ef`
  borders; dark, navy cards `#0c1324` on a `#060a14` canvas, `#0a1020` menu panel, navy grays
  (`surface-gray-1…5` `#111a2e`…`#33456a`) and borders (`outline-gray-1…4` `#141e33`…`#3a4b70`).
  Text on them: `ink-gray-5` 5.55 and `ink-gray-6` 7.77 on a dark card, `ink-gray-6` 5.31 on
  the light canvas.
- **The command center palette** (`--cc-*`): blue, violet, pink, red, orange, amber, green and
  cyan; neon in the dark theme (`#4f8dff`, `#a78bfa`, `#f472b6`, `#ff6b6b`, `#ff9f43`,
  `#fbbf24`, `#34d399`, `#22d3ee`, 5.8:1 or more on a dark card) and deep in the light one
  (`#1d4ed8`, `#6d28d9`, `#be185d`, `#c81e1e`, `#c2410c`, `#a16207`, `#047857`, `#0e7490`,
  4.9:1 or more on white).
- **The CEO report's departments** each keep one palette colour (`PARTS` in `ceoReport.ts`): their
  ring, their cards' top edge and the bars that mean nothing else. `on-hero` (theme.css) gives a
  hero panel the palette's dark-ground steps in both themes, so the rings read on it.
- **Every card has a colour**: each card (`rounded-xl border-outline-gray-2 bg-surface-base`)
  carries a 3 px top edge in one palette colour; cards side by side take turns through the
  palette (`nth-child` in `theme.css`), and a card whose colour means something sets its own
  `--accent`. In the dark theme the card glows softly in its colour. A card's own heading (an
  `h2` with `text-base font-semibold`) is small, bold and uppercase.
- **Number cards** (`StatTile`): the top edge and the icon square in the tile's colour, the
  label small uppercase, the figure in Geist Mono (glowing in the dark theme). A tile with a
  tone keeps its meaning in the palette: info blue, success green, danger red, warning amber,
  brand cyan, hot orange; a neutral tile takes its turn.
- **Sales → Team dashboard** goes furthest (`CcCard`, `CcStat`, `cc-pill` outlined pills,
  the leaderboard's orange column lines, the gauge and bars glowing in the dark theme).
- **Unchanged:** the brand teal stays the one colour of the primary action, links and the
  current menu item; status colours keep their meaning, always with an icon or words; the
  highlight orange stays the focus ring; still no gradients (a glow is one colour).

### Depth, over the command center's cards (2026-12-31)

The owner asked for the weight and texture of Frappe v16. Where this and the command center
look disagree, this wins:

- **Depth tokens** (`theme.css`): `--depth-card`, `--depth-card-hover`, `--depth-button`,
  `--depth-primary`, `--depth-pressed` and `--depth-field`. Cards are lit from above and rest on
  the canvas, buttons have a firm foot and give way when pressed, fields are cut in. Use the
  tokens; don't write a new shadow.
- **A plain card has no coloured edge.** Only a card that sets its own `--accent`, and the
  number cards (`StatTile`), carry the 3 px top edge and the dark theme's glow.
- **A card's own heading** is 15 px, semibold, in sentence case; no longer uppercase.
- **Surfaces:** the light canvas is `#e9eef4`, borders `#d6dee7` and `#c9d2dc`, so white cards
  stand out. `ink-gray-6` on the canvas is still over 4.5:1.
- **Type** is half a pixel larger: body 13.5 px, small 13 px, captions 12 px. Buttons are
  semibold.

### The paper look (2027-01-02)

The owner chose the look of univer.ai for the Helpdesk: warm paper, one clear blue, and the chosen
thing drawn like a chosen spreadsheet cell. It lives in **one file, `desk/src/paper.css`**, imported
after `theme.css`; where it and the sections above disagree, it wins.

**The old look stays** for whoever prefers it: **Switch to old look** in the profile menu, or Settings
→ Preferences → Old look. It is kept in that browser (`useLook.ts` sets `data-look="old"` on the
page), turns `paper.css` off and the `old-look:` classes on. Build new things for the paper look with
the tokens; they then follow the old look by themselves. Use `old-look:` only where a token can't.

| Token | Light | Dark |
| --- | --- | --- |
| `brand` / `brand-hover` | `#2457d6` / `#1b43a8` | `#7aa2ff` / `#9bb9ff` |
| `brand-soft` | `#e6edfb` | `#1b2747` |
| `canvas`, menu panel | `#f9f8f7` | `#0b0b12`, `#0f0f17` |
| rail (light in the light theme) | `#f3f2f0`, icons `#63626b` | `#0b0b12`, icons `#a3a1ae` |
| `ink-gray-9` / `-8` / `-7` / `-6` | `#16151c` / `#2a2931` / `#48474f` / `#63626b` | `#f9f8f7` / `#e6e4e0` / `#c6c5cd` / `#a3a1ae` |
| `outline-gray-1` / `-2` / `-3` | `#efedea` / `#e6e4e0` / `#d4d2cd` | `#1e1e29` / `#272733` / `#373745` |
| `human` on `human-soft` | `#8a5a12` on `#fdf0dc` | `#f2b867` on `#2e2413` |

- **The chosen cell** (`chosen-cell`, and the menu's `nav-pill`): the open menu item and the open
  chat have a thin blue outline with a small handle in the corner. Only for the one open thing.
- **Who has a chat**: an orange tag for a person, a blue one for the AI, a red outline for
  "Nobody yet", always with the name in words.
- **The sheet**: faint grid lines behind the page's title only, gone before the cards begin.
- **Cards are quiet**: one thin line, hardly a shadow, no coloured top edge and no glow. A card's
  colour stays on its icon, figures and bars. Buttons and fields are flatter than on 2026-12-31.
- **Unchanged**: Geist, the status colours' meanings, the `--cc-*` palette in charts, the chats in
  their channel's colours, and everything customers get outside the app (the web portal's own pages,
  mails, PDFs, slides and sheets), which keeps the TBO teal.

WCAG contrast: every text pair passes 4.5:1 in both themes (the lowest, `success` on
`success-soft`, is 4.68); the focus ring passes 3:1 (3.50 on white, 3.30 on the canvas).

### The owner's exception: soft status circles (2026-10-10)

The owner asked for the Scoreboard mockup's feel across the app, so a soft tinted circle
behind an icon is allowed **only where the colour carries meaning**. The reason: a status
read at a glance (done, overdue, time) helps people scan a row of numbers, while colour that
means nothing is noise. The mapping is fixed:

| Meaning | Tone |
| --- | --- |
| Done, completed, published | `success` |
| Overdue, risk, missed, failed | `danger` |
| Time, hours, dates coming up | `info` |
| On-time rate | `onTimeTone`: success at 95% and up, warning from 80%, danger below; a date, not an outcome, is `info` |

- `StatTile` draws the circle from `iconTone` (`TONE_CLASSES` in `tone.ts`). Without a
  meaning the circle stays neutral gray, never a pastel.
- **Brand fill** is for the current selection: the active segmented control option
  (frappe-ui `TabButtons`, themed in `theme.css`) and the selected rail area (`brand` fill,
  `on-brand` icon). The current panel item is tinted `brand-soft` with `brand-ink` text.
- **The sidebar rail** is dark in both themes with neutral icons; only the selected area is
  filled in `brand`. There are no tinted icon tiles; the old per-group tones are gone.
- **Champion gold** (`champion`, `champion-soft`, `champion-border`) is only for the
  Scoreboard's champion card (`ChampionCard`) and Team targets' Scoreboard leader
  (`ScoreboardLeader`, with the first rank's square), with a trophy: it marks an award, not
  a status.
- Everything else stays neutral: decorative and section
  icons, and tiles whose number isn't a status. Still no gradients, rainbow cards or
  decorative colour, and every tone keeps an icon or text next to it.

### The owner's exception: the Daily report is colourful (2026-10-26)

The owner asked for the Leads **Daily report** tab to be colourful, so its sections each
carry a tone, **on that screen only**. The reason: the report is read top to bottom by
sales managers, and a tone per section tells the parts apart at a glance. The mapping is
fixed and uses the existing tokens, never a new colour:

| Section | Tone |
| --- | --- |
| Daily call performance | `info` |
| Positive leads | `success` |
| New quotations | `warning` |
| New leads generated | `brand` |
| This week vs target | neutral frame; each ring is `success` at or above pace, `warning` behind it |

- Each section is a card with a 4 px left border in its tone, a soft tinted heading strip
  and a heading icon in the tone; the big figures stay `font-mono tabular-nums` in
  neutral ink (the team table tints its columns the same way).
- A target behind pace is `warning` with its words ("Behind by 4 meetings"), **never
  `danger`**: it isn't a failure to shame. Every tone has its icon or words beside it.
- No gradients, no tone outside the table above, and the rest of the app is unchanged.

### The owner's exception: chats in their channel's colours (2026-12-07)

The owner asked for a chat to look like its app when it opens (phase 39, the approved mockup): WhatsApp's beige
with green bubbles, Instagram's purple, Messenger's blue. **Only the chat view** (`desk/src/components/channel-chat/`
and the ticket page's `TicketChat.vue`): its messages, its header and its reply box. The page around it stays in
the TBO look.

- The colours sit in those files, light and dark, and each text colour passes 4.5:1 on its bubble (ticks and
  icons 3:1).
- Like the apps, not copies: no logos, no copied images. The one gradient is the ring around an Instagram
  contact's initials, as the approved mockup draws it.
- The channel is never told by colour alone: the tab and the header name it.

### The owner's exception: the business overview's charts are colourful (2026-11-13)

The owner asked for the CRM dashboards page to be colourful, so each figure carries a tone
**on its charts only**. The CRM dashboards were removed on 2026-11-17; the Business overview
(docs/companies.md) draws its charts with the same `DashboardChart` and keeps the rule. The
reason: the page is scanned for many figures at once, and a tone per kind of figure tells won
from lost from money still to win at a glance. The mapping is fixed, uses the existing tokens,
and lives in one place (`METRIC_LOOK` in `desk/src/pages/divisions/chartLook.ts`):

| Figure | Tone (chart card heading) | Chart series |
| --- | --- | --- |
| Leads, open projects | `brand` (as on the Daily report) | slot 0 (blue) |
| Won leads, sales value, completed | `success` | slot 2 (green) |
| Overdue tasks | `danger` | slot 1 (orange) |
| Quoted value, projects on hold | `warning` | slot 3 (amber) |
| Conversion rate | `info` | slot 4 (pink), always alone in its chart |

- A chart card is a section as on the Daily report: a 4 px left border, a soft heading strip
  and the heading icon in the tone of the chart's figure. Values stay neutral ink.
- **Series colours come from `chartTheme`'s validated palette, never the status tones:** the
  status tones failed the colour-vision checks as series (red beside green and amber). Each
  figure keeps its slot from chart to chart; two series whose slots don't pass together in
  both themes (orange with amber, green with pink) fall back to blue and orange. Bars carry
  their value at the end and lines their last figure, because the lighter slots sit below 3:1
  on white. A table's columns carry a dot of their figure's colour beside the name.
- The overview's stat tiles stay plain `StatTile`s with an icon tone only where it means
  something (leads brand, conversion info, sales value success).
- Every tone has its icon and words beside it. No gradients (a line's area wash is one flat
  colour), and the rest of the app is unchanged.

## 9. Components

Reusable, composable, predictable, accessible and responsive, without over-abstracting.
Reuse when repetition is real; abstract only when it improves clarity.

## 10. Forms

- **Labels:** visible and above the field, with useful help text. A placeholder is never
  the only label.
- **Validation and errors:** predictable validation. Errors say what happened and how to fix
  it, and are announced to screen readers.
- **Submit buttons:**
  - prevent double submits and show a loading state with a stable width;
  - recover after a failure;
  - use outcome labels: "Create task", "Save changes", "Delete project", not
    "Submit / Confirm / Yes".

## 11. Feedback and system status

- **Loading:** nothing for instant operations; skeletons when the layout is known; inline
  spinners for short waits; progress bars for long ones. No needless full-page spinners.
- **Optimistic UI:** only for low-risk changes. Never for money, irreversible or critical
  operations.
- **Errors:** every recoverable error offers a way forward: Retry, Fix, Undo, an alternative,
  or contacting support. No dead ends.

## 12. Empty states

- Tell apart first use, no results, filtered to zero, error, and offline.
- Say what's happening, why, and the one next step.

## 13. Navigation

- The sidebar is a rail (areas) plus a panel (that area's pages, grouped under small
  uppercase headings, sub-items as a tree with a guide line and dots). Neutral icons; brand
  only for the selected area and the current page (`aria-current`).
- The panel never collapses by itself: only its own button closes it, the choice is
  remembered per person, and it defaults to open. Below 1024px (a tablet) it defaults to
  folded to icons, since open it leaves the page too narrow; the person's own choice still
  wins. Expanded groups stay expanded. Only the mobile drawer closes after a page is picked.
- Keep every control reachable by keyboard with a visible `ring-highlight` focus ring,
  `aria-expanded` on folding items and `aria-current` on the current page.
- On mobile, primary destinations must stay reachable.
- The command palette must never be the only way to get somewhere.
- Keep meaningful state in the URL: tab, filters, search and page.
- **Back on every page** (owner's request, 2026-11-27): the app header starts with a Back
  arrow (`components/layouts/HeaderBack.vue`, in `AppHeader` and `MobileAppHeader`)
  whenever there is a previous page in the app (`history.state.back`; none when the page
  was opened directly or in a new tab). It is `router.back()`, so the page comes back as
  it was left: its filters from the URL, and its scroll. Pages scroll inside their own
  panel, which the router's scroll restore doesn't cover, so `router/scrollMemory.ts`
  keeps, per history entry (`history.state.position`), which tall box was scrolled (its
  path from `#app`) and how far, and on Back/Forward scrolls it there again, retrying for
  up to 4s while the page's data loads, until the person scrolls, clicks or types. A new
  page starts at the top. In memory only: after a reload, Back opens the page at the top.
  A page that draws its own Back (with a fallback for direct opens: `useGoBack`, or
  `useOwnBackButton` where its Back has its own logic, as on the proposal pages) hides the
  header's, so there is never two. Projects keeps `useScrollRestore` too, to put the
  place back again after its kept-alive refresh.

## 14. Tables and dense data

Built for scanning:
- right-aligned tabular numbers;
- sticky headers where useful;
- predictable row heights;
- visible sorting and selection;
- meaningful empty states.

On mobile, turn rows into cards or two-line rows that show the fields that matter. Don't
just shrink the table.

## 15. Destructive actions

- **Undo is better than a confirmation** where it's safe.
- **Irreversible actions:** add friction in proportion to the risk; name the action
  explicitly, and for the worst cases ask the user to type to confirm.
- **Placement:** never put a destructive action where the primary action usually sits.

## 16. Accessibility (non-negotiable)

- Full keyboard use, with visible `focus-visible` rings.
- Semantic HTML before ARIA, in a correct DOM order.
- Accessible names and screen-reader announcements.
- Accessible contrast and touch targets of at least 44px.
- Never remove an outline without an equivalent.

## 17. Responsive

- Design for mobile, tablet, desktop and large screens.
- Re-think navigation, hierarchy, tables, actions, forms and dialogs at each size; don't
  just scale down.
- Hover must never be required.
- No horizontal page scroll: use `min-w-0` on flex and grid children.

## 18. Dark mode

- Near-black backgrounds, surfaces that get lighter as they rise, readable text tiers,
  subtle borders, and adjusted brand colours.
- Never just invert. Check each component.

## 19. Motion

- Short, purposeful motion that explains cause and effect.
- Animate `transform` and `opacity`, not layout.
- Respect `prefers-reduced-motion`.
- Productivity screens should feel fast, not playful.

## 20. Human-designed feel

- Before building, settle the audience, the feeling (for TBO: calm, precise, professional)
  and a reference product (e.g. Linear, Height, Attio).
- Use real domain content: customers, tickets, tasks, SLA. Never Lorem ipsum, "John Doe" or
  invented statistics.
- Ask: "Could this screen belong to any product?" If yes, make more product-specific
  decisions.

## 21. Copy

Write like a person, and be specific. Avoid "Operation failed", "Invalid input", "An error
occurred" and "Supercharge your workflow". Every important message says what happened and
what to do next.

## 22. CSS engineering

- Use `min-width: 0` on flex and grid children, and deliberate overflow.
- Keep a defined z-index layering; no `z-index: 9999`.
- Use responsive containers and handle text wrapping.

## 23. Performance

Avoid:
- needless re-renders and requests;
- huge dependencies;
- oversized assets;
- layout thrashing;
- animating everything.

Virtualise only genuinely large lists, and prefer what the platform already provides.

## 24. Security in the UI

- Never expose secrets, tokens, private data or records the user may not see.
- Frontend permission checks are only for UX; the backend decides.

## 25. Severity when auditing

- **P0, blocks shipping:**
  - a broken primary flow, data loss or a security issue;
  - an inaccessible critical flow;
  - a broken build or a severe regression.
- **P1, should fix:**
  - a major UX or accessibility problem;
  - duplicate architecture or an unnecessary dependency;
  - a significant responsive bug.
- **P2, polish:** spacing, micro-interactions, copy, alignment.

## 26. Final report (PR description or agent report)

- **Changed:** what was implemented.
- **Reused:** components, patterns and tokens used.
- **Removed:** dead code, files, duplicate logic and dependencies.
- **Dependencies:** what was added, or "None."
- **Verification:** Build / Typecheck / Lint / Tests, each PASS or NOT RUN. Never PASS
  unless it was run.
- **Audit:** the remaining P0, P1 and P2 issues, or "No known P0/P1/P2 issues found."

**Goal:** beautiful, usable, accessible, responsive, fast, reusable, maintainable and
production-safe.
