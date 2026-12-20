# The page bench

`scripts/ui_bench/bench.py` opens a page of the web UI in headless Chromium, runs a few steps on it, and says how
long each step took to show, how slowly `/ping` answered meanwhile, and what the page showed at the end. It was
built by hand eight times during the demo's freeze (2026-12-16) and twice reported a result from a page that never
loaded; this version refuses to report anything once the page has not loaded.

## Two ways to run it

Starting `serve` from a worktree, opening a sample and its Polygenic Risk Scores tab, then stopping it. This is the
run of 2026-12-19, on Anton Kulaga's public genome, normalized and analysed in an earlier stack run whose data
folder and Dagster home it reuses (ready after 10 s, every step shown, the slowest ping 0.6 s on opening the sample):

```bash
uv run python scripts/ui_bench/bench.py run .worktrees/NAME --name prs \
  --data OUT --dagster-home OUT/dagster \
  --ready "completed" \
  --step "click:2026-12-19 06:28" --step "until:Normalized VCF Preview:60" \
  --step "click:Polygenic Risk Scores" --step "wait:60" \
  --shot prs.png --json prs.json
```

`completed` is the sample's status, read from Dagster after the page loads; the click names the sample by the time
the list shows (local time). The same steps against a server already running:

```bash
uv run python scripts/ui_bench/bench.py drive http://127.0.0.1:PORT/ --ready "completed" --step ...
```

`run` gives `serve` its own Dagster UI port, never 3005, which the person's own app may hold. It takes a worktree
with its own `.venv` (`uv sync` there first), never the shared checkout: `serve` deletes
the checkout's `webui/.web`, and the person's own app may run there. Its Dagster home and log go under
`<cache>/ui-bench/<name>/`. Without `--data` it serves an empty data folder there, never the checkout's own data
folders, which may hold a private genome the page and its screenshot would show. `--data DIR` takes a folder
holding `output/`, `input/users/` and `interim/`, and `--dagster-home` the Dagster home that goes with it (its runs say
which samples are normalized and analysed). The first start builds the frontend, which can take about ten
minutes; `--boot-timeout` (default 900 s) bounds it. On a busy machine that build's prerender can time out
("Prerender: Request failed for /: The operation was aborted due to timeout"), and `serve` exits: the bench says so
(exit 4, with the log's path), and a second run usually builds.

## Steps

| Step | What it does |
|---|---|
| `click:TEXT` | clicks the visible element showing exactly TEXT, else a button or tab containing it, else the element with the shortest text containing it |
| `until:TEXT[:S]` | waits until the page shows TEXT, at most S seconds (default 60) |
| `gone:TEXT[:S]` | waits until the page no longer shows TEXT (a "building..." notice), at most S seconds |
| `wait:S` | waits S seconds |

After each step the bench keeps reading `/ping` for `--settle` seconds (default 3), and then waits for the ping still
in flight, so a stall that a click starts is counted against that click even when it outlasts the settle. A ping
that spans two steps counts in both.

## What it reports

One line per step: whether it worked, when its text showed, the slowest `/ping` answer during it, and any pings
that went unanswered for 60 s. `--max-ping S` also fails a step whose slowest answer took longer than S seconds:
without it a pause that ends in an answer passes, and the freeze the demo showed on 2026-12-16 was such a pause
(39 s on 4 cores). Then the start of the page's text. `--json` writes the same as JSON, and `--shot`
saves a screenshot of the whole page.

| Exit | Meaning |
|---|---|
| 0 | every step worked and every ping was answered |
| 1 | a step failed (its text never showed, or nothing showed the text to click), a ping went unanswered, or one took longer than `--max-ping` |
| 4 | not assessed: no Chromium, the server never answered `/ping`, or the page never showed the `--ready` text |

On exit 4 no step runs and no timing is printed. Judge a freeze fix on the rendered page, not on `/ping` alone: a
build that shows nothing also answers pings quickly. That is why `--ready` is required, and why it must be text the
app's state writes: the web UI's pages are prerendered, so their static text ("Try a public genome") is in the HTML
before any script runs and shows on a dead app too. The bench reads the page's HTML first and refuses such a
`--ready` text (exit 4). A sample's status ("completed") or a count works.

Tests: `tests/test_ui_bench.py`, against a small local page (one that loads, one that never does). The browser
tests skip where no Chromium is installed.

## Before a commit is named for the live site

`scripts/ui_bench/live_check.py` runs before any commit is named for the public demo (desk #881): f3d8eed was named
on unit tests alone and made the freeze worse, and after the next restart a version gate hid the 354 saved scores
for about 20 minutes. It checks the commit against one sample's saved scores from the site.

```bash
JUST_DNA_PIPELINES_CACHE_DIR=/just-dna-cache \
uv run python scripts/ui_bench/live_check.py .worktrees/NAME --running SITE_COMMIT \
  --scores SITE_ROWS/SIMHIFQTILQ.hard-filtered/prs_results.json --stored-tag "TAG" \
  --base OUT --sample anonymous/antonkulaga --open completed
```

- **The gates**, in the tree's own interpreter: is TAG, the `format_version` of the sample's newest `prs_results`
  event on the site, in the tree's `READABLE_FORMATS`, and are its installed prs-ui and just-prs a pair in
  `REVIEWED_LIBRARIES`? Without `--stored-tag` it takes the tag the running commit writes (its `PRS_ROW_FORMAT`, or
  before that its locked library versions) and says the gates were not assessed: rows written before that commit
  may carry another tag.
- **The page**: a fresh copy of the base's sample folder, the sample's own input file (`input/users/USER/` or
  `input/USER/`, named after the sample; never another person's) and the Dagster home under
  `<cache>/ui-bench/live-check/`, with the site's rows as the sample's `prs_results.json`, indexed by a
  `prs_results` event carrying TAG and read back by the tree's own checkpoint code. Then `serve` from the tree on its
  first `--cpus` cores (4, as the site has; the cores of every server process are read back while it runs, and a
  server not held to them is not assessed) and the steps: open the sample, wait for its preview, open Polygenic Risk
  Scores, wait for "Restored N PRS result(s)" (N the rows the site's file shows), then for text only the built results
  grid shows (`--expect`, default "Higher percentile means" and "Higher = ": the restore message is set before the
  grid and the summary are built, so on its own it passes a build whose views never come), wait until "Preparing the
  summary" is gone, and watch 60 s more.
- **A step fails over `--max-ping`**, default 8 s. Good builds read 0.5 to 0.6 s on 4 cores on a quiet machine, and
  1.85 s (134 rows) and 2.73 s (220 rows) at load averages of 55 to 65 on 16 cores; the bad one paused 25 to 85 s.
  A critic pass proposed 3 s before the loaded readings were taken. The load average is printed beside the readings,
  never used to decide.
- **Which sample**: the larger, Livia Zaharia's 220 saved scores (the 39 s pause was measured with 220). The app
  lists samples under the user `anonymous`; the only base here that holds one is a stack run of Anton Kulaga's
  genome, so her rows go on his sample. The restore does not check whose rows they are, and the page's cost is the
  rows'.

Exit 0 both halves passed, 1 either failed, 4 not assessed (a half could not run, or `--gates-only`, which never
clears a commit). Only a 0 clears a commit for the site. A worktree has no `.env`, so name the cache folder as above;
`~/.cache/just-dna-pipelines` is a file on this machine that keeps caches off the home disk. A start on a busy machine
can be killed by `serve`'s own watchdog (six failed `/ping` probes) or time out in its prerender: exit 4, run again.

Tests: `tests/test_live_check.py` (the tag a commit writes, each gate, the saved scores read back by the real
checkpoint code, the data copy, the exit codes) and the `--max-ping` case in `tests/test_ui_bench.py`.
