# The page bench

`scripts/ui_bench/bench.py` opens a page of the web UI in headless Chromium, runs a few steps on it, and says how
long each step took to show, how slowly `/api/status` answered meanwhile, and what the page showed at the end. It was
built by hand eight times during the demo's freeze (2026-12-16) and twice reported a result from a page that never
loaded; this version refuses to report anything once the page has not loaded.

## Two ways to run it

Against a server already running. These steps were run on 2026-12-28, on a server holding Anton Kulaga's and Livia
Zaharia's public genomes:

```bash
uv run python scripts/ui_bench/bench.py drive http://127.0.0.1:3007/ \
  --ready "2 samples on this machine" \
  --step "until:Anton & Livia:60" --step "click:Anton & Livia" --step "until:About cohort:60" \
  --step "click:Polygenic scores" --step "until:An example is read-only:60" \
  --max-ping 8 --shot scores.png --json scores.json
```

The sample count is written once the samples are read, and the example cohorts come a moment later, so wait for a
card with `until:` before clicking it.

The other way starts `serve` from a worktree, runs the steps and stops it. The options `--ready`, `--step`, `--shot`,
`--json` and `--max-ping` are the same:

```bash
uv run python scripts/ui_bench/bench.py run .worktrees/NAME --name scores \
  --data OUT --dagster-home OUT/dagster --ready "2 samples on this machine" --step ...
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
app's state writes: text that is already in the page's HTML
(its title) is there before any script runs and shows on a dead app too. The bench reads the page's HTML first and refuses such a
`--ready` text (exit 4). The count of samples on this machine works.

Tests: `tests/test_ui_bench.py`, against a small local page (one that loads, one that never does). The browser
tests skip where no Chromium is installed.

## Before a commit is named for the live site

Unit tests alone do not clear a commit for the public demo: one named so once hid 354 saved scores for 20 minutes, and
the fix named after it froze the page. `scripts/ui_bench/live_check.py` runs the commit on a copy of the site's data
first, as the public demo runs it (`serve --immutable`), on as many processors as the site has:

```bash
uv run python scripts/ui_bench/live_check.py .worktrees/NAME --site /path/to/copy/of/the/site --cpus 4
```

The folder holds the site's `output/public/` (each genome's results, reports and saved scores),
`output/registered_modules/`, the genomes in `input/users/public/`, and `interim/` and `dagster/` where they are at hand.
Only the public folders are read, into a copy of the check's own, so the folder stays as it was.

| It asks | It fails when |
|---|---|
| Is what the site holds still there? | a genome, a report, a comparison or a saved score is missing, does not open, or a score's percentile changed |
| Can a visitor change anything? | one of the server's writing routes, read from its own `/openapi.json`, answers anything but 403 |
| Does the page work, and stay quick? | a step of a visitor's path fails (each genome, its scores, the example cohort), or `/api/status` took over 8 s |
| Does the demo do its own work? | the comparison of the example cohort, which it writes by itself at its start, does not come or does not open |

It also reads back which processors the server really ran on. Exit 0 passes, 1 fails, 4 says that something could not
be assessed: no Chromium, a server that never started, or a folder with nothing to compare, such as no saved scores.
**Only 0 clears a commit for the site.** Tests: `tests/test_live_check.py`, each fault put into a small fake site and
named by the check.
