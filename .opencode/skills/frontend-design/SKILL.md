---
name: frontend-design
description: Design or reshape Zero Magic UI with deliberate visual choices grounded in design.md tokens and the ui ux/ reference images — palette, type, layout, states, RTL; never invent raw values in components.
---

# Frontend design (Zero Magic adaptation)

Adapted from `anthropics/skills` (Apache 2.0). The deck calls for a design
system that decides once in tokens and makes every screen follow; this skill
is the design-lead pass before writing UI code.

## The brief is already pinned

This project's visual direction is NOT free:
- **`design.md`** is the token contract. Every colour, radius, spacing
  value, shadow and component rule lives there. Rule of record: use only
  what is in it; a new value enters `:root` **and** `design.md` in the same
  PR (also `PROJECT-KNOWLEDGE.md` §9 if numeric).
- **`ui ux/`** holds the six mentor-provided reference images. `design.md`'s
  References section maps each to its adopted role. Study them for
  composition, not for hex strings — one kit sheet's margin labels are
  AI-garbled; sample pixels instead.
- Decisions already made: warm-paper neutrals, indigo accent kept (hybrid),
  left sidebar with the workspace-switcher slot reserved for environments,
  `--attention` yellow means **a human must act** and is never a button fill,
  generated avatars only (no uploads), RTL from the first screen.
- New work must keep the **four states** (data / empty / loading / error)
  via `stateView()`, keyboard focus (44px floor in body content, 3px accent
  outline), and reduced-motion support.

## Plan → check → build → critique

1. **Plan** in one page: which existing tokens apply, which component
   patterns from `design.md` / `ui ux/` fit, what the single memorable
   element is. Use the reference's composition (KPI strip → stage row →
   human-queue → attention rail) where it fits; do not paste a generic
   SaaS-card kit over it.
2. **Check against the brief**: does this read like the references, or like
   a generic generated dashboard? If any part is a default (tracked-out
   all-caps eyebrow above every heading, identical rounded cards with soft
   grey shadows, gradient wash, "→" on every link), revise it. Where the
   mentor pinned a look, follow it exactly; their words win.
3. **Build** with token names only. Watch specificity: avoid class pairs
   that cancel each other's padding/margin. Reuse `node()`, `button()`,
   `dashBlock()`, `stateView()` rather than inventing DOM helpers.
4. **Critique**: bump the cache-buster in `index.html` (`?v=`), run
   `node --check frontend/app.js`, and verify against a running server with
   the **webapp-testing** skill (screenshot + console). A design change not
   seen in the browser is not done.

## Copy and accessibility

Plain verbs, sentence case: "Save changes", not "Submit". Errors say what
happened and how to fix it, in the interface's voice, never apologising.
Empty states invite action (the dashed-ring motif). One job per element.
Persian text uses `dir="auto"`; never assume LTR punctuation runs.

Spend boldness in one place; keep everything else quiet. Remove one
accessory before finishing.
