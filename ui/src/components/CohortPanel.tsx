import { createMemo, createResource, createSignal, For, Match, onCleanup, Show, Switch, type Resource } from "solid-js";
import {
  comparisonUrl,
  finishedJob,
  followJob,
  listReports,
  startComparison,
  startDownloads,
  type ExampleCohort,
  type Cohort,
  type CohortChange,
  type ComparisonFile,
  type JobView,
  type ReportFile,
  type SampleInfo,
} from "../api/client";
import { Notice } from "./Fomantic";
import { CURRENT_APP, dateFormat, NewAnalysisMenu, ReportItem, sampleReportItem, TabButton, type AnalysisItem } from "./SampleView";

const MISMATCH = "Module versions differ between samples";
const NAME_MAX = 80;
const NOTES_MAX = 4000;

/** A member's short name: its label, else the sample's folder name. */
export function shortName(samples: SampleInfo[], id: string): string {
  const sample = samples.find((s) => s.sample_id === id);
  return sample?.label ?? sample?.sample ?? id;
}

const people = (n: number) => `${n} ${n === 1 ? "person" : "people"}`;

/** The name a cohort shows: its own, else its members' names, else "Unnamed cohort". */
export function cohortTitle(cohort: { name: string; members: string[] }, samples: SampleInfo[]): string {
  return cohort.name || cohort.members.map((id) => shortName(samples, id)).join(", ") || "Unnamed cohort";
}

/** A cohort card in the sidebar (docs/ui_mockups/cohort_open.html): name, how many people, and a download icon when
 * a member is not on this machine yet. The open one is teal and joins the panel by the bridge. */
export function CohortCard(props: {
  title: string;
  subtitle: string;
  icon: string;
  selected: boolean;
  toDownload: number;
  onOpen: () => void;
}) {
  return (
    <button type="button" class="cohort-card" classList={{ selected: props.selected }} aria-pressed={props.selected}
            onClick={() => props.onOpen()}>
      <i class={`${props.icon} icon`} aria-hidden="true" />
      <span class="cohort-card-text">
        <b>{props.title}</b>
        <small>{props.subtitle}</small>
      </span>
      <Show when={props.toDownload > 0}>
        <i class="cloud download icon to-download"
           title={`${people(props.toDownload)} not on this machine yet: downloaded from Zenodo once imported`}
           aria-label={`${props.toDownload} to download`} />
      </Show>
    </button>
  );
}

interface ViewProps {
  user: string;
  /** The saved cohort, or null for an example cohort (read-only until it is made the user's own). */
  cohort: Cohort | null;
  example?: ExampleCohort;
  readOnly: boolean;
  samples: SampleInfo[];
  comparisons: Resource<ComparisonFile[]>;
  onChange: (change: CohortChange) => Promise<boolean>;
  onDelete: () => void;
  onOpenSample: (id: string) => void;
  onCompared: () => void;
  onAdopt: () => void;
  /** After a download job ended: the samples and cohorts are read again. */
  onDownloaded: () => void;
}

type CohortTab = "about" | "reports" | "prs";

/** Each member's own reports, newest first, read once per member list. */
async function memberReports(args: { ids: string[]; samples: SampleInfo[] }): Promise<{ sample: SampleInfo; reports: ReportFile[] }[]> {
  const members = args.ids.map((id) => args.samples.find((s) => s.sample_id === id)).filter((s): s is SampleInfo => s !== undefined);
  return Promise.all(members.map(async (sample) => ({ sample, reports: await listReports(sample) })));
}

/** The main area with a cohort open: the banner with New analysis as its header, the members as chips, then three
 * tabs: About cohort first (who is in it, the name and notes, editable, with Add samples), Reports (the comparisons
 * of exactly these people, then each person's own) and Polygenic scores. Anton, 2026-12-21 (653692725). */
export function CohortView(props: ViewProps) {
  // Every member, then those not on this machine yet (public genomes to download), then those that are.
  const allIds = () => props.cohort?.members ?? props.example?.members.map((m) => m.sample_id) ?? [];
  const pending = () =>
    props.cohort?.not_downloaded ?? props.example?.members.filter((m) => !m.on_this_machine).map((m) => m.sample_id) ?? [];
  const members = () => allIds().filter((id) => !pending().includes(id));
  const pendingLabel = (id: string) => props.example?.members.find((m) => m.sample_id === id)?.label ?? id.split("/").pop() ?? id;
  const [download, setDownload] = createSignal<JobView | null>(null);
  const downloading = () => {
    const current = download();
    return current !== null && !finishedJob(current);
  };
  const startDownload = async () => {
    setStartError(null);
    try {
      const started = await startDownloads(props.user, pending());
      setDownload(started);
      followJob(started.job_id, setDownload, (last) => {
        if (last !== null) setDownload(last);
        props.onDownloaded();
      });
    } catch (error) {
      setStartError(String((error as Error).message));
    }
  };
  const editable = () => !props.readOnly && props.cohort !== null;
  const [tab, setTab] = createSignal<string>("about");
  const [job, setJob] = createSignal<JobView | null>(null);
  const [startError, setStartError] = createSignal<string | null>(null);
  const [adding, setAdding] = createSignal(false);
  let stopFollowing: (() => void) | null = null;
  onCleanup(() => stopFollowing?.());

  const sampleOf = (id: string) => props.samples.find((s) => s.sample_id === id);
  const name = (id: string) => shortName(props.samples, id);
  const modulesOf = (id: string) => sampleOf(id)?.annotated_modules ?? [];
  const shared = createMemo(() => {
    const ids = members();
    if (ids.length === 0) return [];
    return modulesOf(ids[0]).filter((module) => ids.every((id) => modulesOf(id).includes(module))).sort();
  });
  const running = () => {
    const current = job();
    return current !== null && !finishedJob(current);
  };
  // The comparisons of exactly these people, in any order.
  const ownComparisons = () => {
    const wanted = [...members()].sort().join("\n");
    return (props.comparisons.error ? [] : (props.comparisons() ?? [])).filter(
      (comparison) => [...comparison.samples].sort().join("\n") === wanted,
    );
  };
  const [reports] = createResource(() => ({ ids: members(), samples: props.samples }), memberReports);
  const ownReportCount = () => (reports.error ? 0 : (reports() ?? []).reduce((n, r) => n + r.reports.length, 0));

  // Each person's name heads their column; a name two members share gets its folder, since the API wants each
  // label once and a path-safe one ("/" is the only separator a label may not carry here).
  const columnLabels = () => {
    const names = members().map((id) => name(id).replaceAll("/", "-"));
    return names.map((n, i) => (names.indexOf(n) === names.lastIndexOf(n) ? n : `${n} (${members()[i].split("/")[0]})`));
  };

  const compare = async (allowMismatch: boolean) => {
    setStartError(null);
    stopFollowing?.();
    setTab("reports");
    try {
      const started = await startComparison(props.user, members(), columnLabels(), allowMismatch);
      setJob(started);
      stopFollowing = followJob(started.job_id, setJob, (last) => {
        if (last === null) return;
        setJob(last);
        if (last.status === "succeeded") {
          props.onCompared();
          setTab("reports");
        }
      });
    } catch (error) {
      setStartError(String((error as Error).message));
    }
  };

  const compareBlocker = (): string | undefined => {
    if (props.readOnly) return "Turned off on this public demo: a comparison holds a CPU for minutes.";
    if (props.cohort === null) return "Make this example your own cohort first (About cohort).";
    if (members().length < 2) return "Add at least two people to compare them (About cohort, Add samples).";
    if (shared().length === 0) return "No module was run for everyone yet, so there is nothing to compare.";
    if (running()) return "A comparison is running: its progress is on the Reports tab.";
    return undefined;
  };
  const items = (): AnalysisItem[] => [
    {
      icon: "columns",
      title: "Compare everyone",
      description: `One report with a column for each person, over ${shared().join(", ") || "the modules run for everyone"}.`,
      tab: "Reports",
      disabled: compareBlocker(),
      run: () => void compare(false),
    },
    {
      icon: "chart bar",
      title: "Polygenic scores for everyone",
      description: "The same scores for each person, side by side.",
      tab: "Polygenic scores",
      disabled: "Coming next in this interface; scores are computed per sample in the current app for now.",
    },
    {
      icon: "tasks",
      title: "Choose annotation modules",
      description: "Pick modules and run them on every person in the cohort.",
      tab: "Reports",
      disabled: props.readOnly
        ? "Turned off on this public demo: its reports were written beforehand."
        : `Run modules on each sample in the current app for now (${CURRENT_APP}).`,
    },
  ];

  const title = () => (props.cohort ? cohortTitle(props.cohort, props.samples) : (props.example?.name ?? ""));
  return (
    <section class="view">
      <div class="banner">
        <i class="users icon" aria-hidden="true" />
        <span>Cohort <strong>{title()}</strong></span>
        <span class="spacer" />
        <NewAnalysisMenu items={items()} />
      </div>
      <p class="view-meta">
        <For each={members()}>
          {(id) => (
            <button type="button" class="ui basic label chip-button" title={`Open ${id}`} onClick={() => props.onOpenSample(id)}>
              <i class="user icon" aria-hidden="true" />{name(id)}
            </button>
          )}
        </For>
        <For each={pending()}>
          {(id) => (
            <span class="ui basic orange label" title="Not on this machine yet: Download on the About cohort tab">
              <i class="cloud download icon" aria-hidden="true" />{pendingLabel(id)}
            </span>
          )}
        </For>
        <Show when={allIds().length === 0}>
          <span class="muted">No one in this cohort yet: add samples on the About cohort tab.</span>
        </Show>
      </p>
      <nav class="ui top attached tabular menu sample-tabs" role="tablist" aria-label="Cohort views">
        <TabButton id="about" current={tab()} onSelect={setTab} icon="info circle" label="About cohort"
                   count={members().length} colour="grey" title="People in the cohort" />
        <TabButton id="reports" current={tab()} onSelect={setTab} icon="file alternate outline" label="Reports"
                   count={ownComparisons().length + ownReportCount()} colour="pink" title="Comparisons and each person's reports"
                   running={running()} />
        <TabButton id="prs" current={tab()} onSelect={setTab} icon="chart bar" label="Polygenic scores" colour="orange" />
      </nav>
      <div class="ui bottom attached segment tab-body sample-tab-body">
        <Switch>
          <Match when={tab() === "about"}>
            <AboutCohort {...props} members={members()} allIds={allIds()} pending={pending()} pendingLabel={pendingLabel}
                         download={download()} downloading={downloading()} onDownload={() => void startDownload()}
                         startError={startError()} shared={shared()} editable={editable()} adding={adding()}
                         onAdding={setAdding} />
          </Match>
          <Match when={tab() === "reports"}>
            <Show when={startError()}>
              <Notice icon="exclamation circle" kind="negative"><p>The comparison did not start: {startError()}</p></Notice>
            </Show>
            <Show when={job()}>
              {(current) => (
                <div aria-live="polite">
                  <Switch>
                    <Match when={!finishedJob(current())}>
                      <Notice icon="notched circle loading" kind="info">
                        <div class="header">Comparing {people(members().length)}</div>
                        <p>New analysis started a comparison ({current().status}). It appears below when it is written, up to a few minutes on whole genomes.</p>
                      </Notice>
                    </Match>
                    <Match when={current().status === "succeeded" && current().output_path}>
                      <Notice icon="check circle" kind="positive">
                        <p>
                          The comparison is ready:{" "}
                          <a href={comparisonUrl(props.user, current().output_path ?? "")} target="_blank" rel="noopener">open it</a>.
                        </p>
                      </Notice>
                    </Match>
                    <Match when={finishedJob(current())}>
                      <Notice icon="exclamation circle" kind="negative">
                        <p>The comparison {current().status}: {current().error ?? "no reason was given"}</p>
                      </Notice>
                      <Show when={(current().error ?? "").startsWith(MISMATCH)}>
                        <button type="button" class="ui orange button" onClick={() => void compare(true)}>
                          <i class="exclamation triangle icon" aria-hidden="true" />
                          Compare anyway, noting the versions in each module
                        </button>
                      </Show>
                    </Match>
                  </Switch>
                </div>
              )}
            </Show>
            <div class="list-heading">Comparison reports</div>
            <Switch>
              <Match when={props.comparisons.error}>
                <Notice icon="exclamation circle" kind="negative">
                  <p>The comparisons could not be read: {String(props.comparisons.error.message)}</p>
                </Notice>
              </Match>
              <Match when={ownComparisons().length === 0}>
                <p class="muted">No comparison of these people yet. <b>New analysis → Compare everyone</b> writes one here.</p>
              </Match>
              <Match when={true}>
                <div class="ui divided relaxed selection list">
                  <For each={ownComparisons()}>
                    {(comparison) => (
                      <ReportItem
                        href={comparison.url}
                        icon="teal columns"
                        name={`${comparison.labels.join(" and ") || comparison.name}: ${comparison.modules.join(", ") || "no module"}`}
                        when={dateFormat.format(new Date(comparison.modified_at))}
                        extra={<>
                          {" "}· a column for each person
                          <Show when={Object.keys(comparison.versions_differ).length > 0}>
                            {" "}<span class="ui mini orange label">versions differ</span>
                          </Show>
                        </>}
                      />
                    )}
                  </For>
                </div>
              </Match>
            </Switch>
            <div class="list-heading">Each person's own reports</div>
            <Switch>
              <Match when={reports.error}>
                <Notice icon="exclamation circle" kind="negative"><p>The reports could not be read: {String(reports.error.message)}</p></Notice>
              </Match>
              <Match when={reports.loading}>
                <Notice icon="notched circle loading" kind="info"><p>Reading the reports…</p></Notice>
              </Match>
              <Match when={true}>
                <For each={reports() ?? []}>
                  {(entry) => (
                    <div class="person-reports">
                      <div class="person-heading"><i class="user icon" aria-hidden="true" />{entry.sample.label ?? entry.sample.sample}</div>
                      <Show when={entry.reports.length > 0} fallback={<p class="muted">No report yet.</p>}>
                        <div class="ui divided relaxed selection list">
                          <For each={entry.reports}>{(report) => sampleReportItem(entry.sample, report)}</For>
                        </div>
                      </Show>
                    </div>
                  )}
                </For>
              </Match>
            </Switch>
          </Match>
          <Match when={tab() === "prs"}>
            <Notice icon="chart bar" kind="info">
              <div class="header">Polygenic scores for the cohort come next</div>
              <p>
                A table to choose scores and each person's computed results side by side is the next step of this
                interface. Scores are computed per sample in the current app for now ({CURRENT_APP}).
              </p>
            </Notice>
          </Match>
        </Switch>
      </div>
    </section>
  );
}

/** About cohort: the name and notes (editable), who is in it with where each file is, Add samples, and Delete. */
function AboutCohort(props: ViewProps & {
  members: string[];
  allIds: string[];
  pending: string[];
  pendingLabel: (id: string) => string;
  download: JobView | null;
  downloading: boolean;
  onDownload: () => void;
  startError: string | null;
  shared: string[];
  editable: boolean;
  adding: boolean;
  onAdding: (on: boolean) => void;
}) {
  const [query, setQuery] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [notes, setNotes] = createSignal(props.cohort?.description ?? "");
  const sampleOf = (id: string) => props.samples.find((s) => s.sample_id === id);
  const change = async (c: CohortChange) => {
    setBusy(true);
    await props.onChange(c);
    setBusy(false);
  };
  const candidates = () => {
    const q = query().trim().toLowerCase();
    return props.samples.filter(
      (sample) =>
        !props.allIds.includes(sample.sample_id) &&
        (!q || [sample.sample, sample.label ?? "", sample.user, ...sample.aliases].some((t) => t.toLowerCase().includes(q))),
    );
  };
  return (
    <div class="about-cohort">
      <div class="list-heading">About this cohort</div>
      <table class="ui very basic definition table about-table">
        <tbody>
          <tr>
            <td>Name</td>
            <td>
              <Show when={props.editable} fallback={props.cohort?.name || props.example?.name || <span class="muted">Unnamed</span>}>
                <div class="ui fluid input">
                  <input type="text" maxLength={NAME_MAX} placeholder="Name this cohort" aria-label="Cohort name"
                         value={props.cohort?.name ?? ""} disabled={busy()}
                         onChange={(event) => {
                           const value = event.currentTarget.value.trim();
                           if (value !== props.cohort?.name) void change({ name: value });
                         }}
                         onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); }} />
                </div>
              </Show>
            </td>
          </tr>
          <tr>
            <td>Notes</td>
            <td>
              <Show when={props.editable}
                    fallback={props.example?.description || <span class="muted">None</span>}>
                <div class="ui form">
                  <textarea rows={3} maxLength={NOTES_MAX} placeholder="Add a note about this cohort: who they are, why they are compared"
                            aria-label="Notes about the cohort" value={notes()} disabled={busy()}
                            onInput={(event) => setNotes(event.currentTarget.value)}
                            onBlur={() => { if (notes().trim() !== (props.cohort?.description ?? "")) void change({ description: notes() }); }} />
                </div>
              </Show>
            </td>
          </tr>
          <Show when={props.cohort}>
            {(cohort) => (
              <tr><td>Made</td><td>{dateFormat.format(new Date(cohort().created_at))}</td></tr>
            )}
          </Show>
          <tr>
            <td>Modules run for everyone</td>
            <td>{props.shared.join(", ") || <span class="muted">None yet</span>}</td>
          </tr>
        </tbody>
      </table>

      <div class="list-heading">Who is in it</div>
      <Show when={props.allIds.length > 0}
            fallback={<p class="muted">No one yet. Add samples to compare them.</p>}>
        <table class="ui very basic table members-table">
          <thead>
            <tr><th>Person</th><th>File</th><th>Genome</th><th>Sex</th><th>Licence</th><th>Modules</th><th>Where</th><th /></tr>
          </thead>
          <tbody>
            <For each={props.members}>
              {(id) => {
                const sample = () => sampleOf(id);
                return (
                  <tr>
                    <td><b>{sample()?.label ?? sample()?.sample ?? id}</b></td>
                    <td class="file-cell">{sample()?.sample ?? id.split("/").pop()} <span class="muted">({sample()?.user ?? id.split("/")[0]})</span></td>
                    <td>{sample()?.reference_genome ?? "?"}</td>
                    <td>{sample()?.sex ?? ""}</td>
                    <td>{sample()?.license ?? ""}</td>
                    <td>{sample()?.annotated_modules.length ?? 0}</td>
                    <td>
                      <Show when={sample()} fallback={<span><i class="red question circle icon" aria-hidden="true" />Not found</span>}>
                        <i class="green check icon" aria-hidden="true" />On this machine
                      </Show>
                    </td>
                    <td class="row-actions">
                      <button type="button" class="ui mini basic button" onClick={() => props.onOpenSample(id)}>Open sample</button>
                      <Show when={props.editable}>
                        <button type="button" class="ui mini basic icon button" title={`Remove ${id} from the cohort`}
                                aria-label={`Remove ${id} from the cohort`} disabled={busy()}
                                onClick={() => void change({ members: props.allIds.filter((m) => m !== id) })}>
                          <i class="delete icon" aria-hidden="true" />
                        </button>
                      </Show>
                    </td>
                  </tr>
                );
              }}
            </For>
            <For each={props.pending}>
              {(id) => (
                <tr class="pending-row">
                  <td><b>{props.pendingLabel(id)}</b></td>
                  <td class="file-cell">{id.split("/").pop()} <span class="muted">({id.split("/")[0]})</span></td>
                  <td colspan="4" class="muted">Known once downloaded</td>
                  <td><i class="orange cloud download icon" aria-hidden="true" />To download</td>
                  <td class="row-actions">
                    <Show when={props.editable}>
                      <button type="button" class="ui mini basic icon button" title={`Remove ${id} from the cohort`}
                              aria-label={`Remove ${id} from the cohort`} disabled={busy()}
                              onClick={() => void change({ members: props.allIds.filter((m) => m !== id) })}>
                        <i class="delete icon" aria-hidden="true" />
                      </button>
                    </Show>
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </Show>
      <Show when={props.pending.length > 0 || props.download}>
        <div class="ui message download-strip" classList={{ warning: props.pending.length > 0 && !props.downloading }}>
          <Switch>
            <Match when={props.downloading}>
              <i class="notched circle loading icon" aria-hidden="true" />
              Downloading {props.pending.length === 1 ? "1 genome" : `${props.pending.length} genomes`} from Zenodo ({props.download?.status})…
            </Match>
            <Match when={props.download && props.download.status !== "succeeded" && props.download.error}>
              <i class="exclamation circle icon" aria-hidden="true" />
              The download {props.download?.status}: {props.download?.error}
            </Match>
            <Match when={props.pending.length === 0}>
              <i class="green check icon" aria-hidden="true" />
              Every genome of this cohort is on this machine now.
            </Match>
            <Match when={true}>
              <i class="cloud download icon" aria-hidden="true" />
              {props.pending.length === 1 ? "1 genome is" : `${props.pending.length} genomes are`} not on this machine yet.
              <Show when={!props.readOnly}>
                <button type="button" class="ui small orange button" onClick={() => props.onDownload()}>
                  <i class="download icon" aria-hidden="true" />Download {props.pending.length === 1 ? "it" : "them"}
                </button>
              </Show>
            </Match>
          </Switch>
        </div>
      </Show>
      <Show when={props.startError}>
        <div class="ui negative message">{props.startError}</div>
      </Show>

      <div class="actions">
        <Show when={props.editable}>
          <button type="button" class="ui teal button" aria-expanded={props.adding} onClick={() => props.onAdding(!props.adding)}>
            <i class="plus icon" aria-hidden="true" />
            Add samples
          </button>
        </Show>
        <Show when={props.cohort === null && !props.readOnly}>
          <button type="button" class="ui teal button" disabled={props.allIds.length === 0} onClick={() => props.onAdopt()}>
            <i class="copy outline icon" aria-hidden="true" />
            Make it my cohort
          </button>
        </Show>
        <Show when={props.editable}>
          <span class="spacer" />
          <button type="button" class="ui basic red button" disabled={busy()}
                  onClick={() => { if (window.confirm("Delete this cohort? Its comparison reports stay.")) props.onDelete(); }}>
            <i class="trash alternate outline icon" aria-hidden="true" />
            Delete cohort
          </button>
        </Show>
      </div>

      <Show when={props.editable && props.adding}>
        <div class="ui segment add-samples">
          <div class="add-samples-head">
            <b>Add samples to the cohort</b>
            <div class="ui small icon input">
              <input type="search" placeholder="Search a name or folder" aria-label="Search the samples to add"
                     value={query()} onInput={(event) => setQuery(event.currentTarget.value)} />
              <i class="search icon" aria-hidden="true" />
            </div>
            <button type="button" class="ui small basic button" onClick={() => props.onAdding(false)}>Done</button>
          </div>
          <Show when={candidates().length > 0} fallback={<p class="muted">No other sample{query() ? ` matches “${query()}”` : " on this machine"}.</p>}>
            <ul class="add-list">
              <For each={candidates()}>
                {(sample) => (
                  <li>
                    <span class="add-name"><b>{sample.label ?? sample.sample}</b> <span class="muted">{sample.user} · {sample.annotated_modules.length} modules</span></span>
                    <button type="button" class="ui mini teal button" disabled={busy()}
                            onClick={() => void change({ members: [...props.allIds, sample.sample_id] })}>
                      <i class="plus icon" aria-hidden="true" />Add
                    </button>
                  </li>
                )}
              </For>
            </ul>
          </Show>
        </div>
      </Show>
    </div>
  );
}
