import { createMemo, createResource, createSignal, For, Match, onCleanup, Show, Switch, type Resource, type Signal } from "solid-js";
import { SampleSources } from "./SampleSources";
import { SpeciesIcon } from "./SpeciesIcon";
import LocalModelSettings from "./LocalModelSettings";
import {
  getKinshipVocabulary,
  getCohortPrs,
  getCohortPrsChart,
  startCohortPrs,
  comparisonUrl,
  getPrsSummary,
  finishedJob,
  followJob,
  listReports,
  startComparison,
  startDownloads,
  type Cohort,
  type CohortChange,
  type ComparisonFile,
  type ExampleCohort,
  buildText,
  type JobView,
  type PublicSample,
  type ReportFile,
  type SampleInfo,
  type SpeciesCapabilities,
  canDo,
  speciesProblem,
  startReading,
} from "../api/client";
import { CohortPrsTab, seriesNames } from "./CohortPrs";
import { Notice } from "./Fomantic";
import { SampleQualityTable } from "./SampleQuality";
import { ModulePicker } from "./ModulePicker";
import { normalizeWords, ReadingNotice, readingWords } from "./Reading";
import { readingOf, useJobs, type Reading } from "./jobsFeed";
import { AncestryTab } from "./AncestryTab";
import { FamilyLabel, KinshipTab } from "./KinshipTab";
import { RunsTab } from "./Runs";
import { AnnotatedTables } from "./AnnotatedTables";
import { dateFormat, NewAnalysisMenu, ReportItem, sampleReportItem, TabButton, type AnalysisItem } from "./SampleView";

/** How many comparisons the Reports tab lists before *Show older*. */
const SHOWN_COMPARISONS = 3;

const NAME_MAX = 80;
const NOTES_MAX = 4000;

/** A member's short name: its label, else the sample's folder name. */
export function shortName(samples: SampleInfo[], id: string): string {
  const sample = samples.find((s) => s.sample_id === id);
  return sample?.label ?? sample?.sample ?? id.split("/").pop() ?? id;
}

/** "1 sample", "3 samples": a cohort counts samples, since one person may be in it twice (astra, 653706197). */
export const samplesWord = (n: number) => `${n} ${n === 1 ? "sample" : "samples"}`;

/** The name a cohort shows: its own, else its members' names, else "Unnamed cohort". */
export function cohortTitle(cohort: { name: string; members: string[] }, samples: SampleInfo[],
                            known?: (id: string) => string | undefined): string {
  // A genome not downloaded yet has no listed sample: its person's name where one is known, never its file name.
  const name = (id: string) => (samples.some((s) => s.sample_id === id) ? undefined : known?.(id)) ?? shortName(samples, id);
  return cohort.name || cohort.members.map(name).join(", ") || "Unnamed cohort";
}

/** A cohort card in the sidebar (docs/ui_mockups/cohort_open.html): name, how many samples, and a download icon when
 * a member is not on this machine yet. The open one is teal and joins the panel by the bridge. */
export function CohortCard(props: {
  title: string;
  subtitle: string;
  icon: string;
  selected: boolean;
  toDownload: number;
  /** A run is going on or waiting for one of its people. */
  busy: boolean;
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
      <Show when={props.busy}>
        <i class="sync alternate loading icon card-busy" title="A run is going on for this cohort's people" aria-label="A run is going on" />
      </Show>
      <Show when={props.toDownload > 0}>
        <i class="cloud download icon to-download"
           title={`${samplesWord(props.toDownload)} not on this machine yet: Download on its About cohort tab`}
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
  /** A person's name for a sample id the configured example cohorts list (a genome not downloaded yet has no label). */
  knownLabel?: (id: string) => string | undefined;
  readOnly: boolean;
  samples: SampleInfo[];
  /** Public genomes no folder holds yet (`public_not_downloaded`): Add samples offers them too (Anton, 2026-12-23). */
  downloadable?: PublicSample[];
  comparisons: Resource<ComparisonFile[]>;
  /** A module's title (`/api/modules`), else its name. */
  moduleTitle: (name: string) => string;
  /** Whether a comparison merges this module into one table (led by weights) or shows it for each person. */
  moduleMerged: (name: string) => boolean;
  onChange: (change: CohortChange) => Promise<boolean>;
  onDelete: () => void;
  /** Samples uploaded from this cohort's page join it; false when that failed. */
  onJoin?: (cohortId: string, ids: string[]) => Promise<boolean>;
  onOpenSample: (id: string) => void;
  onCompared: () => void;
  onAdopt: () => void;
  /** After a download job ended: the samples and cohorts are read again. */
  onDownloaded: () => void;
}

/** A comparison started here, bound to the samples it was started for, so a member list changed meanwhile never
 * makes an old run read as the current one (astra, 653706197, item 2). */
interface ComparisonRun {
  job: JobView;
  ids: string[];
  labels: string[];
}

const sameSet = (a: string[], b: string[]) => [...a].sort().join("\n") === [...b].sort().join("\n");

/** Each member's own reports, newest first, read once per member list. */
async function memberReports(args: { ids: string[]; samples: SampleInfo[] }): Promise<{ sample: SampleInfo; reports: ReportFile[] }[]> {
  const members = args.ids.map((id) => args.samples.find((s) => s.sample_id === id)).filter((s): s is SampleInfo => s !== undefined);
  return Promise.all(members.map(async (sample) => ({ sample, reports: await listReports(sample) })));
}

/** The main area with a cohort open: the banner with New analysis as its header, the members as chips, then three
 * tabs: About cohort first (who is in it, the name and About text, editable, with Add samples), Reports (the
 * comparisons of exactly these samples, then each sample's own) and Polygenic scores. Anton, 2026-12-21 (653692725). */
export function CohortView(props: ViewProps) {
  // Every member; those not on this machine yet (public genomes to download); those gone (a sample deleted); the rest.
  const allIds = () => props.cohort?.members ?? props.example?.members.map((m) => m.sample_id) ?? [];
  const pending = () =>
    props.cohort?.not_downloaded ?? props.example?.members.filter((m) => !m.on_this_machine).map((m) => m.sample_id) ?? [];
  const gone = () => props.cohort?.missing ?? [];
  const members = () => allIds().filter((id) => !pending().includes(id) && !gone().includes(id));
  const memberLabel = (id: string) =>
    props.example?.members.find((m) => m.sample_id === id)?.label ??
    (props.samples.some((s) => s.sample_id === id) ? undefined : props.knownLabel?.(id)) ??
    shortName(props.samples, id);

  const editable = () => !props.readOnly && props.cohort !== null;
  const [tab, setTab] = createSignal<string>("about");
  const [kinshipRunning, setKinshipRunning] = createSignal(false);
  // A server without the relatedness routes gets no Family tab, and is not asked for them: it lists its samples without
  // the family fields, and the browser logs every refused request as an error.
  const [kinshipWords] = createResource(() => (props.samples.some((s) => "family_role" in s) ? true : undefined), getKinshipVocabulary);
  const hasKinship = () => !kinshipWords.error && kinshipWords() !== undefined;
  const [run, setRun] = createSignal<ComparisonRun | null>(null);
  const [download, setDownload] = createSignal<JobView | null>(null);
  const [startError, setStartError] = createSignal<string | null>(null);
  // The latest comparisons only, the rest one click away: with 24 of them the people's own reports sat a long scroll
  // below, and Anton could not see that the tab has a section for each (2026-12-24).
  const [allComparisons, setAllComparisons] = createSignal(false);
  // A new cohort opens on the ways to fill it (Anton, 2026-12-25, looked for Upload in an empty one).
  const [adding, setAdding] = createSignal(props.cohort !== null && props.cohort.members.length === 0);
  const [prsRunning, setPrsRunning] = createSignal(false);
  // About's drafts and save states live here, not in About, so a failed save and its Retry outlive a tab switch
  // (astra's round 2, item 5).
  const draft: AboutDraft = {
    name: createSignal(props.cohort?.name ?? ""),
    about: createSignal(props.cohort?.description ?? ""),
    nameState: createSignal<SaveState>("idle"),
    aboutState: createSignal<SaveState>("idle"),
    sent: { name: 0, about: 0 },
  };
  const unsaved = () =>
    draft.nameState[0]() === "failed" || draft.aboutState[0]() === "failed"
      ? "A change on About cohort was not saved: open the tab to retry it."
      : undefined;
  let stopFollowing: (() => void) | null = null;
  onCleanup(() => stopFollowing?.());

  const sampleOf = (id: string) => props.samples.find((s) => s.sample_id === id);
  const modulesOf = (id: string) => sampleOf(id)?.annotated_modules ?? [];
  const shared = createMemo(() => {
    const ids = members();
    if (ids.length === 0) return [];
    return modulesOf(ids[0]).filter((module) => ids.every((id) => modulesOf(id).includes(module))).sort();
  });
  // What a member's species allows, as the API decides it (`species.comparison_refusal`, the PRS and annotation
  // refusals): a member whose species lacks a capability is named, never silently run or silently left out.
  const lacking = (what: keyof SpeciesCapabilities) =>
    members().filter((id) => { const s = sampleOf(id); return s !== undefined && !canDo(s, what); });
  const speciesWord = (id: string) => sampleOf(id)?.species?.trim() || "a species the app does not know";
  const namedWithSpecies = (ids: string[]) => ids.map((id) => `${memberLabel(id)} (${speciesWord(id)})`).join(", ");
  const speciesIds = () => [...new Set(members().map((id) => sampleOf(id)?.species_id ?? "homo_sapiens"))];
  const canAnnotate = () => members().filter((id) => !lacking("annotation_modules").includes(id));
  const running = () => {
    const current = run();
    return current !== null && !finishedJob(current.job);
  };
  const downloading = () => {
    const current = download();
    return current !== null && !finishedJob(current);
  };
  const ownComparisons = () =>
    (props.comparisons.error ? [] : (props.comparisons() ?? [])).filter((comparison) => sameSet(comparison.samples, members()));
  const [reports] = createResource(() => ({ ids: members(), samples: props.samples }), memberReports);
  // A comparison is described by its own manifest, never by today's samples (astra, round 3: an older report read as
  // showing apart a module it had merged). Without the saved list, only the merged count is known.
  const comparisonWords = (comparison: ComparisonFile) =>
    comparedWords(comparison.modules.length, (comparison.per_person ?? []).map(props.moduleTitle)) || "no module";
  const ownReportCount = () => (reports.error ? 0 : (reports() ?? []).reduce((n, r) => n + r.reports.length, 0));

  // Each sample's name heads its column; a name two members share gets its folder, since the API wants each label
  // once and a path-safe one ("/" is the only separator a label may not carry here).
  const columnLabels = (ids: string[]) => {
    const names = ids.map((id) => memberLabel(id).replaceAll("/", "-"));
    return names.map((n, i) => (names.indexOf(n) === names.lastIndexOf(n) ? n : `${n} (${ids[i].split("/")[0]})`));
  };

  const compare = async () => {
    const ids = members();
    setStartError(null);
    stopFollowing?.();
    setTab("runs");
    const labels = columnLabels(ids);
    try {
      const started = await startComparison(props.user, ids, labels);
      setRun({ job: started, ids, labels });
      // The run's own state only; the tab stays where the reader is when it ends (the badge says it ended).
      stopFollowing = followJob(started.job_id, (job) => setRun({ job, ids, labels }), (last) => {
        if (last === null) return;
        setRun({ job: last, ids, labels });
        if (last.status === "succeeded") props.onCompared();
      });
    } catch (error) {
      setStartError(String((error as Error).message));
    }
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

  const sharedWords = () => comparedWords(shared().filter(props.moduleMerged).length,
                                         shared().filter((m) => !props.moduleMerged(m)).map(props.moduleTitle));
  const compareBlocker = (): string | undefined => {
    if (props.readOnly) return "Turned off on this public demo: a comparison holds a CPU for minutes.";
    if (props.cohort === null) return "Make this example your own cohort first (About cohort), then compare.";
    if (members().length < 2) return "Add at least two samples on this machine to compare them (About cohort, Add samples).";
    if (lacking("annotation_modules").length > 0)
      return `No modules exist yet for the species of ${namedWithSpecies(lacking("annotation_modules"))}, so there is nothing to compare.`;
    if (speciesIds().length > 1) return "The samples are not of one species: a comparison needs samples of one species.";
    if (running()) return "A comparison is running: its progress is on the Analysis runs tab.";
    return undefined;
  };
  // People nothing was run on yet are annotated by the comparison itself, with the modules the others have.
  const withoutResults = () => members().filter((id) => sampleOf(id) !== undefined && modulesOf(id).length === 0);
  const namesOf = (ids: string[]) => ids.map(memberLabel).join(", ");
  const compareWords = () =>
    withoutResults().length === members().length ? "One report with a column for each sample. Nobody has results yet: every installed module is run on everyone first."
    : withoutResults().length > 0 ? `One report with a column for each sample. ${namesOf(withoutResults())}: no results yet, so the modules the others have are run on them first.`
    : `One report with a column for each sample: ${sharedWords() || "the modules the samples share"}.`;
  const feed = useJobs();
  const readingFor = (id: string) => { const s = sampleOf(id); return s ? readingOf(feed.jobs(), id, s.normalized) : null; };
  const chipTitle = (id: string) => [`Open ${id}`, readingWords(readingFor(id), sampleOf(id)?.normalized ?? true)].filter(Boolean).join(". ");
  const unread = () => members().filter((id) => sampleOf(id)?.normalized === false);
  const beingRead = (id: string) => { const now = readingFor(id); return now !== null && now.state !== "failed"; };
  // What Normalize takes: the files nothing has read; with all of them read, everyone's again.
  const toRead = () => (unread().length > 0 ? unread() : members()).filter((id) => !beingRead(id));
  const readFiles = async (ids: string[]) => {
    setStartError(null);
    try {
      await startReading(props.user, ids);
    } catch (error) {
      setStartError(String((error as Error).message));
    }
  };
  const items = (): AnalysisItem[] => [
    {
      icon: "file import",
      title: "Normalize the files",
      description: normalizeWords(unread().length, members().length),
      tab: "Analysis runs",
      disabled: props.readOnly ? "Turned off on this public demo."
        : props.cohort === null ? "Make this example your own cohort first (About cohort)."
        : members().length === 0 ? "Add samples first (About cohort, Add samples)."
        : toRead().length === 0 ? "The files are being read already."
        : undefined,
      run: () => void readFiles(toRead()),
    },
    {
      icon: "tasks",
      title: "Choose annotation modules",
      description: lacking("annotation_modules").length > 0 && canAnnotate().length > 0
        ? `Pick modules and run them on ${samplesWord(canAnnotate().length)}; not on ${namedWithSpecies(lacking("annotation_modules"))}: no modules exist for that species.`
        : "Pick modules, and on whom to run them: one sample, some or all. Nobody is compared by it.",
      tab: "Analysis runs",
      disabled: props.readOnly ? "Turned off on this public demo: its reports were written beforehand."
        : members().length === 0 ? "Add samples first (About cohort, Add samples)."
        : canAnnotate().length === 0 ? `No modules exist yet for the species of ${namedWithSpecies(members())}.`
        : undefined,
      run: () => setPicking(canAnnotate()),
    },
    {
      icon: "chart bar",
      title: "Polygenic scores for everyone",
      description: lacking("prs").length > 0 && lacking("prs").length < members().length
        ? `The same scores for each sample, side by side; not for ${namedWithSpecies(lacking("prs"))}: no scores exist for that species.`
        : "The same scores for each sample, side by side.",
      tab: "Polygenic scores",
      disabled: props.cohort === null ? "Make this example your own cohort first (About cohort), then score it."
        : members().length === 0 ? "Add samples first (About cohort, Add samples)."
        : lacking("prs").length === members().length ? `No polygenic scores exist yet for the species of ${namedWithSpecies(members())}.`
        : undefined,
      run: () => {
        setTab("prs");
        requestAnimationFrame(() => document.querySelector<HTMLInputElement>(".prs-add-input input")?.focus());
      },
    },
    {
      icon: "columns",
      title: "Compare everyone",
      description: compareWords(),
      tab: "Reports",
      disabled: compareBlocker(),
      run: () => void compare(),
    },
  ];

  const withTables = () => members().flatMap((id) => {
    const sample = sampleOf(id);
    return sample && sample.annotated_modules.length > 0 ? [{ sample, label: memberLabel(id) }] : [];
  });
  const title = () => (props.cohort ? cohortTitle(props.cohort, props.samples, props.knownLabel) : (props.example?.name ?? ""));
  const latestName = () => ownComparisons()[0]?.name;
  // The comparison shown inside the cohort view (Anton, 2026-12-22: "it is fine to use the panel"); null shows the list.
  const [viewing, setViewing] = createSignal<{ url: string; title: string } | null>(null);
  const [runsActive, setRunsActive] = createSignal(false);
  // Whom the module picker opens on; null keeps it closed.
  const [picking, setPicking] = createSignal<string[] | null>(null);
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
            <button type="button" class="ui basic label chip-button" title={chipTitle(id)} onClick={() => props.onOpenSample(id)}>
              <SpeciesIcon id={sampleOf(id)?.species_id ?? null} label={sampleOf(id)?.species || null} size={22} />{memberLabel(id)}
              <FamilyLabel sample={sampleOf(id)} />
              <Show when={readingFor(id)}>
                {(r) => <i class={r().state === "failed" ? "red exclamation circle icon chip-state" : "teal sync alternate loading icon chip-state"} aria-hidden="true" />}
              </Show>
              <Show when={members().filter((m) => memberLabel(m) === memberLabel(id)).length > 1}>
                <span class="chip-folder">{id.split("/")[0]}</span>
              </Show>
            </button>
          )}
        </For>
        <For each={pending()}>
          {(id) => (
            <span class="ui basic orange label" title="Not on this machine yet: Download on the About cohort tab">
              <i class="cloud download icon" aria-hidden="true" />{memberLabel(id)}
            </span>
          )}
        </For>
        <For each={gone()}>
          {(id) => (
            <span class="ui basic grey label" title="This sample was removed from this machine">
              <i class="ban icon" aria-hidden="true" />{id}
            </span>
          )}
        </For>
        <Show when={allIds().length === 0}>
          <span class="muted">No sample in this cohort yet: add samples on the About cohort tab.</span>
        </Show>
      </p>
      <ReadingNotice samples={members().flatMap((id) => { const s = sampleOf(id); return s && !speciesProblem(s) ? [s] : []; })} label={memberLabel}
                     user={props.user} readOnly={props.readOnly || props.cohort === null} onShowRuns={() => setTab("runs")}>
        <Show when={editable() && withoutResults().length > 0 && canAnnotate().length > 0 && picking() === null && !runsActive() && !running()}>
          <Notice icon="play circle outline" kind="info">
            <div class="header">Everyone's file is read (normalized). Next: annotation</div>
            <p>
              {namesOf(withoutResults())}: no results yet. Choose the modules and whom to run them on; each person gets a report of their own.
              {members().length > 1 ? " Comparing is a step of its own, for when you decide on it. Started now, it runs what is missing first." : ""}
            </p>
            <button type="button" class="ui small teal button" onClick={() => setPicking(withoutResults().filter((id) => canAnnotate().includes(id)))}>
              <i class="tasks icon" aria-hidden="true" />Choose annotation modules
            </button>
            <Show when={members().length > 1 && compareBlocker() === undefined}>
              <button type="button" class="ui small basic teal button" onClick={() => void compare()}>
                <i class="columns icon" aria-hidden="true" />Compare everyone
              </button>
            </Show>
          </Notice>
        </Show>
      </ReadingNotice>
      <Show when={startError() && tab() !== "about" && tab() !== "reports"}>
        <Notice icon="exclamation circle" kind="negative"><p>The run did not start: {startError()}</p></Notice>
      </Show>
      <Show when={picking()} keyed>
        {(first) => (
          <ModulePicker people={canAnnotate().map((id) => ({ id, label: memberLabel(id) }))} chosenAtFirst={first} user={props.user}
                        onClose={() => setPicking(null)}
                        onStarted={() => { setPicking(null); setRunsActive(true); setTab("runs"); }} />
        )}
      </Show>
      <nav class="ui top attached tabular menu sample-tabs" role="tablist" aria-label="Cohort views">
        <TabButton id="about" current={tab()} onSelect={setTab} icon="info circle" label="About cohort"
                   count={allIds().length} colour="grey" title="Samples in the cohort" warning={unsaved()} />
        <TabButton id="reports" current={tab()} onSelect={setTab} icon="file alternate outline" label="Reports"
                   count={ownComparisons().length + ownReportCount()} colour="pink" title="Comparisons and each sample's reports"
                   running={running()} />
        <TabButton id="prs" current={tab()} onSelect={setTab} icon="chart bar" label="Polygenic scores" colour="orange"
                   running={prsRunning()} />
        <Show when={props.cohort !== null && members().length > 0}>
          <TabButton id="ancestry" current={tab()} onSelect={setTab} icon="globe" label="Ancestry" colour="violet" />
          <Show when={hasKinship()}>
            <TabButton id="family" current={tab()} onSelect={setTab} icon="sitemap" label="Family" colour="purple"
                       running={kinshipRunning()} />
          </Show>
        </Show>
        <Show when={withTables().length > 0}>
          <TabButton id="tables" current={tab()} onSelect={setTab} icon="table" label="Annotated tables" colour="teal"
                     title="The table each module wrote about each person" />
        </Show>
        <TabButton id="runs" current={tab()} onSelect={setTab} icon="history" label="Analysis runs" colour="blue"
                   running={runsActive()} />
      </nav>
      <div class="ui bottom attached segment tab-body sample-tab-body">
        <div hidden={tab() !== "runs"}>
            <RunsTab sampleIds={members()} user={props.user} within label={memberLabel} moduleTitle={props.moduleTitle}
                     onActive={setRunsActive}
                     onFinished={() => { props.onCompared(); props.onDownloaded(); }}
                     onOpenReport={(url, title) => { setViewing({ url, title }); setTab("reports"); }} />
        </div>
        <Switch>
          <Match when={tab() === "tables"}>
            <AnnotatedTables people={withTables()} moduleTitle={props.moduleTitle} />
          </Match>
          <Match when={tab() === "about"}>
            <AboutCohort {...props} members={members()} allIds={allIds()} pending={pending()} gone={gone()}
                         memberLabel={memberLabel} download={download()} downloading={downloading()}
                         onDownload={() => void startDownload()} startError={startError()} shared={shared()}
                         readingFor={readingFor} onRead={(id) => void readFiles([id])}
                         onAnnotate={props.readOnly || props.cohort === null ? undefined : (id) => setPicking([id])}
                         canAnnotate={(id) => canAnnotate().includes(id)}
                         editable={editable()} adding={adding()} onAdding={setAdding} draft={draft} />
          </Match>
          <Match when={tab() === "reports"}>
            <Show when={startError()}>
              <Notice icon="exclamation circle" kind="negative"><p>The comparison did not start: {startError()}</p></Notice>
            </Show>
            <Show when={run()}>
              {(current) => {
                const stale = () => !sameSet(current().ids, members());
                const who = () => current().labels.join(" and ");
                return (
                  <div aria-live="polite">
                    <Switch>
                      <Match when={!finishedJob(current().job)}>
                        <Notice icon="notched circle loading" kind="info">
                          <div class="header">Comparing {who()}</div>
                          <p>
                            New analysis started a comparison of {samplesWord(current().ids.length)} ({current().job.status}).
                            It appears below when it is written, up to a few minutes on whole genomes.
                            <Show when={stale()}> The cohort changed since: this run keeps the samples it started with.</Show>
                          </p>
                        </Notice>
                      </Match>
                      <Match when={current().job.status === "succeeded" && current().job.output_path}>
                        <div class="ui positive icon message comparison-ready">
                          <i class="check circle icon" aria-hidden="true" />
                          <div class="content">
                            <div class="header">The comparison of {who()} is ready</div>
                            <Show when={stale()}><p>It was started before the cohort changed, for those samples only.</p></Show>
                          </div>
                          <a class="ui teal button" href={comparisonUrl(props.user, current().job.output_path ?? "")}
                             target="_blank" rel="noopener"
                             onClick={(event) => {
                               if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
                               event.preventDefault();
                               setViewing({ url: comparisonUrl(props.user, current().job.output_path ?? ""), title: `The comparison of ${who()}` });
                             }}>
                            <i class="columns icon" aria-hidden="true" />Open comparison
                          </a>
                        </div>
                      </Match>
                      <Match when={finishedJob(current().job)}>
                        <Notice icon="exclamation circle" kind="negative">
                          <p>The comparison of {who()} {current().job.status}: {current().job.error ?? "no reason was given"}</p>
                        </Notice>
                      </Match>
                    </Switch>
                  </div>
                );
              }}
            </Show>
            <Show when={!viewing()}><LocalModelSettings /></Show>
            <Show when={viewing()}>
              {(shown) => (
                <div class="report-viewer">
                  <div class="report-viewer-bar">
                    <button type="button" class="ui small basic button" onClick={() => setViewing(null)}>
                      <i class="arrow left icon" aria-hidden="true" />All reports
                    </button>
                    <span class="report-viewer-title">{shown().title}</span>
                    <a class="ui small basic teal button" href={shown().url} target="_blank" rel="noopener">
                      <i class="expand icon" aria-hidden="true" />Full screen
                    </a>
                  </div>
                  <iframe class="report-frame" src={shown().url} title={shown().title} />
                </div>
              )}
            </Show>
            <Show when={!viewing()}>
            <p class="reports-summary">
              {ownComparisons().length} {ownComparisons().length === 1 ? "comparison" : "comparisons"} ·{" "}
              {ownReportCount()} individual {ownReportCount() === 1 ? "report" : "reports"}
            </p>
            <div class="list-heading">Cohort reports: everyone side by side</div>
            <Switch>
              <Match when={props.comparisons.error}>
                <Notice icon="exclamation circle" kind="negative">
                  <p>The comparisons could not be read: {String(props.comparisons.error.message)}</p>
                </Notice>
              </Match>
              <Match when={ownComparisons().length === 0}>
                <p class="muted">No comparison of these samples yet. <b>New analysis → Compare everyone</b> writes one here.</p>
              </Match>
              <Match when={true}>
                <div class="ui divided relaxed selection list">
                  <For each={allComparisons() ? ownComparisons() : ownComparisons().slice(0, SHOWN_COMPARISONS)}>
                    {(comparison) => (
                      <ReportItem
                        href={comparison.url}
                        icon="teal columns"
                        name={`${comparison.labels.join(" and ") || comparison.name}: ${comparisonWords(comparison)}`}
                        fileName={`${comparison.name}\n${comparison.modules.map(props.moduleTitle).join(", ")}`}
                        latest={comparison.name === latestName()}
                        latestWord={running() ? "Last completed" : undefined}
                        action="Open comparison"
                        onOpen={() => setViewing({ url: comparison.url, title: `${comparison.labels.join(" and ") || comparison.name}: ${comparisonWords(comparison)}` })}
                        when={dateFormat.format(new Date(comparison.modified_at))}
                        extra={<>
                          {" "}· a column for each sample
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
            <Show when={ownComparisons().length > SHOWN_COMPARISONS}>
              <button type="button" class="ui small basic button more-comparisons" onClick={() => setAllComparisons(!allComparisons())}>
                <i class={`${allComparisons() ? "angle up" : "angle down"} icon`} aria-hidden="true" />
                {allComparisons() ? "Show the latest only" : `Show ${ownComparisons().length - SHOWN_COMPARISONS} older comparisons`}
              </button>
            </Show>
            <div class="list-heading">Individual reports: one part per person</div>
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
                      <div class="person-heading">
                        <i class="user icon" aria-hidden="true" />{entry.sample.label ?? entry.sample.sample}
                        <span class="muted"> ({entry.sample.user})</span>
                      </div>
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
            </Show>
          </Match>
          <Match when={tab() === "family" && props.cohort !== null && hasKinship()}>
            <KinshipTab user={props.user} cohortId={props.cohort!.cohort_id} label={memberLabel} readOnly={props.readOnly}
                        memberCount={members().length} onRunning={setKinshipRunning} />
          </Match>
          <Match when={tab() === "ancestry" && props.cohort !== null}>
            <AncestryTab target={{ user: props.user, cohortId: props.cohort!.cohort_id }}
                         members={members().map((id) => ({ id, label: memberLabel(id) }))} readOnly={props.readOnly} />
          </Match>
          <Match when={tab() === "prs"}>
            <Show when={props.cohort} fallback={
              <Notice icon="chart bar" kind="info">
                <p>An example is read-only: <b>Make it my cohort</b> (About cohort) to score it.</p>
              </Notice>
            }>
              {(cohort) => (
                <CohortPrsTab sourceKey={`${props.user}/${cohort().cohort_id}`} members={members()} label={memberLabel}
                              readOnly={props.readOnly} onRunning={setPrsRunning}
                              load={() => getCohortPrs(props.user, cohort().cohort_id)}
                              chart={(ids) => getCohortPrsChart(props.user, cohort().cohort_id, ids, seriesNames(cohort().members, memberLabel))}
                              summary={(ids) => getPrsSummary(`/api/users/${encodeURIComponent(props.user)}/cohorts/${cohort().cohort_id}`, ids)}
                              score={(ids) => startCohortPrs(props.user, cohort().cohort_id, ids)} />
              )}
            </Show>
          </Match>
        </Switch>
      </div>
    </section>
  );
}

export type SaveState = "idle" | "saving" | "saved" | "failed";

/** About cohort's name and About text as typed, and whether each was saved, held by the cohort view. */
export interface AboutDraft {
  name: Signal<string>;
  about: Signal<string>;
  nameState: Signal<SaveState>;
  aboutState: Signal<SaveState>;
  /** How many saves each field has sent; kept here, not in About, so an answer arriving after a tab switch is still
   * matched against the latest save. */
  sent: { name: number; about: number };
}

/** Saving… / Saved / Not saved, beside a field saved on change (astra, 653706197, item 4). */
/** `reason` is why the server refused what was typed: the same text would be refused again, so no retry is offered. */
export function SaveNote(props: { state: SaveState; onRetry: () => void; reason?: string | null }) {
  return (
    <Switch>
      <Match when={props.state === "saving"}><span class="save-note muted"><i class="notched circle loading icon" />Saving…</span></Match>
      <Match when={props.state === "saved"}><span class="save-note saved"><i class="check icon" />Saved</span></Match>
      <Match when={props.state === "failed"}>
        <span class="save-note failed">
          <i class="exclamation triangle icon" />Not saved{props.reason ? `: ${props.reason}` : " "}
          <Show when={!props.reason}><button type="button" class="link-button" onClick={() => props.onRetry()}>retry</button></Show>
        </span>
      </Match>
    </Switch>
  );
}

/** About cohort: the name and About text (editable, each saying when it is saved), who is in it with where each file
 * is, Download for genomes not here yet, Add samples, Remove with Undo, and Delete. */
/** "17 modules compared side by side; Drug Response shown separately for each sample", the report's own count. */
export function comparedWords(compared: number, separate: string[]): string {
  if (compared === 0 && separate.length === 0) return "";
  const names = separate.length < 2 ? separate.join("") : `${separate.slice(0, -1).join(", ")} and ${separate.at(-1)}`;
  const count = `${compared} ${compared === 1 ? "module" : "modules"} compared side by side`;
  return separate.length ? `${count}; ${names} shown separately for each sample` : count;
}

function AboutCohort(props: ViewProps & {
  members: string[];
  allIds: string[];
  pending: string[];
  gone: string[];
  memberLabel: (id: string) => string;
  download: JobView | null;
  downloading: boolean;
  onDownload: () => void;
  startError: string | null;
  /** Where the reading of a member's file stands (`jobsFeed.readingOf`). */
  readingFor: (id: string) => Reading | null;
  onRead: (id: string) => void;
  /** Opens the module picker on one person; undefined where nothing may be run (an example, a public demo). */
  onAnnotate?: (id: string) => void;
  canAnnotate: (id: string) => boolean;
  shared: string[];
  editable: boolean;
  adding: boolean;
  onAdding: (on: boolean) => void;
  draft: AboutDraft;
}) {
  const [query, setQuery] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [name, setName] = props.draft.name;
  const [about, setAbout] = props.draft.about;
  const [nameState, setNameState] = props.draft.nameState;
  const [aboutState, setAboutState] = props.draft.aboutState;
  const [undo, setUndo] = createSignal<{ label: string; members: string[] } | null>(null);
  /** The one species every member is of, so a file added to a cohort of dogs starts as a dog's; null otherwise. */
  const membersSpecies = (): string | null => {
    const all = new Set(props.members.map((id) => sampleOf(id)?.species_id ?? null));
    return all.size === 1 ? ([...all][0] ?? null) : null;
  };
  let picker: HTMLDivElement | undefined;
  let search: HTMLInputElement | undefined;
  const sampleOf = (id: string) => props.samples.find((s) => s.sample_id === id);

  const change = async (c: CohortChange): Promise<boolean> => {
    setBusy(true);
    const ok = await props.onChange(c);
    setBusy(false);
    return ok;
  };
  // Each field's saves are numbered; an answer is applied only to the save it belongs to, and only while the field
  // still holds the text that was sent (astra, round 3: an answer for the first draft marked a second, unsent one
  // "Saved"). Edited meanwhile, the field stays unsaved and its own blur sends it. The count is the cohort view's, not
  // About's: a fresh count after a tab switch let the first draft's late answer clear the second's "Not saved" (round 4).
  const sent = props.draft.sent;
  const save = async (field: keyof typeof sent, c: CohortChange, current: () => string, value: string,
                      setState: (s: SaveState) => void) => {
    const revision = ++sent[field];
    setState("saving");
    const ok = await change(c);
    if (revision !== sent[field]) return;
    if (current() !== value) setState("idle");
    else setState(ok ? "saved" : "failed");
  };
  const saveName = () => {
    const value = name().trim();
    if (value !== (props.cohort?.name ?? "")) void save("name", { name: value }, () => name().trim(), value, setNameState);
  };
  const saveAbout = () => {
    const value = about();
    if (value.trim() !== (props.cohort?.description ?? "")) {
      void save("about", { description: value }, about, value, setAboutState);
    }
  };
  const remove = async (id: string) => {
    const before = props.allIds;
    if (await change({ members: before.filter((m) => m !== id) })) setUndo({ label: props.memberLabel(id), members: before });
  };
  const add = async (id: string) => {
    setUndo(null);
    await change({ members: [...props.allIds, id] });
  };
  const openPicker = () => {
    props.onAdding(!props.adding);
    // Into view and ready to type once drawn (it opened below the fold at 1600×900).
    queueMicrotask(() => requestAnimationFrame(() => {
      // Its heading near the top, so the first candidates show below the search (astra: at 1366×768 the frame ended
      // before the first one).
      picker?.scrollIntoView({ behavior: "smooth", block: "start" });
      // Without preventScroll the focus jumps to the input at once and cancels the smooth scroll halfway.
      search?.focus({ preventScroll: true });
    }));
  };

  const candidates = () => {
    const q = query().trim().toLowerCase();
    return props.samples.filter(
      (sample) =>
        !props.allIds.includes(sample.sample_id) &&
        (!q || [sample.sample, sample.label ?? "", sample.user, ...sample.aliases].some((t) => t.toLowerCase().includes(q))),
    );
  };
  // Public genomes not on this machine, under the id each gets once downloaded into this cohort's folder
  // (`<user>/<file stem>`, the API's `future_sample_id`); the cohort's own Download then fetches them.
  const toFetch = () => {
    const q = query().trim().toLowerCase();
    return (props.downloadable ?? [])
      .map((genome) => ({ genome, id: `${props.user}/${genome.filename.replace(/\.vcf(\.gz)?$/, "")}` }))
      .filter(({ genome, id }) =>
        !props.allIds.includes(id) &&
        (!q || [genome.label, genome.alias, genome.filename].some((t) => t.toLowerCase().includes(q))));
  };
  // A candidate that looks like a sample already in the cohort: the same label (a public genome's person) or the same
  // file name in another folder. Adding it stays possible, as a deliberate second analysis of one person.
  const repeats = (sample: SampleInfo) => {
    const label = sample.label ?? sample.sample;
    return props.allIds.find((id) => props.memberLabel(id) === label || id.split("/").pop() === sample.sample);
  };
  const sharesWith = (sample: SampleInfo) => props.shared.filter((m) => sample.annotated_modules.includes(m));

  return (
    <div class="about-cohort">
      <div class="list-heading">About this cohort</div>
      <table class="ui very basic definition table about-table">
        <tbody>
          <tr>
            <td>Name</td>
            <td>
              <Show when={props.editable} fallback={props.cohort?.name || props.example?.name || <span class="muted">Unnamed</span>}>
                <div class="field-with-note">
                  <div class="ui fluid input">
                    <input type="text" maxLength={NAME_MAX} placeholder="Name this cohort" aria-label="Cohort name"
                           value={name()} onInput={(event) => { setName(event.currentTarget.value); setNameState("idle"); }}
                           onChange={saveName}
                           onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); }} />
                  </div>
                  <SaveNote state={nameState()} onRetry={saveName} />
                </div>
              </Show>
            </td>
          </tr>
          <tr>
            <td>About</td>
            <td>
              <Show when={props.editable} fallback={props.example?.description || <span class="muted">None</span>}>
                <div class="field-with-note">
                  <div class="ui form">
                    <textarea rows={3} maxLength={NOTES_MAX} placeholder="Who is in this cohort and why they are compared"
                              aria-label="About the cohort" value={about()}
                              onInput={(event) => { setAbout(event.currentTarget.value); setAboutState("idle"); }}
                              onBlur={saveAbout} />
                  </div>
                  <SaveNote state={aboutState()} onRetry={saveAbout} />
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
            <td>Modules run on every sample</td>
            <td>
              <Show when={props.shared.length > 0}
                    fallback={
                      <span class="muted">
                        {props.members.length < 2
                          ? "Add at least two samples to compare them."
                          : "None yet. Annotate each sample below, or several at once with New analysis; compare them when you decide to."}
                      </span>
                    }>
                <details class="shared-modules">
                  <summary>
                    {comparedWords(props.shared.filter(props.moduleMerged).length,
                                   props.shared.filter((m) => !props.moduleMerged(m)).map(props.moduleTitle))}
                  </summary>
                  <ul>
                    <For each={props.shared.map(props.moduleTitle).sort((x, y) => x.localeCompare(y))}>
                      {(title) => <li>{title}</li>}
                    </For>
                  </ul>
                </details>
              </Show>
            </td>
          </tr>
        </tbody>
      </table>
      <Show when={props.example}>
        <p class="muted">An example is read-only. <b>Make it my cohort</b> copies it into My cohorts, where you can rename it and add or remove samples.</p>
      </Show>

      <div class="list-heading">Who is in it <span class="muted">({samplesWord(props.allIds.length)})</span></div>
      <Show when={undo()}>
        {(last) => (
          <div class="ui message undo-strip">
            Removed {last().label} from the cohort.{" "}
            <button type="button" class="link-button" disabled={busy()}
                    onClick={async () => { if (await change({ members: last().members })) setUndo(null); }}>Undo</button>
          </div>
        )}
      </Show>
      <Show when={props.allIds.length > 0} fallback={<p class="muted">No sample yet. Upload files below, or add samples already on this machine.</p>}>
        <div class="table-scroll-x">
        <table class="ui very basic table members-table phone-labelled">
          <thead>
            <tr><th>Sample</th><th>File</th><th>Genome</th><th>Sex</th><th>Licence</th><th>Normalized</th><th>Modules</th><th>Where</th><th /></tr>
          </thead>
          <tbody>
            <For each={props.members}>
              {(id) => {
                const sample = () => sampleOf(id);
                return (
                  <tr>
                    <td><b>{props.memberLabel(id)}</b></td>
                    <td class="file-cell" data-label="File">{sample()?.sample ?? id.split("/").pop()} <span class="muted">({id.split("/")[0]})</span></td>
                    <td data-label="Genome">{(() => { const s = sample(); return s ? buildText(s) : "?"; })()}</td>
                    <td data-label="Sex" data-empty={sample()?.sex ? undefined : ""}>{sample()?.sex ?? ""}</td>
                    <td data-label="Licence" data-empty={sample()?.license ? undefined : ""}>{sample()?.license ?? ""}</td>
                    <td data-label="Normalized">
                      <Switch>
                        <Match when={props.readingFor(id)?.state === "reading"}><i class="teal sync alternate loading icon" aria-hidden="true" />Being read</Match>
                        <Match when={props.readingFor(id)?.state === "queued"}><i class="grey clock outline icon" aria-hidden="true" />Waiting</Match>
                        <Match when={sample()?.normalized}><i class="green check icon" aria-hidden="true" />Yes</Match>
                        <Match when={true}>
                          <Show when={props.readingFor(id)} fallback="Not yet"><span class="red-text">Failed</span></Show>
                          <Show when={props.onAnnotate}>
                            <button type="button" class="ui mini basic teal button in-cell" onClick={() => props.onRead(id)}>Normalize</button>
                          </Show>
                        </Match>
                      </Switch>
                    </td>
                    <td data-label="Modules">
                      {sample()?.annotated_modules.length ?? 0}
                      <Show when={props.onAnnotate && props.canAnnotate(id)}>
                        <button type="button" class="ui mini basic teal button in-cell" aria-label={`Annotate ${props.memberLabel(id)}`}
                                onClick={() => props.onAnnotate?.(id)}>Annotate</button>
                      </Show>
                    </td>
                    <td data-label="Where"><i class="green check icon" aria-hidden="true" />On this machine</td>
                    <td class="row-actions">
                      <button type="button" class="ui mini basic button" onClick={() => props.onOpenSample(id)}>Open sample</button>
                      <Show when={props.editable}>
                        <button type="button" class="ui mini basic button" disabled={busy()} onClick={() => void remove(id)}>
                          <i class="delete icon" aria-hidden="true" />Remove from cohort
                        </button>
                      </Show>
                    </td>
                  </tr>
                );
              }}
            </For>
            <For each={[...props.pending, ...props.gone]}>
              {(id) => {
                const gone = () => props.gone.includes(id);
                return (
                  <tr class="pending-row" classList={{ "gone-row": gone() }}>
                    <td><b>{props.memberLabel(id)}</b></td>
                    <td class="file-cell" data-label="File">{id.split("/").pop()} <span class="muted">({id.split("/")[0]})</span></td>
                    <td colspan="5" class="muted">{gone() ? "This sample was removed from this machine" : "Known once downloaded"}</td>
                    <td data-label="Where">
                      <Show when={gone()} fallback={<><i class="orange cloud download icon" aria-hidden="true" />To download</>}>
                        <i class="grey ban icon" aria-hidden="true" />Not here any more
                      </Show>
                    </td>
                    <td class="row-actions" data-empty={props.editable ? undefined : ""}>
                      <Show when={props.editable}>
                        <button type="button" class="ui mini basic button" disabled={busy()} onClick={() => void remove(id)}>
                          <i class="delete icon" aria-hidden="true" />Remove from cohort
                        </button>
                      </Show>
                    </td>
                  </tr>
                );
              }}
            </For>
          </tbody>
        </table>
        </div>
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
          <button type="button" class="ui teal button" aria-expanded={props.adding} onClick={openPicker}>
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
        <div class="ui segment add-samples" ref={picker}>
          <div class="add-samples-head">
            <b>Add samples to the cohort</b>
            <button type="button" class="ui small basic button" onClick={() => props.onAdding(false)}>Done</button>
          </div>
          <h4 class="add-samples-part">From a file</h4>
          <SampleSources folder={props.user} species={membersSpecies()}
                         onPlaced={async (placed) => {
                           const cohort = props.cohort;
                           const joined = cohort !== null && props.onJoin !== undefined
                             && await props.onJoin(cohort.cohort_id, placed.map((s) => s.sample_id));
                           return joined ? ` to ${cohort?.name || "this cohort"}` : null;
                         }} />
          <div class="add-samples-head">
            <h4 class="add-samples-part">Already on this machine</h4>
            <div class="ui small icon input">
              <input ref={search} type="search" placeholder="Search a name or folder" aria-label="Search the samples to add"
                     value={query()} onInput={(event) => setQuery(event.currentTarget.value)} />
              <i class="search icon" aria-hidden="true" />
            </div>
          </div>
          <Show when={candidates().length > 0 || toFetch().length > 0} fallback={<p class="muted">No other sample{query() ? ` matches “${query()}”` : " on this machine or to download"}.</p>}>
            <ul class="add-list">
              <For each={candidates()}>
                {(sample) => {
                  const repeat = () => repeats(sample);
                  return (
                    <li classList={{ "add-repeat": repeat() !== undefined }}>
                      <span class="add-name">
                        <b>{sample.label ?? sample.sample}</b>{" "}
                        <span class="ui mini basic label"><i class="folder icon" aria-hidden="true" />{sample.user}</span>{" "}
                        <span class="muted">
                          {sample.annotated_modules.length} modules
                          <Show when={props.shared.length > 0}>
                            {" "}· {sharesWith(sample).length > 0
                              ? `has ${sharesWith(sample).map(props.moduleTitle).join(", ")}`
                              : "has none of the modules every sample here has"}
                          </Show>
                        </span>
                        {/* The warning and its Add anyway in one box, read together (astra's round 2, item 4). */}
                        <Show when={repeat()}>
                          {(same) => (
                            <span class="repeat-note">
                              <span>
                                <i class="exclamation triangle icon" aria-hidden="true" />
                                Looks like {props.memberLabel(same())} ({same().split("/")[0]}), already in the cohort: add it only for a second analysis of the same person.
                              </span>
                              <button type="button" class="ui mini orange button" disabled={busy()}
                                      onClick={() => void add(sample.sample_id)}>
                                <i class="plus icon" aria-hidden="true" />Add anyway
                              </button>
                            </span>
                          )}
                        </Show>
                      </span>
                      <Show when={repeat() === undefined}>
                        <button type="button" class="ui mini teal button" disabled={busy()} onClick={() => void add(sample.sample_id)}>
                          <i class="plus icon" aria-hidden="true" />Add
                        </button>
                      </Show>
                    </li>
                  );
                }}
              </For>
              <For each={toFetch()}>
                {({ genome, id }) => (
                  <li class="add-download">
                    <span class="add-name">
                      <b>{genome.label}</b>{" "}
                      <span class="ui mini basic orange label"><i class="cloud download icon" aria-hidden="true" />Public genome, to download</span>{" "}
                      <span class="muted">{genome.filename} · {genome.reference_genome} · {genome.license}. It joins the cohort now; Download above fetches it from Zenodo.</span>
                    </span>
                    <button type="button" class="ui mini teal button" disabled={busy()} onClick={() => void add(id)}>
                      <i class="plus icon" aria-hidden="true" />Add
                    </button>
                  </li>
                )}
              </For>
            </ul>
          </Show>
        </div>
      </Show>
      <Show when={props.members.length > 0}>
        <SampleQualityTable members={props.members.map((id) => ({ id, label: props.memberLabel(id) }))} />
      </Show>
    </div>
  );
}
