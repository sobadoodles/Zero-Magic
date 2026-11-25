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
| `--bg` | `#f3f4f6` | Page background; also recessed fills (inputs, bubbles) |
| `--panel` | `#ffffff` | Surfaces: cards, dialogs, chips |
| `--ink` | `#1a1b1e` | Primary text |
| `--muted` | `#71767c` | Secondary text, counts, empty states; also the resting input border |
| `--line` | `#e4e6e9` | Hairlines, dividers, card borders |
| `--accent` | `#4f46e5` | Action color: primary buttons, links, focus ring, "you are here" |
| `--accent-soft` | `#eef0fe` | Accent tint: hover fills, selected chip backgrounds, avatar ground |
| `--accent-contrast` | `#ffffff` | Text on accent fills |
| `--error` | `#b42318` | Danger text/borders only; destructive confirmations |

### Color (dark)

Auto via `prefers-color-scheme:dark`, or forced with
`data-theme="dark|light"` on `<html>`. Same token names, these values:
`--bg #0e0f13`, `--panel #15171d`, `--ink #ecebef`, `--muted #a8abb2`,
`--line #333742`, `--accent #b1baff`, `--accent-soft #22263e`,
`--accent-contrast #0e0f13`, `--error #ffaaaa`. Components never pick a
theme; they consume tokens and the engine decides.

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
- Radius: `--r-sm` 8 (buttons, inputs), `--r` 12 (cards use 10px only as a
  legacy exception; prefer `--r`), `--r-lg` 16, `--r-pill` 999 (chips,
  dots stay 50%).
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

- **View tabs** (`.view-tabs`) — segmented pill control in the app bar
  switching Board / Me / Team (`aria-pressed` marks the active view).
  Follows the `.theme-toggle` precedent: 32px control height inside the
  56px app bar; the 44px floor still applies to everything in the page
  body, including tabs' rows and tiles below.
- **Dashboard** (`.dash`) — single column, max 820px, stacked
  `.dash-block` panels (h3 + `.dash-row` list separated by top hairlines;
  hover = accent-soft; timestamps in 12px mono-free `--muted`). Rows are
  buttons that deep-link: card rows open the card dialog, preview rows
  open Plan with AI. The Me view doubles as any person's profile
  (`setView("me", personId)`); account-bound blocks (pending approvals)
  render only for self — the API cannot serve another account's list.
- **Team roster** (`.team-grid`) — responsive grid of `.person-tile`
  buttons (avatar-lg + name + login state + per-stage load summary),
  min column 220px; tile click opens that person's profile view.

## States & accessibility floor

- Every interactive target ≥44px; `:focus-visible` 3px `--accent` outline,
  offset 3px. Do not remove without adding an alternative.
- Motion is ≤.15s; only shadow/transform/border-color/opacity transition.
- Text that renders user content uses `textContent` or DOMPurify — the
  middleware laws in `docs/specs/review-checklist.md` apply to UI too.
- Persian/Arabic correctness (RTL pass) is **open work** — tracked as BUG-5;
  new components should not assume left-to-right punctuation runs.

## Extensions

To add anything: PR touches `styles.css` token block + this file + a line in
`PROJECT-KNOWLEDGE.md` §9 if there is a numeric limit involved. The reviewer
agent (and the OWASP checklist's design rows) treat an undocumented value as
a review finding.
