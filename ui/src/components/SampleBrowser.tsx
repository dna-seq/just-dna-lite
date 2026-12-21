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
  type CohortList as CohortListing,
  type SampleInfo,
  type SampleListing,
} from "../api/client";
import { CohortList, CohortView, cohortTitle } from "./CohortPanel";
import { Notice } from "./Fomantic";
import { SampleView } from "./SampleView";

// The one user directory a public demo serves (the API's PUBLIC_USER).
const PUBLIC_USER = "public";
// The user a local installation's samples go to when none is named (the MCP's and the CLI's default).
const DEFAULT_USER = "local";

const DISCLAIMER =
  "This tool is not a medical device. For research and educational purposes only. Do not use for diagnostic or medical decisions.";

/** What the main area shows: a sample, a cohort, one of the app's pages, or nothing yet. */
type View =
  | { kind: "sample"; id: string }
  | { kind: "cohort"; id: string }
  | { kind: "page"; page: "catalog" | "faq" }
  | { kind: "none" };

/** The view an address names: `?sample=USER/SAMPLE`, `?cohort=ID` or `?page=catalog|faq`. */
function viewFromAddress(address: URLSearchParams | null): View {
  const sample = address?.get("sample");
  if (sample) return { kind: "sample", id: sample };
  const cohort = address?.get("cohort");
  if (cohort) return { kind: "cohort", id: cohort };
  const page = address?.get("page");
  if (page === "catalog" || page === "faq") return { kind: "page", page };
  return { kind: "none" };
}

/** A page of the app this interface does not have yet: what it is, and where it is today. */
function PageView(props: { page: "catalog" | "faq" }) {
  const title = () => (props.page === "catalog" ? "Module Catalog" : "Frequently asked questions");
  return (
    <section class="view">
      <div class="banner">
        <i class={`${props.page === "catalog" ? "book" : "help circle"} icon`} aria-hidden="true" />
        <span><strong>{title()}</strong></span>
      </div>
      <Notice icon="hourglass half" kind="info">
        <div class="header">Not in the new interface yet</div>
        <p>
          {props.page === "catalog"
            ? "Browsing and installing modules from the module store opens here once the API serves it."
            : "The questions and answers open here once the API serves them."}{" "}
          Until then, open it in the classic app (<code>uv run start</code>).
        </p>
      </Notice>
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

/** The app's shell (Anton, 2026-12-21: "simply do not have upper tabs and have just right sidebar and content and no
 * upper menu"): a sidebar with the logo strip, the cohorts, the samples grouped by folder, and the Module Catalog and
 * FAQ at the bottom; a main area showing whichever of them was clicked. */
export default function SampleBrowser() {
  const [status] = createResource(getStatus);
  const [listing] = createResource(listSamples);
  const address = typeof window === "undefined" ? null : new URLSearchParams(window.location.search);
  const [view, setView] = createSignal<View>(viewFromAddress(address));
  const samples = () => (listing.error ? [] : (listing()?.samples ?? []));
  const open = (next: View) => {
    setView(next);
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    for (const key of ["sample", "cohort", "page"]) params.delete(key);
    if (next.kind === "sample") params.set("sample", next.id);
    if (next.kind === "cohort") params.set("cohort", next.id);
    if (next.kind === "page") params.set("page", next.page);
    window.history.replaceState(null, "", `${window.location.pathname}${params.size ? `?${params}` : ""}`);
  };
  const selectedSample = () => {
    const current = view();
    return current.kind === "sample" ? samples().find((sample) => sample.sample_id === current.id) : undefined;
  };

  // Cohorts are saved per user: the public user on the demo, else the one chosen (a single user is chosen for you).
  const readOnly = () => status()?.immutable_mode === true;
  const [chosenUser, setChosenUser] = createSignal<string | null>(address?.get("user") ?? null);
  const users = createMemo(() => usersOf(listing.error ? undefined : listing()));
  const cohortUser = (): string | null => {
    if (status.loading || listing.loading) return null;
    if (readOnly()) return PUBLIC_USER;
    const chosen = chosenUser();
    if (chosen !== null) return chosen;
    return users().includes(DEFAULT_USER) || users().length === 0 ? DEFAULT_USER : users()[0];
  };
  const [cohorts, { mutate: setCohorts }] = createResource(cohortUser, listCohorts);
  const [comparisons, { refetch: refetchComparisons }] = createResource(cohortUser, listComparisons);
  const [busy, setBusy] = createSignal(false);
  const [cohortError, setCohortError] = createSignal<string | null>(null);
  const cohortList = () => (cohorts.error ? [] : (cohorts()?.cohorts ?? []));
  const openCohort = (): Cohort | undefined => {
    const current = view();
    return current.kind === "cohort" ? cohortList().find((cohort) => cohort.cohort_id === current.id) : undefined;
  };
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

  /** Run a cohort change, then put its answer into the list without reading the whole list again. */
  const change = async (action: (user: string) => Promise<(list: CohortListing) => CohortListing>) => {
    const user = cohortUser();
    if (user === null) return;
    setBusy(true);
    setCohortError(null);
    try {
      const update = await action(user);
      setCohorts((list) => update(list ?? { cohorts: [], updated_at: null }));
    } catch (error) {
      setCohortError(String((error as Error).message));
    } finally {
      setBusy(false);
    }
  };
  const replaceIn = (cohort: Cohort) => (list: CohortListing) => ({
    ...list,
    cohorts: list.cohorts.map((c) => (c.cohort_id === cohort.cohort_id ? cohort : c)),
  });
  const newCohort = () =>
    change(async (user) => {
      const cohort = await createCohort(user, "", []);
      open({ kind: "cohort", id: cohort.cohort_id });
      return (list) => ({ ...list, cohorts: [cohort, ...list.cohorts] });
    });
  const changeOpen = (patch: { name?: string; members?: string[] }) => {
    const cohort = openCohort();
    if (cohort) void change(async (user) => replaceIn(await changeCohort(user, cohort.cohort_id, patch)));
  };
  const deleteOpen = () => {
    const cohort = openCohort();
    if (!cohort) return;
    void change(async (user) => {
      await deleteCohort(user, cohort.cohort_id);
      open({ kind: "none" });
      return (list) => ({ ...list, cohorts: list.cohorts.filter((c) => c.cohort_id !== cohort.cohort_id) });
    });
  };
  const addToOpen = (id: string) => {
    const cohort = openCohort();
    if (cohort && !cohort.members.includes(id)) changeOpen({ members: [...cohort.members, id] });
  };

  // Public genomes configured for this installation and not on this machine yet (the old app's "Try a public genome").
  const publicGenomes = () => (listing.error ? [] : (listing()?.public_not_downloaded ?? []));
  const pageOpen = (page: "catalog" | "faq") => {
    const current = view();
    return current.kind === "page" && current.page === page;
  };

  return (
    <div class="app-shell">
      <aside class="sidebar" aria-label="Cohorts, samples and pages">
        <div class="side-brand">
          <a class="side-home" href="/" title="just-dna-lite">
            <img src="/images/just_dna_seq.jpg" alt="" />
            <span>just-dna-lite</span>
          </a>
          <span class="ui mini red label" title={DISCLAIMER}>RUO</span>
          <Show when={readOnly()}>
            <span class="ui mini yellow label" title="A public demo: it shows public genomes only.">Demo</span>
          </Show>
        </div>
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
        <CohortList
          readOnly={readOnly()}
          cohorts={cohorts}
          samples={samples()}
          busy={busy() || cohortUser() === null}
          openId={openCohort()?.cohort_id ?? null}
          onOpen={(id) => open({ kind: "cohort", id })}
          onNew={() => void newCohort()}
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
                          const isSelected = () => selectedSample()?.sample_id === sample.sample_id;
                          const inOpen = () => openCohort()?.members.includes(sample.sample_id) ?? false;
                          const addTitle = () =>
                            `Add ${sample.label ?? sample.sample} to ${openCohort() ? cohortTitle(samples(), openCohort() as Cohort) : "the cohort"}`;
                          return (
                            <li class="sample-card" classList={{ selected: isSelected() }}>
                              <div class="sample-card-head">
                                <button
                                  type="button"
                                  class="sample-select"
                                  aria-pressed={isSelected()}
                                  onClick={() => open({ kind: "sample", id: sample.sample_id })}
                                >
                                  <i class={`${isSelected() ? "chevron down" : "chevron right"} icon`} aria-hidden="true" />
                                  <span class="sample-name">
                                    <span class="sample-title">{sample.label ?? sample.sample}</span>
                                    <span class="sample-sub">
                                      {sample.reports} {sample.reports === 1 ? "report" : "reports"}
                                      <Show when={inOpen()}> · in cohort</Show>
                                    </span>
                                  </span>
                                  <StatusLabel sample={sample} />
                                </button>
                                {/* With a cohort open, the plus adds the sample to it. */}
                                <Show when={!readOnly() && openCohort()}>
                                  <button
                                    type="button"
                                    class="ui small icon button add-button"
                                    title={addTitle()}
                                    aria-label={addTitle()}
                                    disabled={busy() || inOpen()}
                                    onClick={() => addToOpen(sample.sample_id)}
                                  >
                                    <i class={`${inOpen() ? "check" : "plus"} icon`} aria-hidden="true" />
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
        <nav class="side-pages" aria-label="Pages">
          <button type="button" class="side-page" classList={{ active: pageOpen("catalog") }} aria-pressed={pageOpen("catalog")}
                  onClick={() => open({ kind: "page", page: "catalog" })}>
            <i class="book icon" aria-hidden="true" />
            Module Catalog
          </button>
          <button type="button" class="side-page" classList={{ active: pageOpen("faq") }} aria-pressed={pageOpen("faq")}
                  onClick={() => open({ kind: "page", page: "faq" })}>
            <i class="help circle icon" aria-hidden="true" />
            FAQ
          </button>
        </nav>
      </aside>
      <div class="main-area">
        <Switch
          fallback={
            <section class="view">
              <div class="banner">
                <i class="arrow left icon" aria-hidden="true" />
                <span>Start in the left panel: open a cohort to compare its people, or choose a sample.</span>
              </div>
            </section>
          }
        >
          <Match when={openCohort()}>
            {(cohort) => (
              <CohortView
                user={cohortUser() ?? ""}
                cohort={cohort()}
                readOnly={readOnly()}
                busy={busy()}
                samples={samples()}
                comparisons={comparisons}
                onCompared={() => void refetchComparisons()}
                onChange={changeOpen}
                onDelete={deleteOpen}
              />
            )}
          </Match>
          <Match when={selectedSample()}>{(sample) => <SampleView sample={sample()} />}</Match>
          <Match when={view().kind === "page" ? (view() as { page: "catalog" | "faq" }).page : undefined}>
            {(page) => <PageView page={page()} />}
          </Match>
        </Switch>
      </div>
    </div>
  );
}
