# The page bench

`scripts/ui_bench/bench.py` opens a page of the web UI in headless Chromium, runs a few steps on it, and says how
long each step took to show, how slowly `/api/status` answered meanwhile, and what the page showed at the end. It was
built by hand eight times during the demo's freeze (2026-12-16) and twice reported a result from a page that never
loaded; this version refuses to report anything once the page has not loaded.

## Two ways to run it

Starting `serve` from a worktree, opening a sample and its Polygenic scores tab, then stopping it. This is the
run of 2026-12-19, on Anton Kulaga's public genome, normalized and analysed in an earlier stack run whose data
folder and Dagster home it reuses (ready after 10 s, every step shown, the slowest ping 0.6 s on opening the sample):

```bash
uv run python scripts/ui_bench/bench.py run .worktrees/NAME --name prs \
  --data OUT --dagster-home OUT/dagster \
  --ready "completed" \
  --step "click:2026-12-19 06:28" --step "until:Normalized VCF Preview:60" \
  --step "click:Polygenic scores" --step "wait:60" \
  --shot prs.png --json prs.json
```

`completed` is the sample's status, read from Dagster after the page loads; the click names the sample by the time
the list shows (local time). The same steps against a server already running:

```bash
uv run python scripts/ui_bench/bench.py drive http://127.0.0.1:PORT/ --ready "completed" --step ...
```

`run` gives `serve` its own Dagster UI port, never 3005, which the person's own app may hold. It takes a worktree
with its own `.venv` (`uv sync` there first), never the shared checkout: the person's own
app may run there. Its Dagster home and log go under
`<cache>/ui-bench/<name>/`. Without `--data` it serves an empty data folder there, never the checkout's own data
folders, which may hold a private genome the page and its screenshot would show. `--data DIR` takes a folder
holding `output/`, `input/users/` and `interim/`, and `--dagster-home` the Dagster home that goes with it (its runs say
which samples are normalized and analysed). The first start builds the interface, about a
minute; `--boot-timeout` (default 900 s) bounds it.

## Steps

| Step | What it does |
|---|---|
| `click:TEXT` | clicks the visible element showing exactly TEXT, else a button or tab containing it, else the element with the shortest text containing it |
| `until:TEXT[:S]` | waits until the page shows TEXT, at most S seconds (default 60) |
| `gone:TEXT[:S]` | waits until the page no longer shows TEXT (a "building..." notice), at most S seconds |
| `wait:S` | waits S seconds |

After each step the bench keeps reading `/api/status` for `--settle` seconds (default 3), and then waits for the ping still
in flight, so a stall that a click starts is counted against that click even when it outlasts the settle. A ping
that spans two steps counts in both.

## What it reports

One line per step: whether it worked, when its text showed, the slowest `/api/status` answer during it, and any pings
that went unanswered for 60 s. `--max-ping S` also fails a step whose slowest answer took longer than S seconds:
without it a pause that ends in an answer passes, and the freeze the demo showed on 2026-12-16 was such a pause
(39 s on 4 cores). Then the start of the page's text. `--json` writes the same as JSON, and `--shot`
saves a screenshot of the whole page.

| Exit | Meaning |
|---|---|
| 0 | every step worked and every ping was answered |
| 1 | a step failed (its text never showed, or nothing showed the text to click), a ping went unanswered, or one took longer than `--max-ping` |
| 4 | not assessed: no Chromium, the server never answered `/api/status`, or the page never showed the `--ready` text |

On exit 4 no step runs and no timing is printed. Judge a freeze fix on the rendered page, not on `/api/status` alone: a
build that shows nothing also answers pings quickly. That is why `--ready` is required, and why it must be text the
app's state writes: the web UI's pages are prerendered, so their static text ("Try a public genome") is in the HTML
before any script runs and shows on a dead app too. The bench reads the page's HTML first and refuses such a
`--ready` text (exit 4). A sample's status ("completed") or a count works.

Tests: `tests/test_ui_bench.py`, against a small local page (one that loads, one that never does). The browser
tests skip where no Chromium is installed.

## Before a commit is named for the live site

Unit tests alone do not clear a commit for the public demo (desk #881: one named so made its freeze worse). Run the bench
on it first, on a copy of the site's data and as many processors as the site has, with the steps a visitor takes: open a
sample, its *Polygenic scores* tab, a report. Use `--max-ping 8`, so that a long pause which ends in an answer fails too.
Only exit 0 clears it.
