# How a report lays out on each screen

Every HTML report (one person's report and a comparison of several people) follows these rules. A new table or panel
takes the behaviour of its kind below. A rule the stylesheet does not yet follow is a defect to fix, not a choice to
leave. The stylesheet is in `just-dna-pipelines/src/just_dna_pipelines/annotation/templates/longevity_report.html.j2`.
Anton asked for these rules on 2026-12-22 ("we need rendering rules for various screen sizes, esp. for the cohort
report").

## The three sizes

| Size | Window width | Example |
|---|---|---|
| Phone | up to 600 px | a phone held upright, 360 to 430 px |
| Tablet | 601 to 999 px | a tablet, a phone held sideways, a narrow browser window |
| Desktop | 1000 px and more | a laptop or a monitor |
| Wide desktop | 1600 px and more | a 1920 by 1080 monitor |

## What each part does

| Part | Phone | Tablet | Desktop |
|---|---|---|---|
| Page | full width less 24 px | full width less 24 px up to 760 px, then less 32 px | full width less 32 px, at most 2000 px |
| Tab bar | wraps onto several rows, a long tab name wrapping inside its own button; scrolls away with the page | the same | wraps; stays at the top while scrolling, only when the window is also 700 px high or more |
| Variant table (one person) | each row is a card: gene and tier, then genotype, finding, effect and evidence, each named by its column | a table with all its columns | a table with all its columns |
| Variant table (comparison) | each row is a card: the shared columns, then each person's cells under their name | a grid (Tabulator): a column per person, as tall as its rows; when it is wider than the window it scrolls sideways by a bar that stays at the window's foot, with the header kept at the top and Details and Gene on the left | the same as tablet |
| Opened details of a row | each label above its text | a two-column table | a two-column table |
| Studies table inside the details | keeps its columns and scrolls sideways in its own box | the same | the same |
| Every other table: summary panels, the comparison's overview, scores, members, drug and rule tables | each row is a card: its first cell heads the card, and each other cell is a line naming its column | the table, at least 760 px wide below 760 px of window, scrolling sideways inside its own box | the table |
| Table toolbar (search, row count, Open all) | wraps; the search box gets a line of its own | one line | one line |
| A comparison's opening | title, description, who is compared and how to read, one under another | the same | the same; from 1600 px the title sits beside the description, and who is compared beside how to read, so the section table starts in the first screen |

Two things never happen at any size: the page itself scrolls sideways, and a control sits past the right edge.

## How a new table gets this

- A variant table goes through the `variant_table` / `compare_table` macros and gets its cards from them. Give each
  cell a `data-label`.
- Any other table needs a `<thead>`. On a phone the report's script (`labelPhoneTables`) copies each column's header
  into its cells, so the card can name each line. It takes the lowest header cell over each column and counts merged cells. A cell
  spanning the whole row is shown as plain text. A table that is neither `table.ui` nor `table.trait-table` gets no
  cards: add it to `PHONE_CARD_TABLES` in the script.
- Put any table that can be wider than the window inside a `div.table-scroll`, so that between 601 and 760 px it
  scrolls inside its own box and the page does not.

## How it is checked

- Tests: `test_on_a_phone_every_other_table_names_each_cell_after_its_column` in `tests/test_report_logic.py`, plus
  the variant card tests (cells matched by `data-label`).
- On a rendered page, open the report at 390 px wide in headless Chromium, with every section and fold opened, and
  count the boxes wider than the window. The target is none. On 2026-12-22, before these rules, the Anton and Livia
  comparison had 113 such boxes. After them it has none, and Anton's single report has none either.
- On a desktop, look at a comparison at 1920 by 1080 (astra, 2026-12-22): the section-by-section table should start
  within the first screen, and long sample names should wrap, never widen the page.
- The tab bar is measured apart (`runs/phone/tabs.py` beside the seat's notes): no tab may be wider than the bar. The
  box probe above missed a 344 px tab in a 336 px bar, since it stayed inside the window (the curation side found it).
- `pipelines check-report` measures table widths at 1366, 1500 and 1920 px where Chromium is installed.
