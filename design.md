# Zero Magic — design system

The contract for the board UI. **Rule of record, kept as law: use only what is
in this file. New UI that needs a value not listed here must add the token to
`:root` **and** `[data-theme="dark"]` in `frontend/styles.css` first — in the
same commit — and only then use it.** No inline styles, no one-off hex, no
framework, no build step (ADR-001's dependency-free vanilla SPA). Every surface,
border, shadow, radius and state consumes a CSS custom property; layout spacing
and directional borders use **CSS Logical Properties** (`padding-inline`,
`margin-inline-start`, `border-inline-start`, `inset-inline-end`, logical
`border-radius` shorthands) so LTR ⇄ RTL flips as a whole with no visual
regressions.

Everything below is read from `frontend/styles.css` as it ships; if code and
this document disagree, the code is the bug or the document is stale — fix
whichever, in the PR that touches the other.

> **Palette decision of record — superseded 1 Dec 2026.** The mentor's 25 Nov
> "hybrid" (warm-paper neutrals + indigo accent) is **replaced** by this token
> contract: a deep anchored midnight-navy sidebar over an airy cool-ice canvas,
> a **petrol-teal** primary, a **warm-amber** attention/hero accent, and a
> curated pastel surface+ink pair system for stages, badges, tiles and avatars.
> Amber keeps the *human-must-act* semantics the old `--attention` carried; it
> is still never a generic button fill. `brand-primary` is now the primary
> button/accent fill.

## Tokens

### Color — Light (default, `:root`)

| Token | Value | Meaning |
|---|---|---|
| `--bg-sidebar` | `#192434` | Deep midnight navy-slate nav anchor |
| `--bg-sidebar-top` | `#133C4B` | Top-of-rail gradient stop (profile header) |
| `--bg-sidebar-hover` | `rgba(255,255,255,.08)` | Rail row hover |
| `--text-sidebar` | `#CBD5E1` | Muted cool silver nav text |
| `--text-sidebar-muted` | `#7C8DA3` | Nav headings / counts |
| `--text-sidebar-strong` | `#FFFFFF` | Hover/active text on the dark rail |
| `--border-sidebar` | `rgba(255,255,255,.08)` | Rail dividers |
| `--bg-canvas` | `#EEF3F6` | Cool-ice workspace background (white cards pop without heavy borders) |
| `--bg-surface` | `#FFFFFF` | Primary bento card surface |
| `--bg-surface-subtle` | `#F7F9FB` | Nested surface, input fill, empty striping |
| `--bg-surface-hover` | `#F1F5F9` | Hover fill |
| `--border-subtle` | `rgba(25,36,52,.07)` | Hairlines, card borders |
| `--border-default` | `rgba(25,36,52,.13)` | Control borders, dividers |
| `--border-strong` | `rgba(25,36,52,.22)` | Hover/pressed borders |
| `--border-focus` | `#1B5E72` | Focus outline color |
| `--ring-focus` | `0 0 0 3px rgba(27,94,114,.18)` | Focus ring shadow |
| `--text-primary` | `#141C2B` | Primary ink |
| `--text-secondary` | `#526075` | Secondary text |
| `--text-muted` | `#8592A6` | Meta / counts / empty states |
| `--brand-primary` | `#164E63` | Deep petrol teal — primary buttons, active accents, links |
| `--brand-primary-hover` | `#113D4E` | Primary hover |
| `--brand-on-primary` | `#FFFFFF` | Text on brand fills |
| `--brand-soft` | `#E4EEF1` | Brand tint: hover fills, selected chips, avatar ground |
| `--brand-ink` | `#12414F` | Text on brand-soft fills |
| `--accent-amber` | `#F4B854` | Hero highlight / due-soon (human must act) |
| `--accent-coral` | `#E66A6A` | Overdue, destructive, error |
| `--accent-mint` | `#2FA684` | Done / completed / valid |
| `--backdrop` | `rgba(20,28,43,.50)` | Modal scrim behind native `<dialog>` (dark: `rgba(3,6,12,.62)`) |

### Pastel surface & ink PAIRS (stages, badges, icon tiles, avatars)

| Family | bg | border | ink | Used for |
|---|---|---|---|---|
| Slate | `#EDF1F5` | `#D7E0E9` | `#3B4A5E` | Spec |
| Sky | `#E5F2FF` | `#C5E1FF` | `#1E5A99` | Ready |
| Butter | `#FFF3D6` | `#F8DF9F` | `#8C5A08` | Building · attention |
| Lavender | `#F1EAFF` | `#DDD0FF` | `#5B3AA6` | Checks |
| Blush | `#FFE8EE` | `#FACBD8` | `#9E3454` | Validation / editorial accent |
| Mint | `#E2F7F0` | `#BCEAD9` | `#176B52` | Done |
| Coral | `#FFE9E9` | `#FACACA` | `#A82929` | Blocked / overdue |

Each family is exposed as `--{family}-bg / -border / -ink`; the reusable
`.badge-{slate,sky,butter,lav,blush,mint,coral,amber}` classes consume them.

### Stage identity

Each funnel stage owns one hue, surfaced in the column top bar (`--stage-bar`),
the header dot (`.stage-dot`) and the card's inline-start accent stripe. The
`.board-column[data-stage="…"]` rules map `--stage-*` to the family triples.

| Stage | `data-stage` | Bar | Family |
|---|---|---|---|
| Spec | `Spec` | `#94A3B8` | Slate |
| Ready | `Ready` | `#3B82F6` | Sky |
| Building | `Building` | `#F59E0B` | Butter |
| Checks | `Checks` | `#A855F7` | Lavender |
| Validation | `Validation` | `#EC4899` | Blush |
| Done | `Done` | `#14B8A6` | Mint |

### Project palette

Eight named pairs (`--project-{name}-bg` + `--project-{name}-ink`) set through
`.project-{indigo,blue,teal,green,amber,orange,pink,purple}`; the label's
leading dot uses `currentColor`. The same eight tint avatars via
`.avatar-{palette}` and swatches via `.swatch-{palette}` (`.swatch-none` = panel
ground + muted ring). There is no free color picker.

### Color — Dark (`[data-theme="dark"]`, mirrored for `prefers-color-scheme: dark`)

A layered 4-step warm-charcoal/midnight elevation ladder so the rail, canvas,
cards and inner controls stay clearly separated — never flat black-on-black:

| Step | Token | Value |
|---|---|---|
| 0 · rail anchor | `--bg-sidebar` / `--bg-sidebar-top` | `#111621` / `#131A28` |
| 1 · canvas | `--bg-canvas` | `#161B26` |
| 2 · card surface | `--bg-surface` | `#1E2534` |
| 3 · inner/nested | `--bg-surface-subtle` / `--bg-surface-hover` | `#262F42` / `#2C3650` |

Text: `--text-primary #F3F5F9`, `--text-secondary #A6B1C4`, `--text-muted #6F7C93`.
Borders: `--border-subtle rgba(255,255,255,.06)`, `--border-default rgba(255,255,255,.12)`.

**`--brand-primary #EAE4D7` (warm cream) with `--brand-on-primary #141820`.**
CRITICAL RULE: whenever a light/cream background is applied to a button, active
pill or toggle knob in dark mode, the fill and its `color: var(--brand-on-primary)`
are set together so text is never invisible — components get both from the
tokens, they never hand-pick them.

Dark pastel badges use **14% alpha tint backgrounds, 28% alpha borders and
high-luminance pastel inks** (`#C7D2FE`, `#BFDBFE`, `#FDE68A`, `#DDD6FE`,
`#FBCFE8`, `#A7F3D0`, `#FECACA`) so badges stay soft yet pass WCAG AA. The dark
token block is written twice on purpose (media query + `[data-theme]`); the
legacy aliases `--bg/--panel/--ink/--muted/--line/--accent/--accent-soft/
--accent-contrast/--attention/--attention-ink/--error/--rail-*` are late-bound
`var()` references declared once in `:root`, so they re-resolve under dark
automatically.

### Type

| Token | Stack | Use |
|---|---|---|
| `--font-ui` | `'Plus Jakarta Sans','Inter',system-ui,sans-serif` | Latin UI + display; base 14px/1.55 |
| `--font-fa` | `'Vazirmatn','IRANSansX',system-ui,sans-serif` | Applied on `[dir="rtl"]` |
| `--mono` | `ui-monospace,'Cascadia Code',Consolas` | Card refs (`#46`), counts, ids, dates |

`.mono-num { font-variant-numeric: tabular-nums }` for KPI figures, column
counts, card refs and timestamps. Webfonts are **not** fetched from a CDN
(no-CDN law, ADR-001): the stacks declare the intended faces and fall back to
`system-ui`; adding a face means vendoring the file under `frontend/vendor` in
the same PR.

Scale: page display title `28px / 700 / -.025em`; section eyebrow `11px / 700 /
+.09em / uppercase` (`.eyebrow`); card header `16px / 650`; body `14px / 1.55`;
meta/helper `12px / 1.45`. Display headings keep the editorial trailing period
("The board.", "A new card.") with bold weight.

### Space, radius, elevation

- Spacing scale `--space-1…8` = 4/8/12/16/20/24/32. Gaps and margins snap here,
  applied through logical properties.
- Radius: `--radius-xl` 24 (outer shells, modals, drawers), `--radius-lg` 18
  (bento cards, Kanban columns, KPI cards), `--radius-md` 12 (task cards, inputs,
  dropdowns, icon tiles), `--radius-sm` 8 (compact tags, buttons), `--radius-pill`
  9999 (search, status badges, segmented controls, avatars).
- Shadow: `--shadow-card` (resting bento), `--shadow-float` (modals, drawers,
  toasts, popovers), plus `--shadow-sm` for hairline chips. Dark values are
  deeper and warmer-neutral than light.
- Motion: `--ease cubic-bezier(.22,1,.36,1)`, `--t-fast 180ms`. Card hover is a
  `translateY(-2px)` + shadow lift; buttons/drawers/tabs transition background,
  border-color, box-shadow, transform, opacity only. `prefers-reduced-motion:
  reduce` disables transitions, animations and transforms outright.

## References — `ui ux/`

The six mentor images (kept untracked in `ui ux/`) remain the composition
source; **their palette is now superseded by the tokens above.**

| File | Adopted as |
|---|---|
| `b452fe0d…` "LeaseFlow" | Dashboard composition (KPI strip → stage row → human-queue card with count badge → right rail); attention-yellow semantics now carried by `--accent-amber`/Butter |
| `b685c85d…` "intelly" | Sidebar nav grouping (WORKSPACE/TOOLS), segmented-control habit |
| `2a22f6e5…` component kit | State dictionary for inputs/buttons/empty/elevation — **its margin hex labels are AI-garbled; never copy those strings** |
| `ffc5c5c5…` warm bento | Card rhythm: pill headers on panels, quote-mark motif |
| `104df59c…` pastel folders | Pastet surface set seeds the stage/badge/avatar pairs |
| `77abb87c…` window doodle | Auth-screen motif (`.auth-card` notch + ✕) |

## Components

Components consume tokens only; none pick a theme.

**Bidi rule.** User-generated text (titles, goals, comments, passage quotes, project
names, calendar pills) carries `unicode-bidi: plaintext`, so a Latin sentence inside an
RTL workspace keeps its full stop at the end instead of flipping it to the start; Persian
stays right-to-left. System labels keep the document direction.

- **Button** — 44px min-height (tap floor). Variants `.button-primary`
  (`--brand-primary` fill + `--brand-on-primary` text), `.button-quiet`
  (transparent), `.button-danger` (coral text+border, never a coral *fill*),
  `.icon-button` (× glyphs), `.column-add` (+ in a column header), `.add-plus`,
  `.file-button` (label-as-button).
- **Input / textarea / select** — full width, `--bg-surface-subtle` fill,
  `--border-default` 1px, `--radius-sm`, 44px floor; focus swaps to
  `--bg-surface` + `--ring-focus`. **Autofill override:** `input:-webkit-autofill
  (:hover/:focus)` forces `box-shadow: 0 0 0 1000px var(--bg-surface-subtle) inset
  !important` and `-webkit-text-fill-color: var(--text-primary) !important` so
  saved credentials never flash grey-blue. **Scrollbars:** sleek 6px rounded,
  tinted `--border-default`, on `::-webkit-scrollbar` + `scrollbar-color`.
- **Board column** `.board-column` — `data-stage` maps `--stage-bar/-bg/-border/
  -ink`. Identity is a rounded pastel **header strip** (`.column-header`: `--stage-bg`
  ground, `--stage-border` 1px, dot, name, mono count, collapse `◂`, `+`). The
  body is `--bg-surface-subtle`; `.drop-target` = `--brand-soft` ground with a 2px
  dashed brand border (legal drop only), `.drop-invalid` = coral pair. An empty
  column collapses to a **48px pastel strip** (`.is-collapsed` +
  `.collapsed-strip`, vertical title, count pill); clicking it re-expands. The grid
  is `repeat(6, minmax(220px, 1fr))` inside `.board-scroll` (horizontal), with a
  trailing 30px `.board-viewport::after` fade so the last column is never dimmed.
- **Board card** `.board-card` — white elevated bento: `--bg-surface`,
  `--radius-md`, `--shadow-sm`; hover lift + `--shadow-card`; dragging opacity
  .45. Anatomy: `.task-top` (project pill + spacer + `.lock-pill` "🔒 n blockers"
  + mono `#id`), a 3-line-clamped `.card-title` that is click-to-edit, then
  `.task-foot` (`.due` urgency pill — neutral / `--butter` soon / `--coral`
  overdue / `--mint` done — and avatar + comment count on the right). The project
  pill is `inline-block` with ellipsis + `title`, so a long name truncates
  instead of wrapping when a lock pill shares the row.
- **Title editor** `.title-editor` — zero-button inline textarea (Prompt 4B):
  auto-height, inherits the title's own type (15px card / 24px drawer), Enter
  saves, Escape and blur revert, `draggable=false` while editing.
- **View switch + filter pills** — `.view-switch` segmented pill (Kanban |
  Calendar) with `aria-pressed`; `.board-filters` holds `.filter-pill` buttons that
  open `.filter-menu` listboxes. The native `#project-filter`, `#person-filter`,
  `#deadline-filter` stay in the DOM `.sr-only` as the source of truth, so every
  existing render path keeps working.
- **Calendar** — `.calendar-shell` + `.calendar-head` (prev/next/Today + month +
  year selects), 7-column `.calendar-weekdays`/`.cal-row`, `.cal-cell` with mono
  day number and hover/focus `+` (`.cal-add`) for quick create. Deadlines render
  as `.cal-pill` tinted by `--project-bg/-ink`, coral dot + inset ring when
  overdue. Persian (`lang="fa"`) switches the grid to Jalali (Saturday-first,
  Vazirmatn-friendly labels); English to Gregorian (Sunday-first).
- **Card drawer** `.card-sheet` — right-anchored `min(980px, 94vw)` dialog,
  full-height, two columns `58fr / 42fr` that scroll independently
  (`.drawer-left` brief + `.drawer-right` meta/live talk), stacking to one column
  ≤860px. Header carries `.card-id-pill` and `.lineage-badge`; `.drawer-title` is
  the Prompt 4B inline title editor.
- **Source passage** `.passage-card` — `--bg-surface-subtle` card with a 3px
  `--lav-border` inline-start border, mono `.passage-id`, `.passage-source` badge,
  verbatim `.passage-text`, `.passage-link`.
- **Prerequisite map** `.dep-map` — `.dep-node` cards (`.dep-current` brand tint,
  `.dep-blocking` coral, `.dep-cleared` mint, `.dep-downstream` sky) joined by
  `.dep-branch` connector lines; `.dep-warning` is the coral deadline-conflict
  banner; `.prereq-picker` is the search-add panel.
- **Metadata bento** `.meta-bento` — nested `--bg-surface` card for stage,
  assignee + skill preview, project dot (`.project-dot`), deadline + presets;
  `.saved-flag` is the transient mint "Saved ✓" micro-indicator.
- **Live discussion** `.embedded-thread` — chat inside the drawer; `.live-pill`
  with `.live-pulse` mint halo (8s polling), speech cards on
  `--bg-surface-subtle`, `.thread-handle` in brand ink, auto-growing composer.
- **Toast** `.toast-stack` — fixed bottom-inline-end; `.toast` with a 4px
  `.toast-stripe` (brand / coral warning / mint success), title + body, `#12`
  links (`.toast-link`). Warnings and errors persist; successes auto-dismiss.
  The only error surface on the board — nothing fails silently.
- **`.editable`** — transparent hover-to-`--brand-soft` field; the only in-place
  edit primitive.
- **Chip / avatar / badge / pill** — `.member-chip` wraps `.avatar` (26px circle,
  initials, `--brand-soft` ground + brand text; `.avatar-none` dashed ring;
  `.avatar-{palette}` tints from the project palette). `.badge-*` use the pastel
  pairs. `.project-label` pill with `--project-bg/-ink`. `.role-pill`,
  `.skill-chip`, `.workload-pill`, `.team-count` (tabular), `.attention-pill`
  (Butter — human must act, never brand).
- **Personal triage** — private per-account state, never card data. The board
  card carries a compact `.triage-priority` chip (High = coral pair, Normal =
  slate pair, Low = sky pair) and an 18px `.triage-focus-mark` star; the
  owner's Me card rows add `.triage-controls` (a 44px `.triage-pin` toggle and
  a `.triage-select`). `.triage-focus-pill` mirrors the star in row meta. No
  new colour tokens: the pairs above are the existing pastel family.
- **Review queue** `.review-drawer` — the Checks → Validation → Done screen
  (+ its `✓` shortcut in the Validation column header, `.column-review`).
  `.review-group` per stage; `.review-row` is a surface card (`.is-reviewing`
  wears the focus ring while a review runs); `.review-verdict-row` stacks the
  verdict, CI and model badges (mint pass / coral changes / slate unknown;
  CI success / failure / pending / unknown on the same pairs);
  `.review-criteria`/`.review-criterion` list one finding per acceptance
  criterion with a `.review-evidence` mono file:line line; `.review-note`
  (44px) and `.review-actions` hold the human decision. Advisory only: the
  reviewer never moves a card.
- **Similar-card hint** `.similar-hits` — the create dialog's dashed subtle
  panel under the title (the `Find similar` button). `.similar-hit` rows are
  44px surface buttons (stage badge, ellipsised `.similar-hit-title`, mono
  `#id · %`), opening the matched card. Advisory: it never blocks a create.
- **Feedback** `.feedback` — `--brand-soft` block with 3px inline-start brand
  border; `.feedback.error` swaps to coral ink/border (`role="alert"`).

### Signature geometry (reusable utilities)

1. **Curved sidebar active-tab cutout** — `.nav-view[aria-current="page"]` /
   `.nav-item.is-active`: filled with `--bg-canvas` and `--text-primary` while
   the rest of the rail stays dark. Square on the rail-side
   (`border-start-end-radius/border-end-end-radius: 0`), pill-rounded on the
   inline-start side; two 18×18 `::before`/`::after` pseudo-elements at
   `inset-inline-end: 0` (top −18px / bottom −18px) use a `radial-gradient`
   carve so the tab curves organically out of the dark rail into the canvas. The
   gradient corner flips under `[dir="rtl"]` (top-right/bottom-right); the
   cutout is disabled below 760px where the rail is horizontal.
2. **Interlocking bento L-cutout** — `.bento-l-wrap`: `--radius-xl` shell with a
   nested `.bento-notch` corner chip painted `--bg-canvas` with an asymmetric
   radius, for editorial dashboards (Me/Reports).
3. **Left accent stripe card** — `.stripe-card`: a 4px rounded pill bar inset
   10px top/bottom at `inset-inline-start: 0`, colored by `--stripe`
   (`.stripe-{teal,amber,coral,mint,sky,lav}`); for deadlines and event-log rows.
4. **Connected node map** — `.dep-map` with `.dep-node` (`.dep-current` brand
   tint, `.dep-blocking` coral, `.dep-cleared` mint, `.dep-downstream` sky) and
   `.dep-branch` (2px `--border-default` spine + elbow); prerequisites and
   dependents hang off the current card.

### Other screens

- **Dialogs** — native `<dialog>`, `--bg-surface`/`--radius-xl`/`--shadow-float`;
  backdrop dim + 2px blur; `body:has(dialog[open])` locks scroll. Wide variants:
  `.brief-dialog` 760, `.assistant-panel` 840, `.card-sheet` `min(980px, 94vw)`
  (right-anchored drawer). A toast raised while a modal is open is mirrored into
  that dialog's inline `.feedback` — the top layer paints over the toast stack.
- **Thread** — bubbles on `--bg-surface-subtle` with a flattened leading corner
  (flips via logical radius under RTL).
- **Assistant** — `.chat-welcome` sparkle in `--accent-amber`; assistant bubbles
  on `--bg-surface-subtle`; `.markdown` code/pre on subtle; `.citation` mono
  chips; `.proposal-panel` subtle shell with brand border, `.proposed-card`
  details rows, `.assignment-choice` mono.
- **Side nav** (`.side-nav`) — brand mark, WORKSPACE group (`.nav-view`s: Board /
  Me / Team), TOOLS group (`.nav-item`s open dialogs), `.nav-spacer`, then footer
  (account button + `.theme-toggle` + `.dir-toggle`). Compact 40px rows are the
  sanctioned app-chrome exception to the 44px floor (the floor governs page
  content). Top-of-rail slot above WORKSPACE is reserved for the environments
  switcher (v2). ✦ collapses the rail (state in localStorage, aria-expanded).
  The rail is `border-inline-end`-separated and swaps to the end side under RTL.
- **Dashboard** (`.dash`) — `.dash-top` bento (profile head, skill chips, KPI
  strip), two columns ≥1080px (3fr/2fr). `.kpi` tabular figures;
  `.kpi-attention` (Butter) marks a human must act; `.kpi-hero` (brand fill) is
  the solid-block highlight. `.dash-block` rows are buttons deep-linking card
  dialogs / Plan with AI; `.move-next` and `.row-btn` (`.row-approve` mint,
  `.row-discard` muted) inline-edit through the same validated endpoints;
  `.inline-reply` opens a composer under a row.
- **Team workspace** — `.team-workspace` / `.team-shell` bento canvas: a
  `.team-head` (eyebrow, display title, plural subtitle, Manage people + New
  team board), a `.team-overview` two-column band, then the full-width
  `.directory-panel`. `.team-board-grid` holds `.team-board-card`s: title +
  description, a pastel `.role-strip` (`is-owner` lav, `is-leader` butter,
  `is-member` sky), a three-up `.team-board-stats` (members / active cards /
  overdue, coral when attention), an overlapping `.avatar-stack`, and a
  bottom action row (Edit / Join code / Members). `.team-pulse-panel` carries
  `.pulse-kpi` numbers and `.pulse-workload` rows.
- **Directory** — `.directory-controls` (board scope select, search, `.segmented`
  Grid | List). `.directory-grid` is 4 columns → 3 → 2 → 1; `.directory-card`
  shows avatar, name, `@handle`, `.role-pill`, top skills, and a numeric footer
  (Ready | Building | Done for owners/leaders, Open | Done for members).
  `.directory-list` rows add a `.role-select` (owner-only Member ↔ Leader),
  active-card count, account pill (Active / Invited / Pending / Profile only),
  and Edit skills / Remove. Clicking either view opens the existing split
  profile dashboard (`setView("me", person_id)`).
- **People manager + skill editor** — `.people-dialog` (shared by the People
  nav item and board Members manager) pairs a board select, `@username` /
  name / skill lookup (`.people-result`), a `.join-code-hint`, and legacy
  invite rows. `.skills-dialog` toggles **Use global profile skills** vs
  **Customize for this team/project**; the custom list lives in
  `member_profiles` and shows as an `.override-badge` ("Custom" / "Custom for
  board"). Reset is a DELETE, never a copy-back. No new tokens were added —
  every value comes from the existing palette, spacing and radius scales.
- **Team boards dialog** — `.teams-dialog` create/join/members modes;
  `.choose-option` bento cards; `.member-row` roster rows; `.pending-box`
  Butter approval queue; `.join-code-dialog` shows a rotated code once.
- **Auth** — split-screen hero (`.auth-brand`) + `.auth-card` (no notch/✕
  decoration). A `.auth-corner` cluster (`.theme-toggle` + `.dir-toggle`) lets
  users pick theme + LTR/فارسی before signing in; `setDirection` now sets both
  `dir` and `lang` on `<html>`. `.auth-seg` toggles **Sign in | Create account**
  (shown only once an owner exists). Self-serve **Create account** is a vertical
  2-step stepper: `.stepper`/`.stepper-rail` (soft accent rail), `.reg-steps`
  progress dots (brand active, mint done), `.field-status` (available →
  `--accent-mint-ink`, taken → `--accent-coral-ink`), `.username-field` with an
  `@` `.username-at` prefix (server-side slug is the source of truth; `/auth/
  check-username` drives the live ✓), `.pwd` + `.pwd-toggle` visibility,
  `.strength` meter (coral/amber/mint), the generated-avatar `.reg-avatar` +
  palette `.color-row` (`.swatch-*`, privacy rule: initials only), the `.tag-input`
  skill chips with `.tag-remove` and dashed `.suggest-chip`s, and a collapsible
  `.auth-join` `<details>` for an optional team join code. Every class consumes
  existing tokens only — no new values were added to `:root` for this flow.

## States & accessibility floor

- Every screen has **four states** via `stateView()` only: `data`, `empty`
  (`.state-empty` / `.column-empty` dashed `--text-muted` ring, 28px, 55% opacity),
  `loading` (`.state-loading` with `.skeleton-line` shimmer on `--bg-surface-hover`,
  `role="status"`), and `error` (`.state-error` coral border, `role="alert"`,
  message + Try-again). Shimmer and lift respect `prefers-reduced-motion`.
- Every **primary** interactive target ≥44px in page content: buttons, inputs,
  selects, view/filter/segmented controls, dialog actions. Two sanctioned
  exceptions, both kept deliberately compact because the surrounding surface is
  the real target:
  1. **App chrome** — 40px rail rows and 30px theme/direction toggles.
  2. **Dense board affordances** — the inline card title, `.project-label` pill,
     `.member-chip` avatar (the whole `.board-card` opens the card on click), the
     24px column-header collapse/`+` controls, and the transient toast close.
  Everything else uses the floor; `:focus-visible` is a 3px `--border-focus`
  outline and brand fills always pair with `--brand-on-primary`.
- RTL: layout uses logical properties throughout and flips as a whole; user text
  uses `dir="auto"` (plaintext bidi). `.dir-toggle` LTR / فارسی sets `dir` on
  `<html>`, persisted in localStorage; Vazirmatn activates on `[dir="rtl"]`.
  Persian correctness remains tracked as BUG-5.
- Text that renders user content uses `textContent` or DOMPurify — the middleware
  laws in `docs/specs/review-checklist.md` apply to UI too.

## Extensions

To add anything: PR touches the `:root` **and** `[data-theme="dark"]` token
blocks in `styles.css` + this file + a line in `PROJECT-KNOWLEDGE.md §9` if there
is a numeric limit involved, and bumps the `?v=` cache-buster in `index.html`.
The reviewer agent (and the OWASP checklist's design rows) treat an undocumented
value as a review finding.

### Teams & Boards, invites, bell (Week 7)
No new token values; every rule below composes the tokens above.
- **Teams tab** — `segmented.team-tabs` (Teams & People | Boards) above a `team-panel`.
- **Saved Teams strip** — `.saved-team-pill` (surface, `--radius-lg`, `--shadow-sm`, 4px inner padding so inner controls keep a 44px target); active = `--brand-soft` + `--brand-primary` border.
- **Member card** — `.people-talent-card`: surface, `--radius-lg`, `--shadow-card`, 18px padding; 4/3/2/1 columns at 1200/960/620px. Avatar, name, `@username` and role pill sit on their own row; Talents chips (max 4); Most handled pills use the mint pair; footer is `Ready | Building | Done` for the workspace owner and `Open | Done` for members.
- **Board card** — `.board-bento-card`, 3/2/1 columns. The role badge sits in `.board-role-row`, counts in a 3-cell stat strip, actions in their own row.
- **Work type** — `.work-type-pill` quick picks plus one custom input in the Card Detail meta panel. Optional; empty means the track record infers a label.
- **Invite drawer** — `dialog.tool-drawer`; saved Teams expand into `.invite-team-group` checklists, extra people come from the search field, and current members are `.roster-row` rows with an inline `.inline-skills` form (Save / Reset to default).
- **Notification bell** — `#notify-open` nav item with `.nav-count`; `dialog.notify-dialog` lists `.notify-item` rows. Board invites carry inline Accept / Decline.
- Most handled shows labels and counts only: no dates, cycle times or late rates.
