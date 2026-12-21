import { createMemo, createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import {
  changeCohort,
  createCohort,
  deleteCohort,
  getStatus,
  listCohorts,
  listComparisons,
  listSamples,
  type Cohort,
  type CohortChange,
  type SampleInfo,
  type SampleListing,
} from "../api/client";
import { CohortCard, cohortTitle, CohortView, type ExampleCohort } from "./CohortPanel";
import { Notice } from "./Fomantic";
import { SampleView } from "./SampleView";

// The one user directory a public demo serves (the API's PUBLIC_USER).
const PUBLIC_USER = "public";
// The user a local installation's samples go to when none is named (the MCP's and the CLI's default).
const DEFAULT_USER = "local";
const EXAMPLE_KEY = "public-genomes";

/** What the main area shows; `?cohort=ID`, `?example=KEY`, `?sample=USER/SAMPLE` and `?page=samples` name it. */
type View =
  | { kind: "none" }
  | { kind: "cohort"; id: string }
  | { kind: "example"; key: string }
  | { kind: "sample"; id: string }
  | { kind: "editor" };

function viewFromAddress(address: URLSearchParams | null): View {
  if (address === null) return { kind: "none" };
  const cohort = address.get("cohort");
  if (cohort) return { kind: "cohort", id: cohort };
  const example = address.get("example");
  if (example) return { kind: "example", key: example };
  const sample = address.get("sample");
  if (sample) return { kind: "sample", id: sample };
  if (address.get("page") === "samples") return { kind: "editor" };
  return { kind: "none" };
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

/** The users whose samples are listed, sorted; the cohorts belong to one of them. */
function usersOf(listing: SampleListing | undefined): string[] {
  return [...new Set((listing?.samples ?? []).map((sample) => sample.user))].sort();
}

/** The example cohort of the public genomes this installation is configured with: each one on this machine (the
 * copy in `user`'s folder first) and each still to download. None when no public genome is configured. */
function exampleCohort(listing: SampleListing | undefined, user: string | null): ExampleCohort | null {
  if (listing === undefined) return null;
  const byLabel = new Map<string, SampleInfo>();
  for (const sample of listing.samples) {
    if (!sample.label) continue;
    const seen = byLabel.get(sample.label);
    if (seen === undefined || (sample.user === user && seen.user !== user)) byLabel.set(sample.label, sample);
  }
  const members = [...byLabel.values()].map((sample) => sample.sample_id);
  if (members.length === 0 && listing.public_not_downloaded.length === 0) return null;
  return { key: EXAMPLE_KEY, name: "Public genomes", members, missing: listing.public_not_downloaded };
}

/** The Sample editor: every sample on this machine, grouped by folder, with a search; a click opens a sample. It
 * replaces the long sample list the sidebar held (docs/ui_mockups/cohort_open.html). */
function SampleEditor(props: { samples: SampleInfo[]; firstUser: string | null; onOpen: (id: string) => void }) {
  const [query, setQuery] = createSignal("");
  const groups = createMemo(() => {
    const byUser = new Map<string, SampleInfo[]>();
    for (const sample of props.samples) {
      if (!matches(sample, query())) continue;
      byUser.set(sample.user, [...(byUser.get(sample.user) ?? []), sample]);
    }
    const first = props.firstUser;
    return [...byUser.entries()]
      .sort(([a], [b]) => (a === first ? -1 : b === first ? 1 : a.localeCompare(b)))
      .map(([user, list]) => ({ user, samples: list }));
  });
  return (
    <section class="view">
      <div class="banner">
        <i class="database icon" aria-hidden="true" />
        <span>Samples on this machine <strong>{props.samples.length}</strong></span>
      </div>
      <div class="ui fluid icon input search">
        <input type="search" placeholder="Search a name or folder" aria-label="Search the samples" value={query()}
               onInput={(event) => setQuery(event.currentTarget.value)} />
        <i class="search icon" aria-hidden="true" />
      </div>
      <For each={groups()}>
        {(group) => (
          <details class="sample-folder" open={query().trim() !== "" || group.user === props.firstUser || groups().length === 1}>
            <summary>
              <i class="folder icon" aria-hidden="true" />
              {group.user}{" "}
              <span class="ui mini circular label">{group.samples.length}</span>
            </summary>
            <ul class="rows editor-rows">
              <For each={group.samples}>
                {(sample) => (
                  <li class="sample-card">
                    <div class="sample-card-head">
                      <button type="button" class="sample-select" onClick={() => props.onOpen(sample.sample_id)}>
                        <i class="chevron right icon" aria-hidden="true" />
                        <span class="sample-name">
                          <span class="sample-title">{sample.label ?? sample.sample}</span>
                          <span class="sample-sub">
                            {sample.sample} · {sample.reference_genome} · {sample.reports} {sample.reports === 1 ? "report" : "reports"}
                          </span>
                        </span>
                        <StatusLabel sample={sample} />
                      </button>
                    </div>
                  </li>
                )}
              </For>
            </ul>
          </details>
        )}
      </For>
      <Show when={groups().length === 0}>
        <Notice icon="search" kind="info"><p>No sample matches “{query()}”.</p></Notice>
      </Show>
    </section>
  );
}

/** The app's shell (D5; the cohort layout Anton approved, 2026-12-21, docs/ui_mockups/cohort_open.html): a sidebar
 * with New cohort, the user's cohorts, the example cohorts and the Sample editor button; a main area showing the open
 * cohort, a sample, or the Sample editor. */
export default function SampleBrowser() {
  const [status] = createResource(getStatus);
  const [listing] = createResource(listSamples);
  const address = typeof window === "undefined" ? null : new URLSearchParams(window.location.search);
  const [view, setView] = createSignal<View>(viewFromAddress(address));
  const [chosenUser, setChosenUser] = createSignal<string | null>(address?.get("user") ?? null);
  const samples = () => (listing.error ? [] : (listing()?.samples ?? []));
  const readOnly = () => status()?.immutable_mode === true;
  const users = createMemo(() => usersOf(listing.error ? undefined : listing()));
  const cohortUser = (): string | null => {
    if (status.loading || listing.loading) return null;
    if (readOnly()) return PUBLIC_USER;
    const chosen = chosenUser();
    if (chosen !== null) return chosen;
    return users().includes(DEFAULT_USER) || users().length === 0 ? DEFAULT_USER : users()[0];
  };
  const [cohorts, { mutate: setCohorts, refetch: refetchCohorts }] = createResource(cohortUser, listCohorts);
  const [comparisons, { refetch: refetchComparisons }] = createResource(cohortUser, listComparisons);
  const [error, setError] = createSignal<string | null>(null);
  const myCohorts = () => (cohorts.error ? [] : (cohorts()?.cohorts ?? []));
  const example = createMemo(() => exampleCohort(listing.error ? undefined : listing(), cohortUser()));
  const openCohort = () => {
    const v = view();
    return v.kind === "cohort" ? myCohorts().find((c) => c.cohort_id === v.id) : undefined;
  };
  const openSample = () => {
    const v = view();
    return v.kind === "sample" ? samples().find((s) => s.sample_id === v.id) : undefined;
  };

  // Keep the address in step with the view, so a link (or a screenshot) names it.
  const show = (next: View) => {
    setView(next);
    if (typeof window === "undefined") return;
    const params = new URLSearchParams();
    const user = chosenUser();
    if (user) params.set("user", user);
    if (next.kind === "cohort") params.set("cohort", next.id);
    if (next.kind === "example") params.set("example", next.key);
    if (next.kind === "sample") params.set("sample", next.id);
    if (next.kind === "editor") params.set("page", "samples");
    window.history.replaceState(null, "", `${window.location.pathname}${params.size ? `?${params}` : ""}`);
  };

  const guard = async <T,>(action: () => Promise<T>, what: string): Promise<T | null> => {
    setError(null);
    try {
      return await action();
    } catch (failure) {
      setError(`${what}: ${String((failure as Error).message)}`);
      return null;
    }
  };
  const replace = (changed: Cohort) => {
    const list = cohorts();
    if (list) setCohorts({ ...list, cohorts: list.cohorts.map((c) => (c.cohort_id === changed.cohort_id ? changed : c)) });
  };
  const newCohort = async (name = "", members: string[] = []) => {
    const user = cohortUser();
    if (user === null) return;
    const made = await guard(() => createCohort(user, name, members), "The cohort was not made");
    if (made) {
      await refetchCohorts();
      show({ kind: "cohort", id: made.cohort_id });
    }
  };
  const change = async (cohort: Cohort, c: CohortChange): Promise<boolean> => {
    const user = cohortUser();
    if (user === null) return false;
    const changed = await guard(() => changeCohort(user, cohort.cohort_id, c), "The cohort was not changed");
    if (changed) replace(changed);
    return changed !== null;
  };
  const remove = async (cohort: Cohort) => {
    const user = cohortUser();
    if (user === null) return;
    const done = await guard(async () => { await deleteCohort(user, cohort.cohort_id); return true; }, "The cohort was not deleted");
    if (done) {
      await refetchCohorts();
      show({ kind: "none" });
    }
  };

  const toDownload = () => example()?.missing.length ?? 0;
  return (
    <div class="app-shell">
      <aside class="sidebar cohort-sidebar" aria-label="Cohorts and samples">
        <Show when={!readOnly() && users().length > 1}>
          <label class="user-choice">
            <i class="folder open icon" aria-hidden="true" />
            Folder{" "}
            <select class="ui compact dropdown" value={cohortUser() ?? ""} onChange={(event) => setChosenUser(event.currentTarget.value)}>
              <For each={users()}>{(user) => <option value={user}>{user}</option>}</For>
            </select>
          </label>
        </Show>
        <Show when={!readOnly()}>
          <button type="button" class="ui teal button new-cohort" disabled={cohortUser() === null} onClick={() => void newCohort()}>
            <i class="plus icon" aria-hidden="true" />
            New cohort
          </button>
        </Show>
        <Show when={readOnly()}>
          <div class="ui warning message">
            <i class="lock icon" aria-hidden="true" /> This is a public demo: it shows public genomes only.
          </div>
        </Show>
        <Show when={error()}>
          <div class="ui negative message">{error()}</div>
        </Show>
        <Show when={!readOnly()}>
          <div class="side-group">My cohorts</div>
          <Switch>
            <Match when={cohorts.error}>
              <div class="ui negative message">The cohorts could not be read: {String(cohorts.error.message)}</div>
            </Match>
            <Match when={cohorts.loading || cohortUser() === null}>
              <p class="muted">Reading the cohorts…</p>
            </Match>
            <Match when={myCohorts().length === 0}>
              <p class="muted">No cohort yet. <b>New cohort</b> starts one; add samples to it on its About tab.</p>
            </Match>
            <Match when={true}>
              <For each={myCohorts()}>
                {(cohort) => (
                  <CohortCard
                    title={cohortTitle(cohort, samples())}
                    subtitle={`${cohort.members.length} ${cohort.members.length === 1 ? "person" : "people"}`}
                    icon={cohort.members.length === 1 ? "user" : "users"}
                    selected={view().kind === "cohort" && (view() as { id: string }).id === cohort.cohort_id}
                    toDownload={0}
                    onOpen={() => show({ kind: "cohort", id: cohort.cohort_id })}
                  />
                )}
              </For>
            </Match>
          </Switch>
        </Show>
        <Show when={example()}>
          {(ex) => (
            <>
              <div class="side-group">Example cohorts</div>
              <CohortCard
                title={ex().name}
                subtitle={`${ex().members.length + ex().missing.length} people · ${[...new Set([
                  ...ex().members.map((id) => samples().find((s) => s.sample_id === id)?.license ?? ""),
                  ...ex().missing.map((g) => g.license),
                ].filter(Boolean))].join(" and ")}`}
                icon="users"
                selected={view().kind === "example"}
                toDownload={ex().missing.length}
                onOpen={() => show({ kind: "example", key: ex().key })}
              />
            </>
          )}
        </Show>
        <div class="side-spacer" />
        <div class="side-editor">
          <button type="button" class="ui basic button" classList={{ active: view().kind === "editor" }}
                  onClick={() => show({ kind: "editor" })}>
            <i class="edit outline icon" aria-hidden="true" />
            Sample editor
          </button>
          <small>
            {samples().length} {samples().length === 1 ? "sample" : "samples"} on this machine
            <Show when={toDownload() > 0}>, {toDownload()} waiting to download</Show>
          </small>
        </div>
      </aside>
      <div class="main-area">
        <Switch
          fallback={
            <section class="view">
              <div class="banner">
                <i class="arrow left icon" aria-hidden="true" />
                <span>Start in the left panel: open a cohort, start a new one, or open the Sample editor.</span>
              </div>
              <Show when={listing.error}>
                <Notice icon="plug" kind="negative">
                  <p>The API did not answer: {String(listing.error?.message)}. Start it with <code>uv run pipelines api</code>.</p>
                </Notice>
              </Show>
            </section>
          }
        >
          <Match when={view().kind === "editor"}>
            <SampleEditor samples={samples()} firstUser={cohortUser()} onOpen={(id) => show({ kind: "sample", id })} />
          </Match>
          <Match when={openSample()} keyed>
            {(sample) => <SampleView sample={sample} readOnly={readOnly()} />}
          </Match>
          <Match when={openCohort()?.cohort_id} keyed>
            {(_id) => (
              <CohortView
                user={cohortUser() ?? ""}
                cohort={openCohort() ?? null}
                readOnly={readOnly()}
                samples={samples()}
                comparisons={comparisons}
                onChange={(c) => { const cohort = openCohort(); return cohort ? change(cohort, c) : Promise.resolve(false); }}
                onDelete={() => { const cohort = openCohort(); if (cohort) void remove(cohort); }}
                onOpenSample={(id) => show({ kind: "sample", id })}
                onCompared={() => void refetchComparisons()}
                onAdopt={() => undefined}
              />
            )}
          </Match>
          <Match when={view().kind === "example" && example()} keyed>
            {(ex) => (
              <CohortView
                user={cohortUser() ?? ""}
                cohort={null}
                example={ex}
                readOnly={readOnly()}
                samples={samples()}
                comparisons={comparisons}
                onChange={() => Promise.resolve(false)}
                onDelete={() => undefined}
                onOpenSample={(id) => show({ kind: "sample", id })}
                onCompared={() => void refetchComparisons()}
                onAdopt={() => void newCohort(ex.name, ex.members)}
              />
            )}
          </Match>
        </Switch>
      </div>
    </div>
  );
}
