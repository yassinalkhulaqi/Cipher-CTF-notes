# RedScribe v5 Design System

**Token source:** `frontend/src/features/interface-kernel/tokens.ts`
**Stylesheet:** `frontend/src/features/interface-kernel/interface-kernel.css`
**Rule:** features consume `--v5-*` properties; they never redeclare them.

## 1. Principles

1. **Keyboard first.** Every command has an id, a binding, and a palette entry.
2. **Calm density.** Three rhythms — 26px, 34px, 44px rows — with a shared gap.
3. **Visible focus.** One focus ring token; keyboard focus is never suppressed.
4. **Measured contrast.** WCAG ratios are computed, not guessed.
5. **Motion is opt-in.** `full | subtle | off` plus `prefers-reduced-motion`.
6. **RTL by construction.** Logical properties and a document `dir` attribute.

## 2. Token groups

| Group | Example | Purpose |
| --- | --- | --- |
| Color | `--v5-color-accent` | Semantic color roles, never raw palette names |
| Space | `--v5-space-4` | 4px base scale, 16 steps |
| Type | `--v5-text-lg` | Type ramp and font stacks |
| Radius | `--v5-radius-md` | Four corner radii plus pill |
| Elevation | `--v5-shadow-lg` | Three shadows plus focus halo |
| Motion | `--v5-duration-medium` | Durations scaled by policy |
| Layout | `--v5-layout-row-h` | Header, rail, sidebar, row, overlay sizes |
| Border | `--v5-focus-ring-width` | Hairline, thick, focus ring |

## 3. Palettes

| Theme | Surface | Character |
| --- | --- | --- |
| `light` | `#fffdf9` | Warm paper, relaxed reading |
| `graphite` | `#191c23` | Neutral dark, long sessions |
| `ocean` | `#0d2634` | Cool dark, evidence work |
| `ember` | `#281a17` | Warm dark, night reading |

Every palette defines the same 19 semantic roles. High contrast swaps extreme
text colors and promotes the border token, never adding a new role.

## 4. Command surface anatomy

```
┌──────────────────────────────────────────────┐
│ ⌘  [ type a command…                    ] Esc│  header
├──────────────────────────────────────────────┤
│ 12 COMMANDS          Save the active note    │  live status
├──────────────────────────────────────────────┤
│ FILE                                         │
│   ▣ Save note      Persist the note   Ctrl+S │
│ VIEW                                         │
│   ▣ Command palette  Open the surface  ⌃⇧P   │
├──────────────────────────────────────────────┤
│ ↑↓ navigate  ↵ run                    1 / 12 │  footer
└──────────────────────────────────────────────┘
```

Rows are grouped by category but ordered by relevance inside each group. The
active row is marked with a three-pixel inset bar, never color alone. Danger
commands use the danger inset and are labeled.

## 5. Accessibility contract

- Each row is an `aria-selected` option in a `role="listbox"`.
- The dialog is `aria-modal="true"` and focuses its input on open.
- The live status region announces result counts and the selected command.
- Focus rings are `2px` solid with a `3px` halo.
- `prefers-reduced-motion: reduce` collapses all durations in CSS.
- RTL mirrors the inset bar, text alignment, and trailing controls.

## 6. Comparison with v4

v4 separated tokens into a static stylesheet. v5 generates tokens from a
preference object, so density, scale, motion, contrast, and theme are all one
derivation instead of four independent overrides. The visual language stays
calm; the mechanism becomes testable.
