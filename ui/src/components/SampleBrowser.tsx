import { createMemo, createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import {
  getCohorts,
  nameCurrentCohort,
  getStatus,
  listComparisons,
  listReports,
  listSamples,
  reportUrl,
  restorePreviousCohort,
  setCurrentCohort,
  startNewCohort,
  type CohortState,
  type ReportFile,
  type SampleInfo,
  type SampleListing,
} from "../api/client";
import { CohortStrip, CohortView } from "./CohortPanel";
import { Banner, Notice } from "./Fomantic";

// The one user directory a public demo serves (the API's PUBLIC_USER).
const PUBLIC_USER = "public";
// The user a local installation's samples go to when none is named (the MCP's and the CLI's default).
const DEFAULT_USER = "local";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function sampleTitle(sample: SampleInfo): string {
  return sample.label ? `${sample.label} (${sample.sample})` : sample.sample;
}

function reportSize(report: ReportFile): string {
  return report.size_bytes >= 1e6 ? `${(report.size_bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(report.size_bytes / 1e3)} kB`;
}

type SampleTab = "reports" | "prs" | "files";

// Reports a prediction model wrote (predictions/report.py names them after the model), listed apart from the
// genomic analysis reports.
const PREDICTION_REPORT = /variant_effects/i;
const CURRENT_APP = "uv run start";

/** New analysis: the runs a sample can start, each with one line saying what it gives; a run this interface cannot
 * start yet says where to start it, and on the public demo a prediction says why it is off. */
function NewAnalysisMenu(props: { readOnly: boolean }) {
  const [open, setOpen] = createSignal(false);
  return (
    <div class="new-analysis" onFocusOut={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
    }}>
      <button type="button" class="ui white button" aria-haspopup="menu" aria-expanded={open()} onClick={() => setOpen(!open())}>
        <i class="plus icon" aria-hidden="true" />
        New analysis
        <i class="dropdown icon" aria-hidden="true" />
      </button>
      <Show when={open()}>
        <div class="new-analysis-menu" role="menu">
          <button type="button" role="menuitem" class="new-analysis-item" disabled>
            <i class="tasks icon" aria-hidden="true" />
            <span>
              <b>Choose annotation modules</b>
              <small>
                {props.readOnly
                  ? "Turned off on this public demo: its reports were written beforehand."
                  : `Pick modules, run them, get a report. In the current app for now (${CURRENT_APP}).`}
              </small>
            </span>
          </button>
          <button type="button" role="menuitem" class="new-analysis-item" disabled>
            <i class="microchip icon" aria-hidden="true" />
            <span>
              <b>Run a prediction</b>
              <small>
                {props.readOnly
                  ? "Turned off on this public demo: a run holds a CPU for many minutes. Install locally to run one."
                  : `Score variants with a genome model. In the current app for now (${CURRENT_APP}).`}
              </small>
            </span>
          </button>
        </div>
      </Show>
    </div>
  );
}

function ReportItem(props: { sample: SampleInfo; report: ReportFile; prediction: boolean }) {
  return (
    <a class="item" href={reportUrl(props.sample, props.report)} target="_blank" rel="noopener">
      <i class={`large ${props.prediction ? "teal microchip" : "pink file alternate outline"} icon`} aria-hidden="true" />
      <div class="content">
        <div class="header">{props.report.name}</div>
        <div class="description">
          {dateFormat.format(new Date(props.report.modified_at))} · {reportSize(props.report)}
        </div>
      </div>
    </a>
  );
}

/** The main area with one sample selected (D5): the "Results for" banner as its header, then three tabs, in the
 * order people use them: Reports (what they came for, opened first), Polygenic scores, and Files (the technical
 * view). Each badge counts what its tab lists. */
function SampleView(props: { sample: SampleInfo; readOnly: boolean }) {
  const [tab, setTab] = createSignal<SampleTab>("reports");
  const [reports] = createResource(() => props.sample, listReports);
  const genomic = () => (reports() ?? []).filter((report) => !PREDICTION_REPORT.test(report.name));
  const predictions = () => (reports() ?? []).filter((report) => PREDICTION_REPORT.test(report.name));
  const tabButton = (id: SampleTab, icon: string, label: string, count: () => number | null, colour: string, title: string) => (
    <button type="button" role="tab" class="item" classList={{ active: tab() === id }} aria-selected={tab() === id}
            onClick={() => setTab(id)}>
      <i class={`${icon} icon`} aria-hidden="true" />
      {label}
      <Show when={count() !== null}>
        <span class={`ui mini circular ${colour} label`} title={title}>{count()}</span>
      </Show>
    </button>
  );
  return (
    <section class="view" aria-live="polite">
      <div class="banner">
        <i class="dna icon" aria-hidden="true" />
        <span>Results for <strong>{sampleTitle(props.sample)}</strong></span>
        <span class="spacer" />
        <NewAnalysisMenu readOnly={props.readOnly} />
      </div>
      <p class="view-meta">
        <span class="ui basic label"><i class="folder icon" aria-hidden="true" />Folder {props.sample.user}</span>
        <span class="ui basic label"><i class="dna icon" aria-hidden="true" />{props.sample.reference_genome}</span>
        <Show when={props.sample.sex}>
          <span class="ui basic label"><i class="user icon" aria-hidden="true" />{props.sample.sex}</span>
        </Show>
        <Show when={props.sample.license}>
          <span class="ui teal label"><i class="balance scale icon" aria-hidden="true" />licence {props.sample.license}</span>
        </Show>
      </p>
      <nav class="ui top attached tabular menu sample-tabs" role="tablist" aria-label="Sample views">
        {tabButton("reports", "file alternate outline", "Reports", () => props.sample.reports, "pink", "Reports written")}
        {tabButton("prs", "chart bar", "Polygenic scores", () => null, "orange", "")}
        {tabButton("files", "folder open outline", "Files", () => props.sample.annotated_modules.length, "grey", "Modules annotated")}
      </nav>
      <div class="ui bottom attached segment tab-body sample-tab-body">
        <Switch>
          <Match when={tab() === "reports"}>
            <Switch>
              <Match when={reports.error}>
                <Notice icon="exclamation circle" kind="negative">
                  <p>The reports could not be read: {String(reports.error.message)}</p>
                </Notice>
              </Match>
              <Match when={reports.loading}>
                <Notice icon="notched circle loading" kind="info"><p>Reading the reports…</p></Notice>
              </Match>
              <Match when={reports()?.length === 0}>
                <Notice icon="file alternate outline" kind="info">
                  <div class="header">No report yet</div>
                  <p>This sample has no report yet. A report is written when an analysis finishes: start one with New analysis.</p>
                </Notice>
              </Match>
              <Match when={reports()}>
                <Show when={genomic().length > 0}>
                  <div class="list-heading">Genomic analysis reports</div>
                  <div class="ui divided relaxed selection list">
                    <For each={genomic()}>{(report) => <ReportItem sample={props.sample} report={report} prediction={false} />}</For>
                  </div>
                </Show>
                <Show when={predictions().length > 0}>
                  <div class="list-heading">Prediction reports</div>
                  <div class="ui divided relaxed selection list">
                    <For each={predictions()}>{(report) => <ReportItem sample={props.sample} report={report} prediction={true} />}</For>
                  </div>
                </Show>
              </Match>
            </Switch>
          </Match>
          <Match when={tab() === "prs"}>
            <Notice icon="chart bar" kind="info">
              <div class="header">Polygenic scores are in the current app for now</div>
              <p>Scores computed for this sample are shown in its reports and in the current app ({CURRENT_APP}).</p>
            </Notice>
          </Match>
          <Match when={tab() === "files"}>
            <Show when={!props.sample.normalized}>
              <Notice icon="hourglass half" kind="warning">
                <div class="header">Not read yet</div>
                <p>This sample has not been read yet: it is analysed once its file is normalized.</p>
              </Notice>
            </Show>
            <Show
              when={props.sample.annotated_modules.length > 0}
              fallback={
                <Notice icon="info circle" kind="info">
                  <div class="header">No analysis yet</div>
                  <p>No module has been run on this sample yet.</p>
                </Notice>
              }
            >
              <div class="list-heading">Annotated by these modules</div>
              <div class="ui middle aligned divided relaxed list module-list">
                <For each={props.sample.annotated_modules}>
                  {(module) => (
                    <div class="item">
                      <i class="large green check circle icon" aria-hidden="true" />
                      <div class="content"><div class="header">{module}</div></div>
                    </div>
                  )}
                </For>
              </div>
            </Show>
          </Match>
        </Switch>
      </div>
    </section>
  );
}

/** The status label of a sample: what its files say, in plain words. */
function StatusLabel(props: { sample: SampleInfo }) {
  return (
    <Switch>
      <Match when={props.sample.annotated_modules.length > 0}>
        <span class="ui small green label" title="Read, and annotated by at least one module">annotated</span>
      </Match>
      <Match when={props.sample.normalized}>
        <span class="ui small blue label" title="The file was read and normalized; no module has run yet">read</span>
      </Match>
      <Match when={true}>
        <span class="ui small grey label" title="The file has not been normalized yet">not read yet</span>
      </Match>
    </Switch>
  );
}

/** Does a sample match the search text (its name, label, folder or aliases)? */
function matches(sample: SampleInfo, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [sample.sample, sample.label ?? "", sample.user, ...sample.aliases].some((text) => text.toLowerCase().includes(q));
}

/** The users whose samples are listed, sorted; the cohort belongs to one of them. */
function usersOf(listing: SampleListing | undefined): string[] {
  return [...new Set((listing?.samples ?? []).map((sample) => sample.user))].sort();
}

/** The app's shell (D5): a sidebar with the cohort on top and the samples below, grouped by folder; a main area
 * showing the selected sample's tabs, or the cohort's comparison once the cohort is opened. */
export default function SampleBrowser() {
  const [status] = createResource(getStatus);
  const [listing] = createResource(listSamples);
  const [selectedId, setSelectedId] = createSignal<string | null>(
    typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("sample"),
  );
  const [cohortOpen, setCohortOpen] = createSignal(false);
  const samples = () => (listing.error ? [] : (listing()?.samples ?? []));
  const selected = () => samples().find((sample) => sample.sample_id === selectedId());
  const select = (id: string) => {
    setSelectedId(id);
    setCohortOpen(false);
  };

  // The cohort is saved per user: the public user on the demo, else the one chosen (a single user is chosen for you).
  const readOnly = () => status()?.immutable_mode === true;
  // `?user=NAME` opens that user's cohort, `&cohort=open` opens it and `&sample=USER/SAMPLE` selects a sample, so a link (or a
  // screenshot) can name a view.
  const address = typeof window === "undefined" ? null : new URLSearchParams(window.location.search);
  const [chosenUser, setChosenUser] = createSignal<string | null>(address?.get("user") ?? null);
  if (address?.get("cohort") === "open") setCohortOpen(true);
  const users = createMemo(() => usersOf(listing.error ? undefined : listing()));
  const cohortUser = (): string | null => {
    if (status.loading || listing.loading) return null;
    if (readOnly()) return PUBLIC_USER;
    const chosen = chosenUser();
    if (chosen !== null) return chosen;
    return users().includes(DEFAULT_USER) || users().length === 0 ? DEFAULT_USER : users()[0];
  };
  const [cohorts, { mutate: setCohorts }] = createResource(cohortUser, getCohorts);
  const [comparisons, { refetch: refetchComparisons }] = createResource(cohortUser, listComparisons);
  const [busy, setBusy] = createSignal(false);
  const [cohortError, setCohortError] = createSignal<string | null>(null);
  const members = () => (cohorts.error ? [] : (cohorts()?.current ?? []));
  const [query, setQuery] = createSignal("");

  // Samples grouped by their folder (user), the cohort's folder first, each group in the listing's order.
  const groups = createMemo(() => {
    const byUser = new Map<string, SampleInfo[]>();
    for (const sample of samples()) {
      if (!matches(sample, query())) continue;
      byUser.set(sample.user, [...(byUser.get(sample.user) ?? []), sample]);
    }
    const first = cohortUser();
    return [...byUser.entries()]
      .sort(([a], [b]) => (a === first ? -1 : b === first ? 1 : a.localeCompare(b)))
      .map(([user, list]) => ({ user, samples: list }));
  });
  const addTitle = (sample: SampleInfo) => `Add ${sample.label ?? sample.sample} (${sample.user}) to the cohort`;

  const change = async (action: (user: string) => Promise<CohortState>) => {
    const user = cohortUser();
    if (user === null) return;
    setBusy(true);
    setCohortError(null);
    try {
      setCohorts(await action(user));
    } catch (error) {
      setCohortError(String((error as Error).message));
    } finally {
      setBusy(false);
    }
  };
  const add = (id: string) => change((user) => setCurrentCohort(user, [...members(), id]));
  const remove = (id: string) => change((user) => setCurrentCohort(user, members().filter((member) => member !== id)));

  // Public genomes configured for this installation and not on this machine yet (the old app's "Try a public genome").
  const publicGenomes = () => (listing.error ? [] : (listing()?.public_not_downloaded ?? []));

  return (
    <div class="app-shell">
      <aside class="sidebar" aria-label="Cohort and samples">
        <Show when={!readOnly() && users().length > 1}>
          <label class="user-choice">
            <i class="folder open icon" aria-hidden="true" />
            Folder{" "}
            <select class="ui compact dropdown" value={cohortUser() ?? ""} onChange={(event) => setChosenUser(event.currentTarget.value)}>
              <For each={users()}>{(user) => <option value={user}>{user}</option>}</For>
            </select>
          </label>
        </Show>
        {/* Always drawn, with its empty state, even before the samples answer or when there are none. */}
        <CohortStrip
          user={cohortUser() ?? ""}
          readOnly={readOnly()}
          cohorts={cohorts}
          samples={samples()}
          busy={busy() || cohortUser() === null}
          open={cohortOpen()}
          onOpen={() => setCohortOpen(true)}
          onRemove={remove}
          onNew={() => change(startNewCohort)}
          onRestore={() => change(restorePreviousCohort)}
          onName={(name) => change((user) => nameCurrentCohort(user, name))}
        />
        <Show when={cohortError()}>
          <div class="ui negative message">The cohort was not changed: {cohortError()}</div>
        </Show>
        <section class="ui segment side-section">
          <h2 class="ui header side-header">
            <i class="database icon" aria-hidden="true" />
            <div class="content">
              Samples <span class="ui circular label">{samples().length}</span>
            </div>
          </h2>
          <Show when={readOnly()}>
            <div class="ui warning message">
              <i class="lock icon" aria-hidden="true" /> This is a public demo: it shows public genomes only.
            </div>
          </Show>
          <Switch>
            <Match when={listing.error}>
              <Notice icon="plug" kind="negative">
                <p>
                  The API did not answer: {String(listing.error.message)}. Start it with <code>uv run pipelines api</code>.
                </p>
              </Notice>
            </Match>
            <Match when={listing.loading}>
              <Notice icon="notched circle loading" kind="info"><p>Reading the samples…</p></Notice>
            </Match>
            <Match when={samples().length === 0}>
              <Notice icon="info circle" kind="info"><p>No sample has been added to this installation yet.</p></Notice>
            </Match>
            <Match when={listing()}>
              <div class="ui fluid icon input search">
                <input
                  type="search"
                  placeholder="Search a name or folder"
                  aria-label="Search the samples"
                  value={query()}
                  onInput={(event) => setQuery(event.currentTarget.value)}
                />
                <i class="search icon" aria-hidden="true" />
              </div>
              <For each={groups()}>
                {(group) => (
                  <details class="sample-folder" open={query().trim() !== "" || group.user === cohortUser() || groups().length === 1}>
                    <summary>
                      <i class="folder icon" aria-hidden="true" />
                      {group.user}{" "}
                      <span class="ui mini circular label" title={`${group.samples.length} ${group.samples.length === 1 ? "sample" : "samples"}`}>
                        {group.samples.length}
                      </span>
                    </summary>
                    <ul class="rows">
                      <For each={group.samples}>
                        {(sample) => {
                          const isSelected = () => !cohortOpen() && sample.sample_id === selectedId();
                          const inCohort = () => members().includes(sample.sample_id);
                          return (
                            <li class="sample-card" classList={{ selected: isSelected() }}>
                              <div class="sample-card-head">
                                <button
                                  type="button"
                                  class="sample-select"
                                  aria-pressed={isSelected()}
                                  onClick={() => select(sample.sample_id)}
                                >
                                  <i class={`${isSelected() ? "chevron down" : "chevron right"} icon`} aria-hidden="true" />
                                  <span class="sample-name">
                                    <span class="sample-title">{sample.label ?? sample.sample}</span>
                                    <span class="sample-sub">
                                      {sample.reports} {sample.reports === 1 ? "report" : "reports"}
                                      <Show when={inCohort()}> · in the cohort</Show>
                                    </span>
                                  </span>
                                  <StatusLabel sample={sample} />
                                </button>
                                <Show when={!readOnly()}>
                                  <button
                                    type="button"
                                    class="ui small icon button add-button"
                                    classList={{ inverted: isSelected() }}
                                    title={addTitle(sample)}
                                    aria-label={addTitle(sample)}
                                    disabled={busy() || inCohort()}
                                    onClick={() => add(sample.sample_id)}
                                  >
                                    <i class={`${inCohort() ? "check" : "plus"} icon`} aria-hidden="true" />
                                  </button>
                                </Show>
                              </div>
                              <Show when={isSelected()}>
                                <div class="sample-card-body">
                                  <div class="sample-file">
                                    <i class="file alternate icon" aria-hidden="true" />
                                    {sample.sample}
                                    <Show when={sample.vcf_size_mb !== null}> · {sample.vcf_size_mb?.toFixed(1)} MB</Show>
                                  </div>
                                  <div class="meta-grid">
                                    <span class="meta-key">Folder:</span>
                                    <span>{sample.user}</span>
                                    <span class="meta-key">Genome:</span>
                                    <span>{sample.reference_genome}</span>
                                    <Show when={sample.sex}>
                                      <span class="meta-key">Sex:</span>
                                      <span>{sample.sex}</span>
                                    </Show>
                                    <span class="meta-key">Modules:</span>
                                    <span>{sample.annotated_modules.length}</span>
                                  </div>
                                  <Show when={sample.license}>
                                    <span class="ui mini label">
                                      <i class="balance scale icon" aria-hidden="true" />
                                      {sample.license}
                                    </span>
                                  </Show>
                                </div>
                              </Show>
                            </li>
                          );
                        }}
                      </For>
                    </ul>
                  </details>
                )}
              </For>
              <Show when={groups().length === 0}>
                <Notice icon="search" kind="info"><p>No sample matches “{query()}”.</p></Notice>
              </Show>
            </Match>
          </Switch>
          <Show when={publicGenomes().length > 0}>
            <div class="ui info message public-genomes">
              <div class="header">
                <i class="dna icon" aria-hidden="true" /> Try a public genome
              </div>
              <ul class="public-list">
                <For each={publicGenomes()}>
                  {(genome) => (
                    <li>
                      <span class="public-name">{genome.label}</span>
                      <span class="ui mini teal label" title={`Licence ${genome.license}`}>{genome.license}</span>
                      <a href={genome.zenodo_url} target="_blank" rel="noopener" title={`${genome.filename} on Zenodo`}>
                        <i class="external alternate icon" aria-hidden="true" />
                        Zenodo
                      </a>
                    </li>
                  )}
                </For>
              </ul>
              <p class="muted">Import them in the classic app (<code>uv run start</code>) for now.</p>
            </div>
          </Show>
        </section>
      </aside>
      <div class="main-area">
        <Switch
          fallback={
            <section class="view">
              <div class="banner">
                <i class="arrow left icon" aria-hidden="true" />
                <span>Start in the left panel: choose a sample, or open the cohort to compare its people.</span>
              </div>
            </section>
          }
        >
          <Match when={cohortOpen() && cohortUser()}>
            {(user) => (
              <CohortView
                user={user()}
                name={cohorts.error ? "" : (cohorts()?.current_name ?? "")}
                readOnly={readOnly()}
                members={members()}
                samples={samples()}
                comparisons={comparisons}
                onCompared={() => void refetchComparisons()}
              />
            )}
          </Match>
          <Match when={selected()}>{(sample) => <SampleView sample={sample()} readOnly={readOnly()} />}</Match>
        </Switch>
      </div>
    </div>
  );
}
