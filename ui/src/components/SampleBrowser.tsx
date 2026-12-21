import { createMemo, createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import {
  getCohorts,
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

type SampleTab = "analysis" | "reports";

/** The main area with one sample selected (D5): its tabs. Analysis lists the modules its latest run annotated;
 * Reports lists the reports written for it. Polygenic scores and Predictions join as their API routes land. */
function SampleView(props: { sample: SampleInfo }) {
  const [tab, setTab] = createSignal<SampleTab>("analysis");
  const [reports] = createResource(() => props.sample, listReports);
  return (
    <section class="view" aria-live="polite">
      <header class="view-head">
        <h2>
          {sampleTitle(props.sample)} <span class="mode-badge">One sample</span>
        </h2>
        <p class="row-meta">
          Folder {props.sample.user} · {props.sample.reference_genome}
          <Show when={props.sample.sex}> · {props.sample.sex}</Show>
          <Show when={props.sample.license}> · licence {props.sample.license}</Show>
        </p>
      </header>
      <nav class="tabs" role="tablist" aria-label="Sample views">
        <button type="button" role="tab" class="tab" classList={{ active: tab() === "analysis" }}
                aria-selected={tab() === "analysis"} onClick={() => setTab("analysis")}>
          Analysis
        </button>
        <button type="button" role="tab" class="tab" classList={{ active: tab() === "reports" }}
                aria-selected={tab() === "reports"} onClick={() => setTab("reports")}>
          Reports <span class="tab-count">{props.sample.reports}</span>
        </button>
      </nav>
      <div class="tab-body">
        <Switch>
          <Match when={tab() === "analysis"}>
            <Show when={!props.sample.normalized}>
              <p class="notice">This sample has not been read yet: it is analysed once its file is normalized.</p>
            </Show>
            <Show
              when={props.sample.annotated_modules.length > 0}
              fallback={<p class="notice">No module has been run on this sample yet.</p>}
            >
              <h3>Modules annotated</h3>
              <ul class="rows">
                <For each={props.sample.annotated_modules}>
                  {(module) => (
                    <li class="module-row">
                      <span class="row-title">{module}</span>
                    </li>
                  )}
                </For>
              </ul>
            </Show>
          </Match>
          <Match when={tab() === "reports"}>
            <Switch>
              <Match when={reports.error}>
                <p class="notice error">The reports could not be read: {String(reports.error.message)}</p>
              </Match>
              <Match when={reports.loading}>
                <p class="notice">Reading the reports…</p>
              </Match>
              <Match when={reports()?.length === 0}>
                <p class="notice">This sample has no report yet. A report is written when an analysis finishes.</p>
              </Match>
              <Match when={reports()}>
                <ul class="rows">
                  <For each={reports()}>
                    {(report) => (
                      <li>
                        <a class="row" href={reportUrl(props.sample, report)} target="_blank" rel="noopener">
                          <span class="row-title">{report.name}</span>
                          <span class="row-meta">
                            {dateFormat.format(new Date(report.modified_at))} · {reportSize(report)}
                          </span>
                        </a>
                      </li>
                    )}
                  </For>
                </ul>
              </Match>
            </Switch>
          </Match>
        </Switch>
      </div>
    </section>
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
  // A cohort holds one folder's samples: another folder's + says how to switch.
  const addTitle = (sample: SampleInfo) =>
    sample.user === cohortUser()
      ? `Add ${sample.sample_id} to the cohort`
      : `The cohort is of folder ${cohortUser()}; choose ${sample.user} above to add this sample`;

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

  return (
    <div class="app-shell">
      <aside class="sidebar" aria-label="Cohort and samples">
        <Show when={!readOnly() && users().length > 1}>
          <label class="user-choice">
            Folder{" "}
            <select value={cohortUser() ?? ""} onChange={(event) => setChosenUser(event.currentTarget.value)}>
              <For each={users()}>{(user) => <option value={user}>{user}</option>}</For>
            </select>
          </label>
        </Show>
        <Show when={cohortUser()}>
          {(user) => (
            <CohortStrip
              user={user()}
              readOnly={readOnly()}
              cohorts={cohorts}
              samples={samples()}
              busy={busy()}
              open={cohortOpen()}
              onOpen={() => setCohortOpen(true)}
              onRemove={remove}
              onNew={() => change(startNewCohort)}
              onRestore={() => change(restorePreviousCohort)}
            />
          )}
        </Show>
        <Show when={cohortError()}>
          <p class="notice error">The cohort was not changed: {cohortError()}</p>
        </Show>
        <section class="side-section">
          <h2>Samples</h2>
          <Show when={readOnly()}>
            <p class="notice">This is a public demo: it shows public genomes only.</p>
          </Show>
          <Switch>
            <Match when={listing.error}>
              <p class="notice error">
                The API did not answer: {String(listing.error.message)}. Start it with <code>uv run pipelines api</code>.
              </p>
            </Match>
            <Match when={listing.loading}>
              <p class="notice">Reading the samples…</p>
            </Match>
            <Match when={samples().length === 0}>
              <p class="notice">No sample has been added to this installation yet.</p>
            </Match>
            <Match when={listing()}>
              <input
                class="search"
                type="search"
                placeholder="Search a name or folder"
                aria-label="Search the samples"
                value={query()}
                onInput={(event) => setQuery(event.currentTarget.value)}
              />
              <For each={groups()}>
                {(group) => (
                  <details class="folder" open={query().trim() !== "" || group.user === cohortUser() || groups().length === 1}>
                    <summary>
                      {group.user}{" "}
                      <span class="heading-meta">
                        · {group.samples.length} {group.samples.length === 1 ? "sample" : "samples"}
                      </span>
                    </summary>
                    <ul class="rows">
                      <For each={group.samples}>
                        {(sample) => (
                          <li class="member">
                            <button
                              type="button"
                              class="row"
                              aria-pressed={!cohortOpen() && sample.sample_id === selectedId()}
                              onClick={() => select(sample.sample_id)}
                            >
                              <span class="row-title">{sample.label ?? sample.sample}</span>
                              <span class="row-meta">
                                {sample.reports} {sample.reports === 1 ? "report" : "reports"}
                                <Show when={!sample.normalized}> · not read yet</Show>
                                <Show when={members().includes(sample.sample_id)}> · in the cohort</Show>
                              </span>
                            </button>
                            <Show when={!readOnly()}>
                              <button
                                type="button"
                                class="icon-button"
                                title={addTitle(sample)}
                                aria-label={addTitle(sample)}
                                disabled={busy() || members().includes(sample.sample_id) || sample.user !== cohortUser()}
                                onClick={() => add(sample.sample_id)}
                              >
                                +
                              </button>
                            </Show>
                          </li>
                        )}
                      </For>
                    </ul>
                  </details>
                )}
              </For>
              <Show when={groups().length === 0}>
                <p class="notice">No sample matches “{query()}”.</p>
              </Show>
            </Match>
          </Switch>
        </section>
      </aside>
      <div class="main-area">
        <Switch fallback={<section class="view placeholder">Choose a sample, or open the cohort to compare its people.</section>}>
          <Match when={cohortOpen() && cohortUser()}>
            {(user) => (
              <CohortView
                user={user()}
                readOnly={readOnly()}
                members={members()}
                samples={samples()}
                comparisons={comparisons}
                onCompared={() => void refetchComparisons()}
              />
            )}
          </Match>
          <Match when={selected()}>{(sample) => <SampleView sample={sample()} />}</Match>
        </Switch>
      </div>
    </div>
  );
}
