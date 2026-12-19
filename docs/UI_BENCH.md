# The page bench

`scripts/ui_bench/bench.py` opens a page of the web UI in headless Chromium, runs a few steps on it, and says how
long each step took to show, how slowly `/ping` answered meanwhile, and what the page showed at the end. It was
built by hand eight times during the demo's freeze (2026-12-16) and twice reported a result from a page that never
loaded; this version refuses to report anything once the page has not loaded.

## Two ways to run it

Against a server that is already running (the live site, or a stack you started yourself):

```bash
uv run python scripts/ui_bench/bench.py drive http://127.0.0.1:3920/ \
  --ready "Try a public genome" \
  --step "click:2026-12-19 04:59" --step "click:PRS" --step "until:Restored:90" \
  --shot prs.png --json prs.json
```

Starting `serve` from a checkout first, then stopping it:

```bash
uv run python scripts/ui_bench/bench.py run .worktrees/NAME --cpus 4 --data DATA_DIR \
  --ready "Try a public genome" --step "click:PRS" --step "until:Restored:90"
```

`run` takes a worktree with its own `.venv` (`uv sync` there first), never the shared checkout: `serve` deletes
the checkout's `webui/.web`, and the person's own app may run there. Its Dagster home and log go under
`<cache>/ui-bench/<name>/`. Without `--data` it serves an empty data folder there, never the checkout's own data
folders, which may hold a private genome the page and its screenshot would show. `--data DIR` takes a folder
holding `output/`, `input/users/` and `interim/`. The first start builds the frontend, which can take about ten
minutes; `--boot-timeout` (default 900 s) bounds it.

## Steps

| Step | What it does |
|---|---|
| `click:TEXT` | clicks the visible element showing TEXT: a button or tab first, then the element with the shortest text |
| `until:TEXT[:S]` | waits until the page shows TEXT, at most S seconds (default 60) |
| `wait:S` | waits S seconds |

After each step the bench keeps reading `/ping` for `--settle` seconds (default 3), so a stall that a click starts
is counted against that click.

## What it reports

One line per step: whether it worked, when its text showed, the slowest `/ping` answer during it, and any pings
that went unanswered for 60 s. Then the start of the page's text. `--json` writes the same as JSON, and `--shot`
saves a screenshot of the whole page.

| Exit | Meaning |
|---|---|
| 0 | every step worked and every ping was answered |
| 1 | a step failed (its text never showed, or nothing showed the text to click), or a ping went unanswered |
| 4 | not assessed: no Chromium, the server never answered `/ping`, or the page never showed the `--ready` text |

On exit 4 no step runs and no timing is printed. Judge a freeze fix on the rendered page, not on `/ping` alone: a
build that shows nothing also answers pings quickly. That is why `--ready` is required.

Tests: `tests/test_ui_bench.py`, against a small local page (one that loads, one that never does). The browser
tests skip where no Chromium is installed.
