# Design System: Fomantic-UI

This document defines the visual design language for **just-dna-lite** UI components using **Fomantic UI**.

## Core Aesthetic

"Chunky & Tactile" feel. High affordance for non-professional users. Elements must look like physical objects with clear boundaries and solid fills.

## The page and its tabs (Anton, 2026-12-21)

Both UIs follow one look, approved from the mockup `docs/ui_mockups/old_ui_tabs.html` (its `#h-reports` view), with
corners a little rounder (about 10px):

- **The top menu is centred, with an icon per page.** The current page is a tab of the top bar: teal outline, the
  workspace tint `#d3ede9`, a 3px teal line inside its top, no line under it, so it opens into the tinted workspace
  below. The page where samples are analysed is called **Genomic analysis**.
- **The results panel starts with its gradient "Results for" banner**, edge to edge, with no white strip above it.
- **The chosen sample card joins its results**: a teal bridge from the card to a 5px teal left edge on the panel.
- **Three tabs, in the order people use them**: Reports (opened first; genomic analysis reports, then prediction
  reports), Polygenic scores, Files (the input and the annotated files, last). The open tab is white with a 2px teal
  outline and no line under it, running into a content box with the same outline; closed tabs are grey and flat.
  Each badge counts what its own tab lists.
- **Work going on is always in sight** (Anton, 2026-12-26: "if any work is happening as a user I should be informed about
  it in ui"): the top bar's right end says on every page how many runs go and wait, blue while something goes; a click lists
  them with what each is doing and what failed. A new sample has its column in the table of samples at once, with a
  progress bar, then its values; its fields are edited in the same table. No notices are laid over the page for it.
- **The steps are a person's to take one by one** (Anton, 2026-12-26): annotate, score, compare, in that order.
  Normalizing is not one of them: it starts by itself for every new file and is paused and resumed in the file's own
  column. Comparing is never the way to get an annotation, only able to do what is missing.
- **Running something starts on top of the runs** (Anton, 2026-12-26: "maybe be on top of analysis runs which we executed as
  choosing the modules needs space"): *New analysis* in the banner opens the **Analysis runs** tab, whose top holds the
  choices, each with one line saying what it gives, or why it is off, and the tab its result lands in. A choice that needs
  settings (modules, a prediction) opens its form under them over the full width, and the run it starts shows right below.
- **A run's card saves a visit to Dagster**: while it goes, whom and what it works on with a bar; once done, a line per
  person (modules read, variants matched, time, memory). Normalizations are not listed among the runs.
- **Everyone against everyone is a map**: relatedness is a number in every cell, one hue from pale (unrelated) to dark (the
  same person), red only where the DNA contradicts the family labels, hatched where there is no answer. A cell opens its
  pair below; the same pairs are in a list under it.

Where it lives: `ui/src/styles/global.css` and `ui/src/components/SampleBrowser.tsx`.

## 1. Component Styling

- **Buttons:** `ui primary button`, `ui massive button`. Solid backgrounds only.
- **Segments:** `ui segment`, `ui raised segment`, `ui piled segment`.
- **Inputs:** `ui input`, `ui fluid input`.
- **Icons:** Oversized (min 2rem). Pair with every major label.
- **Icon names** are Fomantic's own, space separated (`<i class="arrow up icon">`), from its icon font.

## 2. Layout & Spacing

- **Spacing:** Liberal use of `ui segments` and `ui divider`.
- **Typography:** Large font sizes. Headers should use `ui header`.

### Grid Layout (IMPORTANT)

Use CSS flexbox for columns and for horizontal menus, never `ui grid` or `ui fixed menu`: Fomantic's grid stacks columns
where they should stand side by side. Under 900 px the page is one column (the last media blocks of `global.css`).

### Tabs and folds

Fomantic's tabs and accordions need jQuery, which the app does not load: the component's own state sets `active item`, and
a fold is a `<details>`. A fold's chevron and icon take the colour of the segment around it, and its badge says a count or a
state.

## 3. Color Palette (DNA Logo-Derived, Fomantic-Native)

The color palette is derived from the DNA double-helix logo and maps directly to Fomantic UI built-in colors. This gives us free hover/active/focus states, backgrounds, labels, buttons, and segments with **zero custom CSS**.

### 5-Color Palette

| Role | Fomantic Class | Hex | Logo Source | UI Usage |
|------|---------------|-----|-------------|----------|
| **Primary** | `blue` | `#2185d0` | Central helix (cyan-blue range) | Navbar, primary buttons, active tabs, links, selected items |
| **Success** | `green` | `#21ba45` | Left backbone (green strands) | Completed runs, benign variants, success messages, save buttons |
| **Info / Data** | `teal` | `#00b5ad` | Central helix curve | Info badges, data displays, VUS variants, outputs section |
| **Warning** | `yellow` | `#fbbd08` | Upper-right rungs (gold/amber) | In-progress, pending review, running status, attention needed |
| **Danger** | `red` | `#db2828` | Phosphate atoms (red dots) | Pathogenic variants, errors, destructive actions, required markers |

### Brand Gradient (decorative header banner only)

```css
linear-gradient(135deg, #21ba45, #00b5ad, #2185d0)
```

This echoes the DNA helix flow: green (left backbone) -> teal (center) -> blue (right backbone).

### Semantic Color Mapping

- **Variant Classification:**
  - `ui green label` - Benign
  - `ui red label` - Pathogenic
  - `ui teal label` - VUS (Variant of Uncertain Significance)

- **Run Status Badges:**
  - `ui green label` - SUCCESS / completed
  - `ui yellow label` - RUNNING / in-progress
  - `ui red label` - FAILURE / error
  - `ui grey label` - QUEUED / ready

- **File Status Badges:**
  - `ui mini green label` - completed
  - `ui mini yellow label` - running
  - `ui mini label` - ready (default grey)
  - `ui mini red label` - error

- **Section Accent Segments:**
  - `ui violet segment` - Input VCF Preview (data inspection)
  - `ui teal segment` - Outputs section (data/results + output preview grid)
  - `ui green segment` - Run History section (success/timeline)
  - `ui blue segment` - New Analysis section (primary action)

### Module Cards

Each annotation module is displayed as a card with:
- **Logo from HuggingFace**: If the module has a `logo.jpg`/`logo.png` in the HF repository, it is displayed as the card image. Falls back to a colored Fomantic icon if no logo exists.
- **Source repo badge**: A small label showing which HF repository the module comes from (e.g. `just-dna-seq/annotators`).
- **Module Sources section**: Above the module cards, a "Module Sources" section lists all HF repositories with clickable links and module counts.

Logo URLs are converted from `hf://` protocol to browsable HTTPS URLs:
```
hf://datasets/repo/data/module/logo.jpg
→ https://huggingface.co/datasets/repo/resolve/main/data/module/logo.jpg
```

**Fallback colors** (used when no logo is available):

| Module | Fomantic Color | Class | Rationale |
|--------|---------------|-------|-----------|
| Coronary | `red` | `#db2828` | Heart, clinical urgency |
| Lipid Metabolism | `yellow` | `#fbbd08` | Metabolic energy |
| Longevity Map | `green` | `#21ba45` | Life, longevity |
| Sportshuman | `teal` | `#00b5ad` | Performance, vitality |
| VO2 Max | `blue` | `#2185d0` | Oxygen, respiration |
| Pharmacogenomics | `purple` | `#a333c8` | Drug/chemistry |

### Icon Colors

An icon with a colour of its own takes the Fomantic value matching its meaning:

| Context | Color Hex | When |
|---------|-----------|------|
| Primary / interactive | `#2185d0` | Primary buttons, blue section headers, nav icons |
| Success / completed | `#21ba45` | Check marks, save actions, green section headers |
| Info / data | `#00b5ad` | DNA icon, teal section headers, file type icons, selected items |
| Warning / attention | `#fbbd08` | In-progress indicators, running status |
| Danger / error | `#db2828` | Required field markers, delete buttons, error badges |
| Muted / secondary | `#767676` | Library icons, secondary info |

### Tactile Feedback

- Fomantic UI provides built-in hover and active states for all colored elements.
- For custom effects, use inline styles: `hover: shadow-lg`, `active: scale-95`.

## 4. Component Mapping (Fomantic)

| Component Type | Fomantic Class |
| :--- | :--- |
| Segment | `ui segment` |
| Primary Button | `ui primary button` |
| Message | `ui message` |
| Divider | `ui divider` |
| Label | `ui label` |
| Checkbox | `ui checkbox` (requires specific structure) |
| Checked Checkbox | `ui checked checkbox` |

### Fomantic UI Checkbox (IMPORTANT)

Fomantic UI checkboxes require **specific HTML structure** to work correctly.

**Required structure:**
```html
<div class="ui checkbox">
  <input type="checkbox">
  <label>Label text</label>
</div>
```

**Checkbox variations:**
- `ui checkbox` - Standard checkbox
- `ui checked checkbox` - Checked state (add dynamically)
- `ui toggle checkbox` - Toggle switch style
- `ui slider checkbox` - Slider style
- `ui radio checkbox` - Radio button
- `ui disabled checkbox` - Disabled state

## 5. Empty State / Onboarding Pattern

When a panel has no content to display (e.g. no file selected, no results yet), show a **workflow onboarding** instead of a redundant prompt. Do NOT duplicate controls that already exist elsewhere (e.g. don't show "upload a file" when the left panel already has that form).

**Key principles:**
- Use the DNA palette colors for step numbers (green → teal → blue, matching the gradient)
- Explain the workflow, don't duplicate UI controls
- Point the user to where they should act (e.g. "left panel") with a directional hint
- Show a branded icon (DNA) to reinforce identity

### Selected Item Highlighting

File list items use **teal** (`#00b5ad`) for the selected state, differentiating from the primary blue used for buttons/actions.

## 6. Anti-Patterns

Avoid these patterns:

- Ghost buttons (transparent backgrounds)
- Small icons (< 2rem)
- Thin borders
- Subtle/muted colors for important actions
- Dense layouts with tight spacing
- **Duplicating controls across panels** (e.g. file upload in both left and right panels)
- **Vague empty states** ("Select a file") — show workflow onboarding instead
- **Hardcoded colors that don't match a Fomantic named color** — always use the 5-color DNA palette
- **Using `#2185d0` for all accent colors** — match the segment around it
- **Using orange** (`#f2711c`) — not in our palette; use `yellow` for warnings or `red` for errors
