import { createEffect, createMemo, createResource, createSignal, For, Match, on, Show, Switch } from "solid-js";
import { SpeciesIcon } from "./SpeciesIcon";
import {
  addExampleCohort,
  changeCohort,
  createCohort,
  deleteCohort,
  deleteSample,
  listModules,
  getStatus,
  listCohorts,
  listExampleCohorts,
  listComparisons,
  listSamples,
  type Cohort,
  type CohortChange,
  type SampleInfo,
  type SampleListing,
  buildText,
  startWaitingReadings,
} from "../api/client";
import { CohortCard, cohortTitle, CohortView, samplesWord } from "./CohortPanel";
import { Notice } from "./Fomantic";
import { SampleDetailsForm, type DetailsDraft } from "./SampleDetailsForm";
import { FamilyLabel } from "./KinshipTab";
import { kindOf } from "./jobWords";
import { readingOf, readingWords, runsOf, useJobs, waitsForConversionData } from "./jobsFeed";
import { SampleSources } from "./SampleSources";
import { SampleView } from "./SampleView";
import { ConversionData } from "./ConversionData";
import { MissingModules } from "./MissingModules";
import { StartView } from "./StartView";

// The one user directory a public demo serves (the API's PUBLIC_USER).
const PUBLIC_USER = "public";
// The user a local installation's samples go to when none is named (the MCP's and the CLI's default).
const DEFAULT_USER = "local";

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
  const feed = useJobs();
  const reading = () => readingOf(feed.jobs(), props.sample.sample_id, props.sample.normalized);
  return (
    <Switch>
      <Match when={reading()?.state === "failed"}>
        <Show when={!waitsForConversionData(reading())} fallback={<span class="ui small orange label" title={readingWords(reading(), false) ?? undefined}>waits for conversion data</span>}>
          <span class="ui small red label" title={readingWords(reading(), props.sample.normalized) ?? undefined}>could not be normalized</span>
        </Show>
      </Match>
      <Match when={reading()?.state === "paused"}>
        <span class="ui small grey label" title="Resume it on the sample's Files tab"><i class="pause icon" aria-hidden="true" />paused</span>
      </Match>
      <Match when={reading()}>
        <span class="ui small teal label" title={readingWords(reading(), props.sample.normalized) ?? undefined}>
          <i class="sync alternate loading icon" aria-hidden="true" />{reading()?.state === "reading" ? "normalizing" : "waiting to be normalized"}
        </span>
      </Match>
      <Match when={runsOf(feed.jobs(), [props.sample.sample_id])[0]}>
        {(job) => (
          <span class="ui small teal label" title="A run for this sample: open it, Analysis runs">
            <i class="sync alternate loading icon" aria-hidden="true" />{kindOf(job()).words.toLowerCase()}{job().status === "queued" ? ", waiting" : ""}
          </span>
        )}
      </Match>
      <Match when={props.sample.annotated_modules.length > 0}>
        <span class="ui small green label" title="Read, and annotated by at least one module">annotated</span>
      </Match>
      <Match when={props.sample.normalized}>
        <span class="ui small blue label" title="The file is normalized; no module has run yet">normalized</span>
      </Match>
      <Match when={true}>
        <span class="ui small grey label" title="It starts by itself, or with the first analysis">not normalized yet</span>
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

/** The Sample editor: every sample on this machine, grouped by folder, with a search; a click opens a sample. It
 * replaces the long sample list the sidebar held (docs/ui_mockups/cohort_open.html). */
function SampleEditor(props: {
  samples: SampleInfo[];
  firstUser: string | null;
  readOnly: boolean;
  onOpen: (id: string) => void;
  onChanged: () => void;
}) {
  const [query, setQuery] = createSignal("");
  const [busy, setBusy] = createSignal<string | null>(null);
  const [note, setNote] = createSignal<{ kind: "positive" | "negative"; text: string } | null>(null);
  const [detailsOpen, setDetailsOpen] = createSignal<ReadonlySet<string>>(new Set());
  const [detailsSaved, setDetailsSaved] = createSignal<string | null>(null);
  // Unsaved details by sample id, kept here so a search or a list refresh that rebuilds a row keeps what was typed.
  const [drafts, setDrafts] = createSignal<ReadonlyMap<string, DetailsDraft>>(new Map());
  const draftOf = (id: string): DetailsDraft => drafts().get(id) ?? {};
  const setDraft = (id: string, draft: DetailsDraft) => {
    const next = new Map(drafts());
    if (Object.keys(draft).length === 0) next.delete(id); else next.set(id, draft);
    setDrafts(next);
  };
  const toggleDetails = (id: string) => {
    const next = new Set(detailsOpen());
    if (!next.delete(id)) next.add(id);
    setDetailsOpen(next);
  };
  // An upload goes to the folder chosen in the sidebar (`local` on a fresh installation).
  const folder = () => props.firstUser ?? "local";
  const remove = async (sample: SampleInfo) => {
    if (!window.confirm(`Remove ${sample.label ?? sample.sample} (${sample.user}) from this machine? Its reports and results stay; a cohort that names it shows it as not here any more.`)) return;
    setNote(null);
    setBusy(sample.sample_id);
    try {
      await deleteSample(sample);
      setNote({ kind: "positive", text: `Removed ${sample.sample} from ${sample.user}. Its reports stay in its folder.` });
      props.onChanged();
    } catch (error) {
      setNote({ kind: "negative", text: `${sample.sample} was not removed: ${String((error as Error).message)}` });
    } finally {
      setBusy(null);
    }
  };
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
      <Show when={!props.readOnly}>
        <SampleSources folder={folder()} onPlaced={async () => { props.onChanged(); return ` to ${folder()}`; }} />
      </Show>
      <Show when={note()}>
        {(n) => <div class={`ui ${n().kind} message`}>{n().text}</div>}
      </Show>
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
                        <SpeciesIcon id={sample.species_id} label={sample.species || (sample.species_id === "homo_sapiens" ? "Human (no species given)" : null)} size={30} />
                        <span class="sample-name">
                          <span class="sample-title">{sample.label ?? sample.sample}</span>
                          <span class="sample-sub">
                            {[sample.sample, sample.species, buildText(sample), `${sample.reports} ${sample.reports === 1 ? "report" : "reports"}`].filter(Boolean).join(" · ")}
                          </span>
                        </span>
                        <FamilyLabel sample={sample} />
                        <StatusLabel sample={sample} />
                      </button>
                      <button type="button" class="ui mini basic button editor-details"
                              classList={{ active: detailsOpen().has(sample.sample_id) }}
                              aria-expanded={detailsOpen().has(sample.sample_id)}
                              title={`Who ${sample.sample} is from, and how it was taken`}
                              onClick={() => toggleDetails(sample.sample_id)}>
                        <i class="id card outline icon" aria-hidden="true" />Details
                      </button>
                      <Show when={!props.readOnly}>
                        <button type="button" class="ui mini basic icon button editor-delete" disabled={busy() !== null}
                                classList={{ loading: busy() === sample.sample_id }}
                                title={`Remove ${sample.sample} from this machine`} aria-label={`Remove ${sample.sample} from this machine`}
                                onClick={() => void remove(sample)}>
                          <i class="trash alternate outline icon" aria-hidden="true" />
                        </button>
                      </Show>
                    </div>
                    <Show when={detailsOpen().has(sample.sample_id)}>
                      <SampleDetailsForm sample={sample} readOnly={props.readOnly} samples={props.samples}
                                         justSaved={detailsSaved() === sample.sample_id && !drafts().has(sample.sample_id)}
                                         draft={draftOf(sample.sample_id)}
                                         onDraft={(draft) => { setDraft(sample.sample_id, draft); if (Object.keys(draft).length) setDetailsSaved(null); }}
                                         onSaved={() => { setDetailsSaved(sample.sample_id); props.onChanged(); }} />
                    </Show>
                  </li>
                )}
              </For>
            </ul>
          </details>
        )}
      </For>
      <Show when={groups().length === 0}>
        <Show when={query().trim()} fallback={
          <Notice icon="database" kind="info"><p>No sample on this machine yet. Upload a VCF or import one from Zenodo above.</p></Notice>
        }>
          <Notice icon="search" kind="info"><p>No sample matches “{query()}”.</p></Notice>
        </Show>
      </Show>
    </section>
  );
}

/** The app's shell (D5; the cohort layout Anton approved, 2026-12-21, docs/ui_mockups/cohort_open.html): a sidebar
 * with New cohort, the user's cohorts, the example cohorts and the Sample editor button; a main area showing the open
 * cohort, a sample, or the Sample editor. */
export default function SampleBrowser() {
  const [status] = createResource(getStatus);
  const [listing, { refetch: refetchListing }] = createResource(listSamples);
  const address = typeof window === "undefined" ? null : new URLSearchParams(window.location.search);
  const [view, setView] = createSignal<View>(viewFromAddress(address));
  const [chosenUser, setChosenUser] = createSignal<string | null>(address?.get("user") ?? null);
  const samples = () => (listing.error ? [] : (listing()?.samples ?? []));
  const readOnly = () => status()?.immutable_mode === true;
  const users = createMemo(() => usersOf(listing.error ? undefined : listing()));
  const cohortUser = (): string | null => {
    // Null only until the first answers are in. While the list was read again (a finished job does that) this gave null
    // too, so the open cohort's tabs asked for a user named "" and a finished relatedness run read "Not estimated yet"
    // (the click-through on seven people, 2026-12-25).
    if (status.state === "pending" || status.state === "unresolved" || listing.state === "pending" || listing.state === "unresolved") return null;
    if (readOnly()) return PUBLIC_USER;
    const chosen = chosenUser();
    if (chosen !== null) return chosen;
    return users().includes(DEFAULT_USER) || users().length === 0 ? DEFAULT_USER : users()[0];
  };
  const [cohorts, { mutate: setCohorts, refetch: refetchCohorts }] = createResource(cohortUser, listCohorts);
  const [comparisons, { refetch: refetchComparisons }] = createResource(cohortUser, listComparisons);
  const [error, setError] = createSignal<string | null>(null);
  const myCohorts = () => (cohorts.error ? [] : (cohorts()?.cohorts ?? []));
  const [examples, { refetch: refetchExamples }] = createResource(cohortUser, listExampleCohorts);
  const exampleList = () => (examples.error ? [] : (examples() ?? []));
  const openExample = () => {
    const v = view();
    return v.kind === "example" ? exampleList().find((e) => e.example_id === v.key) : undefined;
  };
  const [modules] = createResource(() => listModules());
  const moduleTitle = (name: string) => (modules.error ? undefined : modules()?.find((m) => m.name === name)?.title) ?? name;
  // A comparison merges a module led by weights into one table; Drug Response and the gene-pair callers stay per person.
  // A module the listing does not know is counted as merged, as the report reads a run's weights file.
  const moduleMerged = (name: string) =>
    ((modules.error ? undefined : modules()?.find((m) => m.name === name)?.lead_table) ?? "weights") === "weights";
  const afterDownload = () => {
    void refetchListing();
    void refetchCohorts();
    void refetchExamples();
  };
  // A file read, or a genome placed, changes what the samples can say (their build, their quality), whoever started it.
  const feed = useJobs();
  const busyWith = (ids: string[]) => runsOf(feed.jobs(), ids).length > 0;
  const arrivals = createMemo(() => (feed.jobs() === undefined ? undefined : (feed.jobs() ?? [])
    .filter((job) => job.kind === "normalize" || job.kind === "download")
    .flatMap((job) => (job.samples ?? []).filter((s) => s.status === "succeeded").map((s) => `${job.job_id} ${s.requested}`)).join("\n")));
  createEffect(on(arrivals, (now, before) => { if (before !== undefined && now !== before) afterDownload(); }));
  // A file copied into the folder is normalized without a click, like an uploaded one (Anton, 2026-12-26); the server says
  // which nothing has tried. Asked once for each list of such files, so one it leaves alone is not asked about again.
  const untried = createMemo(() => (status()?.immutable_mode !== false || feed.jobs() === undefined || cohortUser() === null ? "" : samples()
    .filter((s) => !s.normalized && readingOf(feed.jobs(), s.sample_id, false) === null).map((s) => s.sample_id).join("\n")));
  createEffect(on(untried, (ids) => {
    const user = cohortUser();
    if (ids === "" || user === null) return;
    void startWaitingReadings(user).then((started) => { if (started.length > 0) void feed.refetch(); }, () => undefined);
  }));
  const adopt = async (exampleId: string) => {
    const user = cohortUser();
    if (user === null) return;
    const made = await guard(() => addExampleCohort(user, exampleId), "The example cohort was not added");
    if (made) {
      await refetchCohorts();
      show({ kind: "cohort", id: made.cohort_id });
    }
  };
  const openCohort = () => {
    const v = view();
    return v.kind === "cohort" ? myCohorts().find((c) => c.cohort_id === v.id) : undefined;
  };
  const openSample = () => {
    const v = view();
    return v.kind === "sample" ? samples().find((s) => s.sample_id === v.id) : undefined;
  };

  // Keep the address in step with the view, so a link (or a screenshot) names it.
  // On a phone the shell is one column, so the opened view sits under the whole cohort list: bring it to the top
  // (the independent review, 2026-12-22: "the open sample starts below the fold").
  const toOpenedView = () => {
    if (typeof window === "undefined" || !window.matchMedia("(max-width: 900px)").matches) return;
    // Again as the view's own requests fill it (a sample's panel grows after it is drawn, and a short page cannot
    // scroll that far yet), but never once the person has scrolled themselves.
    let left: number | null = null;
    const go = () => {
      if (left !== null && Math.abs(window.scrollY - left) > 2) return;
      document.querySelector(".main-area")?.scrollIntoView({ block: "start" });
      left = window.scrollY;
    };
    requestAnimationFrame(go);
    for (const wait of [400, 900, 1800]) window.setTimeout(go, wait);
  };
  // A link that names a view opens on it too, once the samples are listed and the view is drawn.
  let arrived = false;
  createEffect(() => {
    if (arrived || listing.loading || status.loading) return;
    arrived = true;
    if (view().kind !== "none") toOpenedView();
  });
  const show = (next: View) => {
    setView(next);
    if (typeof window === "undefined") return;
    if (next.kind !== "none") toOpenedView();
    const params = new URLSearchParams();
    const user = chosenUser();
    if (user) params.set("user", user);
    if (user) window.sessionStorage.setItem("jdl-user", user);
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
  const send = async (cohort: Cohort, c: CohortChange): Promise<boolean> => {
    const user = cohortUser();
    if (user === null) return false;
    const changed = await guard(() => changeCohort(user, cohort.cohort_id, c), "The cohort was not changed");
    if (changed) replace(changed);
    return changed !== null;
  };
  // A cohort's changes go one after another, so their answers replace the cohort in the order they were sent (astra,
  // round 4: a late answer for an older name put it back on the card while the field kept the newer one).
  const queued = new Map<string, Promise<boolean>>();
  const change = (cohort: Cohort, c: CohortChange): Promise<boolean> => {
    const id = cohort.cohort_id;
    const next = (queued.get(id) ?? Promise.resolve(true)).then(() => send(cohort, c));
    queued.set(id, next);
    void next.then(() => { if (queued.get(id) === next) queued.delete(id); });
    return next;
  };
  /** New samples join the cohort they were uploaded into, by its id: another one may be open by the time they arrive. */
  const join = async (cohortId: string, ids: string[]): Promise<boolean> => {
    await refetchListing();
    await queued.get(cohortId);
    const cohort = myCohorts().find((c) => c.cohort_id === cohortId);
    if (cohort === undefined) return false;
    const members = [...cohort.members, ...ids.filter((id) => !cohort.members.includes(id))];
    const joined = members.length === cohort.members.length || await change(cohort, { members });
    void refetchCohorts();
    void refetchExamples();
    return joined;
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

  // A person's name for a genome not on this machine: an example cohort's member, else a public genome by its file.
  const knownLabel = (id: string): string | undefined =>
    exampleList().flatMap((e) => e.members).find((m) => m.sample_id === id)?.label
    ?? (listing.error ? undefined : listing()?.public_not_downloaded.find((g) => g.filename.replace(/\.vcf(\.gz)?$/, "") === id.split("/").pop())?.label);
  const toDownload = () => new Set([
    ...myCohorts().flatMap((c) => c.not_downloaded),
    ...exampleList().flatMap((e) => e.members.filter((m) => !m.on_this_machine).map((m) => m.sample_id)),
  ]).size;
  return (
    <div class="app-shell">
      <aside class="sidebar cohort-sidebar" aria-label="Cohorts and samples">
        <Show when={!readOnly() && users().length > 1}>
          <label class="user-choice">
            <i class="folder open icon" aria-hidden="true" />
            Folder{" "}
            <select class="ui compact dropdown" value={cohortUser() ?? ""}
                    onChange={(event) => {
                      // Another folder has other cohorts and samples: the open one is closed, so the address never
                      // names a cohort of the folder just left (the review, 2026-12-22).
                      setChosenUser(event.currentTarget.value);
                      show({ kind: "none" });
                    }}>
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
                    title={cohortTitle(cohort, samples(), knownLabel)}
                    subtitle={samplesWord(cohort.members.length)}
                    icon={cohort.members.length === 1 ? "user" : "users"}
                    selected={view().kind === "cohort" && (view() as { id: string }).id === cohort.cohort_id}
                    toDownload={cohort.not_downloaded.length}
                    busy={busyWith(cohort.members)}
                    onOpen={() => show({ kind: "cohort", id: cohort.cohort_id })}
                  />
                )}
              </For>
            </Match>
          </Switch>
        </Show>
        <Show when={exampleList().length > 0}>
          <div class="side-group">Example cohorts</div>
          <For each={exampleList()}>
            {(ex) => (
              <CohortCard
                title={ex.name}
                subtitle={`Example · ${samplesWord(ex.members.length)} · ${ex.all_on_this_machine ? "on this machine" : `${ex.members.filter((m) => !m.on_this_machine).length} to download`}`}
                icon="users"
                selected={view().kind === "example" && (view() as { key: string }).key === ex.example_id}
                toDownload={ex.members.filter((m) => !m.on_this_machine).length}
                busy={busyWith(ex.members.map((m) => m.sample_id))}
                onOpen={() => show({ kind: "example", key: ex.example_id })}
              />
            )}
          </For>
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
        <MissingModules />
        <ConversionData readOnly={readOnly()} label={(id) => samples().find((s) => s.sample_id === id)?.label ?? id.split("/").pop() ?? id} />
        <Switch
          fallback={
            <StartView
              onUpload={() => show({ kind: "editor" })}
              onExample={exampleList().length ? () => show({ kind: "example", key: exampleList()[0].example_id }) : null}
              apiError={listing.error ? String(listing.error?.message) : undefined}
            />
          }
        >
          <Match when={view().kind === "editor"}>
            <SampleEditor samples={samples()} firstUser={cohortUser()} readOnly={readOnly()} onOpen={(id) => show({ kind: "sample", id })}
                          onChanged={afterDownload} />
          </Match>
          {/* Keyed on the sample's id, never the object: a list read again after a run gives new objects, and the view
              must stay as it is (its tab, its open panels) while its reports and files are read again. */}
          <Match when={openSample()?.sample_id} keyed>
            {(_id) => <SampleView sample={openSample() as SampleInfo} readOnly={readOnly()} moduleTitle={moduleTitle} onChanged={() => void refetchListing()} />}
          </Match>
          <Match when={openCohort()?.cohort_id} keyed>
            {(_id) => (
              <CohortView
                user={cohortUser() ?? ""}
                cohort={openCohort() ?? null}
                knownLabel={knownLabel}
                readOnly={readOnly()}
                samples={samples()}
                downloadable={listing.error ? [] : (listing()?.public_not_downloaded ?? [])}
                comparisons={comparisons}
                onChange={(c) => { const cohort = openCohort(); return cohort ? change(cohort, c) : Promise.resolve(false); }}
                onDelete={() => { const cohort = openCohort(); if (cohort) void remove(cohort); }}
                onJoin={join}
                onOpenSample={(id) => show({ kind: "sample", id })}
                onCompared={() => void refetchComparisons()}
                onAdopt={() => undefined}
                onDownloaded={afterDownload}
                moduleTitle={moduleTitle}
                moduleMerged={moduleMerged}
              />
            )}
          </Match>
          <Match when={openExample()?.example_id} keyed>
            {(exampleId) => (
              <CohortView
                user={cohortUser() ?? ""}
                cohort={null}
                example={openExample()}
                readOnly={readOnly()}
                samples={samples()}
                comparisons={comparisons}
                onChange={() => Promise.resolve(false)}
                onDelete={() => undefined}
                onOpenSample={(id) => show({ kind: "sample", id })}
                onCompared={() => void refetchComparisons()}
                onAdopt={() => void adopt(exampleId)}
                onDownloaded={afterDownload}
                moduleTitle={moduleTitle}
                moduleMerged={moduleMerged}
              />
            )}
          </Match>
        </Switch>
      </div>
    </div>
  );
}
