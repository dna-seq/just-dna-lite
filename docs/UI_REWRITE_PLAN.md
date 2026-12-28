# A TypeScript UI beside Reflex, then instead of it

Asked by Anton on 2026-12-20: Reflex costs us the extra complexity of Python compiled to React. This note proposes
an alternative UI on bun and TypeScript, the stack of [MitoAge](https://github.com/dna-seq/mitoage) (Astro 7,
SolidJS islands, d3, hyparquet reading Parquet in the browser, bun for scripts and builds), and a staged path to it.
The first part of stage 1 is built (see "Built so far"); the rest is a plan.

## What differs from MitoAge

MitoAge is a static site over a published dataset; it needs no server. Just-DNA-Lite is an application: it takes
uploads, starts Dagster runs, follows them, installs modules from a registry and scores PRS on demand. So the new UI
needs an HTTP API in front of the Python side. Most of that API exists already in a second form: the MCP server
(`just_dna_pipelines.lite_mcp`) exposes samples, modules, installs, background annotation jobs, results and module
validation, with its state on disk. The web UI's Dagster helpers (`webui.dagster_reads`, `webui.dagster_runs`) and the
report routes (`/api/report/...`) are the rest.

## Stages

Each stage ships on its own and leaves the Reflex UI working.

1. **One API.** A FastAPI app (`just_dna_lite.api`) over the functions the MCP server and the Reflex state already
   call: samples (list, upload, delete), runs (start, status as server-sent events, logs), outputs and reports, modules
   and the registry, PRS (catalog search, compute, results). It is the MCP server's logic behind HTTP routes, with an
   OpenAPI schema from which the TypeScript client is generated. `uv run start` serves it next to Reflex. Tests are
   plain HTTP tests, which the Reflex state never had.
2. **A read-only UI.** An Astro + Solid app in `ui/` (bun, TypeScript), built to static files that the API serves:
   the sample list, reports, annotation tables paged in the browser with hyparquet (range requests on the parquet the
   API serves), the module catalog. Read-only first, because reading carries none of Reflex's hard parts (locks,
   background events, compute workers, fork safety).
3. **Actions.** Upload, start analysis, run progress, module install and publish, and the Predictions tab. Long work
   stays in the Python worker processes; the UI only calls the API and listens to events.
4. **PRS.** The trait and score pickers, the results grid, ancestry and the comparison, against just-prs's Python API
   through stage 1's routes.
5. **Reflex retired.** Once the new UI covers what people use, `webui/` and its pins (`reflex==0.12.0`,
   `granian<2.8.6`, the Reflex component packages) leave the workspace. The immutable demo serves the static build.

## Built so far

**Stage 1, the MCP server's surface over HTTP** (`just_dna_lite.api`, 2026-12-21). `uv run pipelines api` (or
`python -m just_dna_lite.api`) serves it on `127.0.0.1:3007`; `JUST_DNA_API_PORT` and `JUST_DNA_API_HOST` or
`--port` and `--host` move it. `uv run start` starts it. The schema is at `/openapi.json`, with a page
to try the routes at `/docs`.

| Route | What it answers | MCP tool behind it |
|-------|-----------------|--------------------|
| `GET /api/status` | the checkout, its folders, counts, whether it is a public demo | `status` |
| `GET /api/samples` | genomes, and public genomes not downloaded yet | `list_samples` |
| `GET /api/samples/{user}/{sample}/reports` | a sample's HTML reports, newest first | none (files) |
| `GET /api/reports/{user}/{sample}/{name}` | one report, byte for byte | none (files) |
| `GET /api/modules` | discovered modules | `list_modules` |
| `POST /api/modules/install` | copy a compiled module in | `install_module` |
| `DELETE /api/modules/{name}` | remove such a copy | `uninstall_module` |
| `POST /api/annotations` | start a job; 202 with the job | `start_annotation` |
| `GET /api/jobs` | recent jobs | `list_jobs` |
| `GET /api/jobs/{id}` | one job | `get_job` |
| `GET /api/jobs/{id}/events` | the job as server-sent events until it ends | `wait_for_job` |
| `POST /api/jobs/{id}/cancel` | stop a job | `cancel_job` |
| `GET /api/jobs/{id}/results` | what each genome's run wrote | `get_results` |
| `GET /api/jobs/{id}/modules/{module}/validation` | the module's checks over the job | `validate_module` |
| `GET /api/jobs/{id}/modules/{module}/rows` | per-genome rows | `get_variant_rows` |

- The routes call the MCP's own functions, so a job started over HTTP is the same `job.json` and worker process
  as one started through the MCP. A refusal by the MCP (`ToolError`) is a 400 with its text; a job that does not
  exist is a 404.
- The event stream sends a `job` event (the body of `GET /api/jobs/{id}`) at the start and on every change, a
  comment line on a poll with no change, and one `end` event when the job is no longer queued or running. It reads
  the job file once a second.
- In immutable (public demo) mode every route that changes something answers 403 with the reason: starting an
  annotation, installing or removing a module, canceling a job, re-running discovery. Reading is limited to the
  `public` user's samples and reports. **Starting an analysis of a public genome is refused too**, where the Reflex
  UI allows it; stage 3 has to decide how the demo starts one (which samples, how many at once).
- Report routes take plain path components only, and a link inside a reports folder that leads out of it is not
  served. The report is served as written: the analytics tag and the "Local model" button that the Reflex backend
  adds while serving are not added here yet.
- Not built yet of stage 1: uploads and deletion of samples, run logs, output parquets, the registry, PRS, and the
  generated TypeScript client. Tests: `tests/test_api.py`.

**Stage 2, a first read-only page** (`ui/`, 2026-12-21): Astro 7 with one SolidJS island, bun, TypeScript 7, as in
MitoAge. It lists the samples and, for the chosen one, its reports, each opening in a new tab from the API.

- Develop: `uv run pipelines api` in one terminal, `bun install` and `bun run dev` in `ui/` in another; the dev
  server passes `/api` on to the API (`JUST_DNA_API_PORT` if it was moved). `bun run check` is `tsc --noEmit`
  (`astro check` does not run on TypeScript 7), so `.astro` files are not type-checked.
- Build: `bun run build` writes `ui/dist/` (not committed). The API serves a build at `/` when it finds one there
  or at `$JUST_DNA_UI_DIST`; without one it serves the routes alone.
- The API types in `ui/src/api/client.ts` are written by hand for the four routes the page reads; generating them
  from `/openapi.json` is still to do.
- Not checked in a browser: the cluster it was built on has none. The build, the type check, and the built page's
  files and requests against a running API were checked.

## Two UIs side by side, held to the same behaviour

Anton, 2026-12-20: keep both UIs running in parallel for a while, with feature parity checked by a headless browser
doing the same actions in each, and a separate command for each.

- **Two commands** (until 2026-12-28, when the new UI became `uv run start` and the old one `uv run start-old`:
  docs/DECISIONS.md, D21). `uv run start` keeps the Reflex UI; `uv run start-next` starts the same Dagster, API and MCP
  stack with the new UI instead. Both read and write the same data folders, so a sample uploaded in one shows in the
  other. The demo can run either.
- **One parity suite, two drivers.** Each user journey is written once, as steps a person takes and what they must
  then see: open a sample, start an analysis, follow it to the end, open its report, search a table, open a row's
  details, compute a PRS score, install a module from the catalog, run a comparison. A driver per UI turns the steps
  into clicks in headless Chromium (Playwright); the journey then asserts the same observable outcome in both: the
  run Dagster recorded, the files written, the report's content (checked by `check-report`), the module installed,
  the numbers shown. A journey passes when both UIs reach the same outcome; a step the new UI lacks is marked
  missing, so the suite is also the parity checklist.
- **Under load too.** The same journeys run while a heavy Dagster job occupies the server, which is where Reflex
  broke; the suite records each step's time in each UI, so "more responsive" is a measurement, not an impression.
- **PRS looks and answers the same.** The PRS journeys click through traits as a person does (search a trait, select it,
  select its scores, change the grouping and the ancestry) and compare each step's outcome: the same scores listed,
  the same percentiles and risk labels, the same curated "higher score means" text. Each step also takes a screenshot
  in both UIs at the same window size; the pair goes into the suite's report side by side, with a pixel difference
  over the panels a person reads, so a layout drift is seen, not only a wrong number (Anton, 2026-12-20).
- **Retiring the old UI** waits until every journey passes in the new UI, under load, for a stretch of releases.

## Cohorts in the sample panel

Anton, 2026-12-21 (on the live demo's sample list): a cohort below the samples. Built the same day, then moved above the samples as a strip of chips, the samples grouped by folder (Anton's pick of layout A after a review with mockups, 2026-12-21: the cohort sat about 2,700 pixels down a 32-sample list). Clicking a sample adds it to the
current cohort, a minus removes it, and clicking the cohort opens its analysis as tabs (the comparison report of
RM20, `pipelines compare-report`, is the same view). By default there is a current cohort and the previous one is
kept. In the new UI this is the sample panel's state (a list of sample ids, saved with the user's data so both UIs
see it); the comparison is computed by the API from the members' existing annotations, and refuses, or flags, a
module whose version differs between members. It is built in the new UI, not in Reflex.

## A separate PRS UI library first?

Recommendation: no separate library first. Build the PRS screens inside the new UI, as their own folder of
components (`ui/src/prs/`), and extract a package only when a second app needs them. Today prs-ui has two users, the
standalone `prs-ui` app and this one; a TypeScript port would need its own backend for the standalone case, which is
stage 1's work done twice. Extracting later costs a move; extracting first freezes an interface before anything has
used it. If the standalone PRS app matters on its own, it can reuse stage 1's PRS routes by running the same API
with only those routes mounted.

## Strong points

- No Python compiled to React: about a third of the web UI rules in `CLAUDE.md` exist only because of Reflex (state
  locks, `background=True` events, compute workers to keep Polars off the event loop, per-visitor grid slots, the
  SSR bundle patch, the Granian deadlock pin). A plain API and a static UI have none of these.
- Typed from end to end: the client is generated from the API schema, and `tsc` checks the UI.
- Fast development: Vite reloads in milliseconds; Reflex recompiles the app.
- Static output: the UI and the public demo are files, so the demo can be served by any web server, and reports can
  later become Solid pages reading their run manifest.
- Browser-side tables: hyparquet pages a large parquet by range requests, replacing the grid paging that had to be
  made O(page) on the server.
- One stack with MitoAge: d3 charts and components can be shared.
- The API is useful on its own: scripts, other apps and tests can call it.

## Weak points and costs

- Two languages: contributors need TypeScript as well as Python, and every screen crosses the API.
- The API is real work: uploads of large VCFs, job progress, errors with their reasons, and the immutable mode's
  refusals all have to be designed as HTTP, where Reflex hid them in state.
- Parity takes time: the Reflex UI has many screens (samples, outputs, reports, PRS workbench, modules, registry,
  predictions, local model), and both UIs run side by side until the last stage.
- prs-ui's Python grid logic is not reused; its behaviour is re-implemented.
- End users must not need bun: a locked-down Windows blocks unsigned executables (see "Running" in `CLAUDE.md`), so
  the UI is built once, in CI or before a release, and shipped as static files inside the Python package. Only
  developers run bun.
- Accessibility, keyboard use and the existing design rules (`docs/DESIGN.md`) have to be carried over by hand.

## Order of the first work

Stage 1 first, as it pays off even if the UI never changes: one tested API over what the MCP server already does.
Then stage 2's report and table views, which are where most visitors spend their time.
