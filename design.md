# Zero Magic — design system

The contract for the board UI. **Rule of the day, kept as law: use only what
is in this file. New UI that needs a value not listed here must add the token
to `:root` in `frontend/styles.css` and to this page first — in the same
commit — and only then use it.** No inline styles, no one-off hex, no
framework, no build step (ADR-001's dependency-free vanilla SPA).

Everything below is read from `frontend/styles.css` as it ships; if code and
this document disagree, the code is the bug or the document is stale — fix
whichever, in the PR that touches the other.

## Tokens

### Color (light)

| Token | Value | Meaning |
|---|---|---|
| `--bg` | `#f4f1ea` | Page background — warm paper, from `ui ux/` refs; also recessed fills (inputs, bubbles) |
| `--panel` | `#fffdf8` | Surfaces: cards, dialogs, chips |
| `--ink` | `#201d1a` | Primary text |
| `--muted` | `#78716a` | Secondary text, counts, empty states; also the resting input border |
| `--line` | `#e3dccf` | Hairlines, dividers, card borders |
| `--accent` | `#4f46e5` | Action color: primary buttons, links, focus ring, "you are here" (indigo kept by mentor decision, 25 Nov) |
| `--accent-soft` | `#eef0fe` | Accent tint: hover fills, selected chip backgrounds, avatar ground |
| `--accent-contrast` | `#ffffff` | Text on accent fills |
| `--error` | `#b42318` | Danger text/borders only; destructive confirmations |
| `--attention` | `#f3df7c` | Soft yellow — **a human must act**: pending-approval badges, due-soon highlights (LeaseFlow's signature cue). Never a button fill |
| `--attention-ink` | `#5a4a12` | Text on attention fills |

### Color (dark)

Auto via `prefers-color-scheme:dark`, or forced with
`data-theme="dark|light"` on `<html>`. Same token names, these values:
`--bg #16130e`, `--panel #1f1b15`, `--ink #ece7dd`, `--muted #a39a8d`,
`--line #373126`, `--accent #b1baff`, `--accent-soft #22263e`,
`--accent-contrast #16130e`, `--error #ffaaaa`, `--attention #d9c25c`,
`--attention-ink #241d07`. Components never pick a theme; they consume
tokens and the engine decides.

## References — `ui ux/`

The visual source material (kept untracked in `ui ux/`, analysed 25 Nov):

| File | Adopted as |
|---|---|
| `b452fe0d…jpg` "LeaseFlow" | Attention-yellow semantics (`--attention`), dashboard composition (KPI strip → stage row → human-queue card with count badge → right rail), left sidebar with a **top workspace-switcher slot** reserved for environments v2 |
| `b685c85d…jpg` "intelly" | Sidebar nav grouping (WORKSPACE/TOOLS sections), segmented-control habit (Today/Week/Month → our range pickers), calendar layout = future KPI home |
| `2a22f6e5…jpg` component kit | State dictionary: default/focused/error/filled inputs, hover/pressed buttons, empty state with line-art, elevation samples. **Its margin hex labels are AI-garbled (`AAS17AF`…) — we sampled colours from the pixels; never copy those strings** |
| `ffc5c5c5…jpg` warm bento | Card rhythm: pill headers on panels, quote-mark block motif (future: comment highlight) |
| `104df59c…jpg` pastel folders | Environment icons (folders = team spaces) for the v2 launcher; pastel set seeds future chart colours |
| `77abb87c…jpg` window doodle | Auth-screen motif + "opening/environments" metaphor (Slice E) |

Palette decision of record (mentor, 25 Nov): **hybrid** — indigo accent and
the dark engine stay; neutrals went warm-paper and `--attention` was born.
The reference black-pill primary buttons were **not** adopted (accent stays
the primary fill); revisit only via a design.md PR.

### Stage identity

Each funnel stage owns one hue, used in exactly two places: the 3px column
top bar (`--stage-bar`) and the 8px header dot (`.stage-dot`). Never use a
stage hue anywhere else.

| Stage | `data-stage` | Color |
|---|---|---|
| Spec | `Spec` | `#94a3b8` slate — unproven |
| Ready | `Ready` | `#3b82f6` blue — approved |
| Building | `Building` | `#f59e0b` amber — hands moving |
| Checks | `Checks` | `#a855f7` purple — machines judging |
| Validation | `Validation` | `#ec4899` pink — a human must read this |
| Done | `Done` | `#14b8a6` teal — merged |

### Project palette

Eight named pairs (`--project-bg` + `--project-ink`) set on
`.project-{indigo,blue,teal,green,amber,orange,pink,purple}`; the label's
leading dot uses `currentColor`. Projects choose one of the eight; there is
no free color picker.

| Class | Background | Ink |
|---|---|---|
| `project-indigo` | `#eeefff` | `#4333b8` |
| `project-blue` | `#e8f1ff` | `#184b94` |
| `project-teal` | `#e2f5f2` | `#17665e` |
| `project-green` | `#eaf4e7` | `#396326` |
| `project-amber` | `#fff2cc` | `#795200` |
| `project-orange` | `#ffebdf` | `#944600` |
| `project-pink` | `#fce6ef` | `#92395c` |
| `project-purple` | `#f1e8ff` | `#703b9d` |

### Type

| Token | Stack | Use |
|---|---|---|
| `--sans` | `system-ui, -apple-system, "Segoe UI", sans-serif` | Everything; base 16px/1.6 |
| `--serif` | `Iowan Old Style, Palatino…, Georgia, serif` | Editorial display lines |
| `--mono` | `ui-monospace/Cascadia/Consolas` | Card refs (`#42`), counts, ids, invite URL |

Scale: `h1 clamp(24px, 3vw, 32px)` (700, −0.02em), `h2 22px` (700),
`h3 18px`, card title 15px/1.35 weight 600, body 16px/1.6, card goal 13px,
`--eyebrow` 12px uppercase accent, small 12–14px muted. No other sizes
without adding them here.

### Space, radius, elevation

- Spacing scale: `--space-1…8` = 4, 8, 12, 16, 20, 24, 32. Gaps and margins
  snap to these.
- Radius: `--r-sm` 8 (buttons, inputs), `--r` 12 (cards and panels — the old
  10px card exception was folded into `--r` in the Nov-25 visual language
  pass), `--r-lg` 16, `--r-pill` 999 (chips, dots stay 50%).
- Shadow: `--shadow-sm` (card resting), `--shadow` (hover/dialog). Two only.

## Components

- **Button** — 44px min-height (tap floor), `--line` border on `--panel`,
  accent hover. Variants: `.button-primary` (accent fill),
  `.button-quiet` (transparent), `.button-danger` (error text+border, never
  an error *fill*), `.icon-button` (44px square, × glyphs),
  `.column-add` (+ in a column header), `.file-button` (label-as-button).
- **Input / textarea / select** — full width, `--bg` fill, 1px `--muted`
  border, `--r-sm`, 44px min-height; focus is the global ring.
- **Board card** `.board-card` — `--panel` on `--line` border, `--r-sm`,
  `--shadow-sm`; hover: accent border + `--shadow` + 1px lift. Dragging:
  opacity .45. Content order: mono ref, title (inline-editable `.editable`),
  goal, then `.card-bottom` row.
- **`.editable`** — transparent hover-to-accent-soft field; the only way
  text is edited in place.
- **Member chip / avatar** — `.member-chip` (bare, no chrome) wrapping
  `.avatar`: 26px circle, initials, `--accent-soft` ground + accent text;
  `.avatar-none` is the dashed-ring empty state; `.avatar-{palette}` (the
  eight palette names) tints the ground+ink with that pair when the
  person's `avatar_color` is set. **Generated avatars are the
  policy: no image uploads, ever.**
- **Profile dialog** (`#account-profile`) — `.profile-head` pairs an
  `.avatar-lg` circle (`--avatar-lg`: 56px, initials at 20px) with name +
  handle; `.skill-chip` pills (accent text on `--accent-soft`, 12px,
  `--r-pill`); assigned-card counts render as `muted small` text, no new
  style. `.avatar-picker` is a borderless fieldset of `.color-swatch`
  buttons: 44px tap targets painting a 28px dot from the palette pairs
  via `swatch-{palette}` (`swatch-none` = panel ground + muted ring);
  the pressed swatch reuses the focus ring (3px accent outline, offset
  2px). `avatar_color` is a person field ∈ the eight palette names or "".
- **Project label** `.project-label` — pill from the palette table above.
- **Feedback** `.feedback` — accent-soft block with 3px accent border;
  `.feedback.error` swaps to error ink/border. `role="alert"` on
  announcements.
- **Dialogs** — native `<dialog>`, `--r` radius, `--shadow`; wide variants
  (`thread-panel` 780px, `brief-dialog` 760px). Headers use
  `.dialog-header` + `icon-button[data-close]`.
- **Thread** — bubbles: `--bg` fill, radius `0 8px 8px 8px`, mono-free;
  author 14px bold + 12px muted time.
- **Stage column** `.board-column` — top bar per the stage table; header =
  dot + 14px h3 + mono count + `+`; empty = "No cards" in muted;
  `.drop-target` = accent-soft ground with inset 2px accent ring, shown only
  while a legal drag hovers (moves legality lives in `MOVES`, app.js).

- **Side nav** (`.side-nav`) — the left rail both reference dashboards
  use (intelly grouping + LeaseFlow structure): brand, WORKSPACE group
  (Board / Me / Team as `.nav-view`s, active = accent fill, `aria-current
  = "page"`), TOOLS group (`.nav-item`s opening the dialogs), spacer, then
  a footer (account button + theme toggle). Compact 40px nav rows are the
  app-chrome exception to the 44px floor (theme-toggle precedent); the
  floor governs page content. **Top-of-sidebar slot above WORKSPACE is
  reserved for the environments switcher (v2).** Collapses to a horizontal
  Below 760px the rail collapses to a horizontal row. The ✦ badge is the
  collapse control: clicking it hides the sidebar entirely and a matching
  ✦ reopen button appears at the top of the content column (state persists
  in localStorage; both buttons carry aria-expanded/labels, focus returns
  to Board on reopen).
- **Dashboard** (`.dash`) — LeaseFlow-derived composition. Full-width top
  band (`.dash-top`): profile head, responsibility, skill chips, then the
  **KPI strip** (`.kpi-strip` / `.kpi`: 24px tabular number + 12px label;
  chips whose count means *a person must act* take `.kpi-attention` — the
  only sanctioned attention fill). Below, two columns ≥1080px (3fr/2fr):
  main = "Awaiting your approval" first, then "My cards" by stage; rail =
  "Awaiting human validation" and "Recent comments". Section headers may
  carry an `.attention-pill` count badge (pill, yellow, ink text — never
  the accent colour). Rows are buttons deep-linking: card rows open the
  card dialog, preview rows open Plan with AI. Card rows may carry a
  trailing `.move-next` button (accent text, left hairline, 44px) applying
  the single legal forward stage move through the same validated endpoint
  drag uses — inline editing without leaving the dashboard. A
  "Project files" block lists the documents and briefs of the person's
  projects: a doc row opens the Documents dialog, a brief row deep-links
  the Brief library to that record. The Me view doubles as any
  person's profile (`setView("me", personId)`); account-bound blocks
  (pending approvals) render only for self — the API cannot serve another
  account's list.
- **Inline proposal actions** (`.row-btn` on approval rows) — Apply
  (accent) and Discard (muted) live on each "Awaiting your approval" row
  and call the same confirm/cancel contracts as the chat dialog, with the
  conversation id from `GET /assistant/proposals`. Expired rows refresh
  themselves instead of leaving a dead button. `.inline-reply` opens
  under a card row: one textarea, "Comment"/"Cancel", posts through
  `POST /cards/{id}/comments`; server still owns the author identity.
- **Auth card** — the sign-in panel borrows the `77abb87c` window doodle:
  a `::before` tab notch and a `::after` ✕ turn it into a small window,
  the "opening" metaphor the environments launcher will inherit. Pure
  decoration (aria-hidden by being pseudo-elements); no new tokens.
- **Workload strip** (`.workload` / `.workload-row`) — per-person KPI
  rows used by the Team view: avatar + name left, stage-count pills
  right (accent-soft on accent, 11px). `.kpi-strip` above it carries
  the four headline numbers (Total / In Validation / Completed /
  Comments this week); the validation KPI wears `.kpi-attention` when
  non-zero. Both are read-only views over `GET /api/v1/stats`.
- **Team roster** (`.team-grid`) — responsive grid of `.person-tile`
  buttons (avatar-lg + name + login state + per-stage load summary),
  min column 220px; tile click opens that person's profile view.
- **Team boards** (`.team-card` in the Team view; `.teams-dialog` for
  create/edit/join/members) — a board row is name (15px) + optional
  `.team-desc` + `.team-meta` pills: `.role-pill` (Owner/Leader/Member),
  `.team-count` (tabular members/cards), and the same `.attention-pill`
  from the dashboard for pending approvals (yellow = a human must act).
  `.team-actions` reuses `.row-btn` styling. The dialog has three modes
  (create/edit form, join-by-code, member panel with inline
  approve/reject) toggled by `teamDialogMode`; "Back" returns to the
  inline list. The "New join code" button ROTATES (voids the old) —
  labelled honestly because a shown-once code cannot be re-displayed.

## States & accessibility floor

- Every screen has **four states** (week-5 deck / design law): `data`,
  `empty` (`.state-empty`, dashed ring + message), `loading`
  (`.state-loading` with `.skeleton-line` shimmer, `role="status"`), and
  `error` (`.state-error` with `role="alert"`, short message + a Try again
  button that re-runs the view loader). `stateView(el, kind, message, retry)`
  in app.js is the only renderer; views never invent a spinner of their own.
  The shimmer respects `prefers-reduced-motion`.

- Every interactive target ≥44px; `:focus-visible` 3px `--accent` outline,
  offset 3px. Do not remove without adding an alternative.
- Motion is ≤.15s; only shadow/transform/border-color/opacity transition.
  `prefers-reduced-motion: reduce` disables transitions, animations,
  transforms and smooth scrolling outright.
- Empty states (board column, dashboard block, team grid) carry the
  reference kit's dashed-circle line-art via `::before` (28px dashed
  `--muted` ring at 55% opacity) — no images, no new tokens.
- Text that renders user content uses `textContent` or DOMPurify — the
  middleware laws in `docs/specs/review-checklist.md` apply to UI too.
- Persian/Arabic correctness (RTL pass) is **open work** — tracked as BUG-5;
  new components should not assume left-to-right punctuation runs.
  Direction now has a `.dir-toggle` in the nav footer (LTR / فارسی,
  persisted in `localStorage`) that sets `dir` on `<html>`: our users read
  Persian right to left, so layout uses logical properties and flips as a
  whole (`[dir="rtl"] .workspace` swaps the sidebar to the end side);
  user-supplied text uses `dir="auto"` so a Persian comment lays out
  correctly even in the LTR UI. Vazirmatn font is still pending.

## Extensions

To add anything: PR touches `styles.css` token block + this file + a line in
`PROJECT-KNOWLEDGE.md` §9 if there is a numeric limit involved. The reviewer
agent (and the OWASP checklist's design rows) treat an undocumented value as
a review finding.
