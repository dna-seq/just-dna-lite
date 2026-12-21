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
import CohortPanel from "./CohortPanel";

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

function Reports(props: { sample: SampleInfo }) {
  const [reports] = createResource(() => props.sample, listReports);
  return (
    <section class="panel" aria-live="polite">
      <h2>Reports of {sampleTitle(props.sample)}</h2>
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
    </section>
  );
}

/** The users whose samples are listed, sorted; the cohort belongs to one of them. */
function usersOf(listing: SampleListing | undefined): string[] {
  return [...new Set((listing?.samples ?? []).map((sample) => sample.user))].sort();
}

export default function SampleBrowser() {
  const [status] = createResource(getStatus);
  const [listing] = createResource(listSamples);
  const [selectedId, setSelectedId] = createSignal<string | null>(null);
  const selected = () => listing()?.samples.find((sample) => sample.sample_id === selectedId());

  // The cohort is saved per user: the public user on the demo, else the one chosen (a single user is chosen for you).
  const readOnly = () => status()?.immutable_mode === true;
  // `?user=NAME` opens that user's cohort, so a link (or a screenshot) can name it.
  const userFromAddress = typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("user");
  const [chosenUser, setChosenUser] = createSignal<string | null>(userFromAddress);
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
    <div class="browser">
      <div class="column">
      <section class="panel">
        <h2>Samples</h2>
        <Show when={status()?.immutable_mode}>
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
          <Match when={listing()?.samples.length === 0}>
            <p class="notice">No sample has been added to this installation yet.</p>
          </Match>
          <Match when={listing()}>
            <ul class="rows">
              <For each={listing()?.samples}>
                {(sample) => (
                  <li class="member">
                    <button
                      type="button"
                      class="row"
                      aria-pressed={sample.sample_id === selectedId()}
                      onClick={() => setSelectedId(sample.sample_id)}
                    >
                      <span class="row-title">{sampleTitle(sample)}</span>
                      <span class="row-meta">
                        {sample.user} · {sample.reference_genome} · {sample.reports}{" "}
                        {sample.reports === 1 ? "report" : "reports"}
                        <Show when={!sample.normalized}> · not analysed yet</Show>
                      </span>
                    </button>
                    <Show when={!readOnly()}>
                      <button
                        type="button"
                        class="icon-button"
                        title={`Add ${sample.sample_id} to the cohort`}
                        aria-label={`Add ${sample.sample_id} to the cohort`}
                        disabled={busy() || members().includes(sample.sample_id)}
                        onClick={() => add(sample.sample_id)}
                      >
                        +
                      </button>
                    </Show>
                  </li>
                )}
              </For>
            </ul>
          </Match>
        </Switch>
      </section>
      <Show when={!readOnly() && users().length > 1}>
        <label class="user-choice">
          Cohort of user{" "}
          <select value={cohortUser() ?? ""} onChange={(event) => setChosenUser(event.currentTarget.value)}>
            <For each={users()}>{(user) => <option value={user}>{user}</option>}</For>
          </select>
        </label>
      </Show>
      <Show when={cohortError()}>
        <p class="notice error">The cohort was not changed: {cohortError()}</p>
      </Show>
      <Show when={cohortUser()}>
        {(user) => (
          <CohortPanel
            user={user()}
            readOnly={readOnly()}
            cohorts={cohorts}
            comparisons={comparisons}
            samples={listing()?.samples ?? []}
            busy={busy()}
            onRemove={remove}
            onNew={() => change(startNewCohort)}
            onRestore={() => change(restorePreviousCohort)}
            onCompared={() => void refetchComparisons()}
          />
        )}
      </Show>
      </div>
      <Show when={selected()} fallback={<section class="panel placeholder">Choose a sample to see its reports.</section>}>
        {(sample) => <Reports sample={sample()} />}
      </Show>
    </div>
  );
}
