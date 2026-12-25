import { AncestryTab } from "./AncestryTab";
import { SpeciesIcon } from "./SpeciesIcon";
import { createResource, createSignal, For, Match, Show, Switch, type JSX } from "solid-js";
import LocalModelSettings from "./LocalModelSettings";
import { getPrsSummary, getSamplePrs, getSamplePrsChart, listReports, startReading, startSamplePrs, reportUrl, reportDownloadUrl, buildText, canDo, speciesProblem, type ReportFile, type SampleInfo } from "../api/client";
import { CohortPrsTab } from "./CohortPrs";
import { ModulePicker } from "./ModulePicker";
import { PredictionPanel } from "./PredictionPanel";
import { RunsTab } from "./Runs";
import { AnnotatedTables } from "./AnnotatedTables";
import { SampleFiles } from "./SampleFiles";
import { Notice } from "./Fomantic";
import { SampleQualityTable } from "./SampleQuality";
import { normalizeWords, ReadingNotice } from "./Reading";
import { readingOf, useJobs } from "./jobsFeed";

export const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

/** A report's file name as a reader's title: the timestamp and extension dropped, words spaced, first capitalised
 * ("longevity_variants_20261214_160505.html" reads "Longevity variants"). The file name stays as its tooltip. */
export function reportTitle(fileName: string): string {
  const stem = fileName.replace(/\.html$/i, "").replace(/_\d{8}_\d{6}$/, "").replace(/[_-]+/g, " ").trim();
  // A run of several modules is written as `report_<time>.html`: the report's own title says what it is.
  if (stem.toLowerCase() === "report") return "Genomic Analysis Report";
  return stem ? stem.charAt(0).toUpperCase() + stem.slice(1) : fileName;
}
// Reports a prediction model wrote (predictions/report.py names them after the model), listed apart from the
// genomic analysis reports.
export const PREDICTION_REPORT = /variant_effects/i;

export function sampleTitle(sample: SampleInfo): string {
  return sample.label ? `${sample.label} (${sample.sample})` : sample.sample;
}

function reportSize(report: ReportFile): string {
  return report.size_bytes >= 1e6 ? `${(report.size_bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(report.size_bytes / 1e3)} kB`;
}

/** One run the New analysis menu offers: what it gives in one line, and the tab its result lands in. A run with
 * `disabled` set says why instead of running. */
export interface AnalysisItem {
  icon: string;
  title: string;
  description: string;
  /** The tab the result appears in, named in the item so the link between the menu and the tabs is visible. */
  tab: string;
  disabled?: string;
  run?: () => void;
}

/** New analysis: the runs a sample or a cohort can start, each saying what it gives and which tab it fills. */
export function NewAnalysisMenu(props: { items: AnalysisItem[] }) {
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
          <For each={props.items}>
            {(item) => (
              <button type="button" role="menuitem" class="new-analysis-item" disabled={item.disabled !== undefined}
                      onClick={() => { setOpen(false); item.run?.(); }}>
                <i class={`${item.icon} icon`} aria-hidden="true" />
                <span>
                  <b>{item.title}</b>
                  <small>{item.disabled ?? item.description}</small>
                  <span class="ui mini basic teal label lands-in"><i class="arrow right icon" aria-hidden="true" />{item.tab} tab</span>
                </span>
              </button>
            )}
          </For>
        </div>
      </Show>
    </div>
  );
}

export function ReportItem(props: {
  href: string;
  name: string;
  when: string;
  size?: string;
  icon: string;
  extra?: JSX.Element;
  fileName?: string;
  latest?: boolean;
  /** The badge's word for the latest item: "Last completed" while a newer run goes (astra's round 2, item 5). */
  latestWord?: string;
  action?: string;
  /** Opens the report in the app instead (a plain click); a middle click or Ctrl+click still opens it in a new tab. */
  onOpen?: () => void;
}) {
  const click = (event: MouseEvent) => {
    if (!props.onOpen || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    props.onOpen();
  };
  return (
    <a class="item report-item" href={props.href} target="_blank" rel="noopener" title={props.fileName} onClick={click}>
      <i class={`large ${props.icon} icon`} aria-hidden="true" />
      <div class="content">
        <div class="header">
          {props.name}
          <Show when={props.latest}> <span class="ui mini teal label">{props.latestWord ?? "Latest"}</span></Show>
        </div>
        <div class="description">
          {props.when}
          <Show when={props.size}> · {props.size}</Show>
          {props.extra}
        </div>
      </div>
      <Show when={props.action}>
        <span class="ui small basic teal button report-open">{props.action}</span>
      </Show>
    </a>
  );
}

/** A report in a list: opens it in a new tab, with a button beside it that saves it as a file (the old app's
 * download button; `.../download`). */
export const sampleReportItem = (sample: SampleInfo, report: ReportFile) => (
  <div class="report-row">
    <ReportItem
      href={reportUrl(sample, report)}
      name={reportTitle(report.name)}
      fileName={report.name}
      when={dateFormat.format(new Date(report.modified_at))}
      size={reportSize(report)}
      icon={PREDICTION_REPORT.test(report.name) ? "teal microchip" : "pink file alternate outline"}
    />
    <a class="ui mini basic teal icon button report-download" href={reportDownloadUrl(sample, report)} download={report.name}
       title={`Download ${report.name}`} aria-label={`Download ${report.name}`}>
      <i class="download icon" aria-hidden="true" />
    </a>
  </div>
);

export type TabId = string;

/** A tab of the approved look (docs/ui_mockups/old_ui_tabs.html): its icon, label and count, and a running badge
 * that pulses while an analysis is filling it. */
export function TabButton(props: {
  id: TabId;
  current: TabId;
  onSelect: (id: TabId) => void;
  icon: string;
  label: string;
  count?: number | null;
  colour: string;
  title?: string;
  running?: boolean;
  /** A problem the tab holds, said on its button so it is seen from the other tabs (a save that failed). */
  warning?: string;
}) {
  const active = () => props.current === props.id;
  return (
    <button type="button" role="tab" class="item" classList={{ active: active(), "tab-running": props.running === true }}
            aria-selected={active()} onClick={() => props.onSelect(props.id)}>
      <i class={`${props.icon} icon`} aria-hidden="true" />
      {props.label}
      <Show when={props.running}>
        <span class="ui mini circular blue label running-badge" title="An analysis is running for this tab">
          <i class="sync alternate loading icon" aria-hidden="true" />
        </span>
      </Show>
      <Show when={props.warning}>
        {(warning) => (
          <span class="ui mini circular red label" title={warning()} aria-label={warning()}>
            <i class="exclamation icon" aria-hidden="true" />
          </span>
        )}
      </Show>
      <Show when={!props.warning && !props.running && props.count !== null && props.count !== undefined}>
        <span class={`ui mini circular ${props.colour} label`} title={props.title}>{props.count}</span>
      </Show>
    </button>
  );
}

type SampleTab = "reports" | "prs" | "files";

/** The main area with one sample selected (D5): the "Results for" banner as its header, then three tabs, in the
 * order people use them: Reports (what they came for, opened first), Polygenic scores, and Files (the technical
 * view). Each badge counts what its tab lists. */
export function SampleView(props: { sample: SampleInfo; readOnly: boolean; moduleTitle: (name: string) => string; onChanged?: () => void }) {
  const [tab, setTab] = createSignal<string>("reports");
  const [runsActive, setRunsActive] = createSignal(false);
  const [picking, setPicking] = createSignal(false);
  const [predicting, setPredicting] = createSignal(false);
  const [reports] = createResource(() => props.sample, listReports);
  const genomic = () => (reports() ?? []).filter((report) => !PREDICTION_REPORT.test(report.name));
  const predictions = () => (reports() ?? []).filter((report) => PREDICTION_REPORT.test(report.name));
  // A run or a tab shows only where the app can do it for the sample's species (a dog has no modules or scores yet).
  const problem = () => speciesProblem(props.sample);
  const items = (): AnalysisItem[] => allItems().filter((item) => item.shown !== false);
  const showPrs = () => canDo(props.sample, "prs");
  const feed = useJobs();
  const reading = () => readingOf(feed.jobs(), props.sample.sample_id, props.sample.normalized);
  const [readProblem, setReadProblem] = createSignal<string | null>(null);
  const readFile = async () => {
    setReadProblem(null);
    try {
      await startReading(props.sample.user, [props.sample.sample_id]);
      setTab("runs");
    } catch (error) {
      setReadProblem(String((error as Error).message));
    }
  };
  const allItems = (): (AnalysisItem & { shown?: boolean })[] => [
    {
      shown: canDo(props.sample, "annotation_modules"),
      icon: "file import",
      title: "Normalize the file",
      description: normalizeWords(props.sample.normalized ? 0 : 1, 1),
      tab: "Analysis runs",
      disabled: props.readOnly ? "Turned off on this public demo." : reading() !== null && reading()?.state !== "failed" ? "The file is being read already." : undefined,
      run: () => void readFile(),
    },
    {
      shown: canDo(props.sample, "annotation_modules"),
      icon: "tasks",
      title: "Choose annotation modules",
      description: "Pick modules, run them, get a report.",
      tab: "Analysis runs",
      disabled: props.readOnly ? "Turned off on this public demo: its reports were written beforehand." : undefined,
      run: () => { setPredicting(false); setPicking(true); },
    },
    {
      shown: canDo(props.sample, "predictions"),
      icon: "microchip",
      title: "Run a prediction",
      description: "Score variants with a genome model.",
      tab: "Reports",
      disabled: props.readOnly
        ? "Turned off on this public demo: a run holds a CPU for many minutes. Install locally to run one."
        : undefined,
      run: () => { setPicking(false); setPredicting(true); },
    },
  ];
  return (
    <section class="view" aria-live="polite">
      <div class="banner">
        <i class="dna icon" aria-hidden="true" />
        <span>Results for <strong>{sampleTitle(props.sample)}</strong></span>
        <span class="spacer" />
        <Show when={items().length > 0}><NewAnalysisMenu items={items()} /></Show>
      </div>
      <p class="view-meta">
        <span class="ui basic label"><i class="folder icon" aria-hidden="true" />Folder {props.sample.user}</span>
        <Show when={props.sample.species}>
          <span class="ui basic label"><SpeciesIcon id={props.sample.species_id} label={props.sample.species} size={24} />{props.sample.species}</span>
        </Show>
        <span class="ui basic label" classList={{ orange: Boolean(props.sample.lifted_from) }}
              title={props.sample.lifted_from ? `The file was written on ${props.sample.lifted_from} and lifted to ${props.sample.analysed_build} when it was read; positions the chain could not carry are left out.` : undefined}>
          <i class="dna icon" aria-hidden="true" />{buildText(props.sample)}
        </span>
        <Show when={props.sample.sex}>
          <span class="ui basic label"><i class="user icon" aria-hidden="true" />{props.sample.sex}</span>
        </Show>
        <Show when={props.sample.license}>
          <span class="ui teal label"><i class="balance scale icon" aria-hidden="true" />licence {props.sample.license}</span>
        </Show>
      </p>
      <Show when={problem()}>
        {(text) => <Notice icon="paw" kind="warning"><div class="header">Nothing can be analysed for this species</div><p>{text()}</p></Notice>}
      </Show>
      <Show when={!problem() && items().length === 0}>
        <Notice icon="paw" kind="info">
          <div class="header">No analysis for {props.sample.species ?? "this species"} yet</div>
          <p>The modules, polygenic scores and prediction models here are all for human genomes. The file can be kept, read and looked at under Files.</p>
        </Notice>
      </Show>
      <Show when={readProblem()}>
        <Notice icon="exclamation circle" kind="negative"><p>The normalization did not start: {readProblem()}</p></Notice>
      </Show>
      <Show when={picking()}>
        <ModulePicker people={[{ id: props.sample.sample_id, label: sampleTitle(props.sample) }]} user={props.sample.user}
                      onClose={() => setPicking(false)}
                      onStarted={() => { setPicking(false); setRunsActive(true); setTab("runs"); }} />
      </Show>
      <Show when={predicting()}>
        <PredictionPanel sample={props.sample} who={sampleTitle(props.sample)} onClose={() => setPredicting(false)}
                         onStarted={() => { setPredicting(false); setRunsActive(true); setTab("runs"); }} />
      </Show>
      <Show when={!problem()}>
        <ReadingNotice samples={[props.sample]} label={() => sampleTitle(props.sample)} user={props.sample.user}
                       readOnly={props.readOnly} onShowRuns={() => setTab("runs")}>
          <Show when={canDo(props.sample, "annotation_modules") && props.sample.annotated_modules.length === 0
                      && !props.readOnly && !picking() && !runsActive()}>
            <Notice icon="play circle outline" kind="info">
              <div class="header">The file is read. No analysis has been run yet</div>
              <p>Pick modules to get a report; polygenic scores and ancestry have tabs of their own below.</p>
              <button type="button" class="ui small teal button" onClick={() => { setPredicting(false); setPicking(true); }}>
                <i class="tasks icon" aria-hidden="true" />Choose annotation modules
              </button>
            </Notice>
          </Show>
        </ReadingNotice>
      </Show>
      <nav class="ui top attached tabular menu sample-tabs" role="tablist" aria-label="Sample views">
        <TabButton id="reports" current={tab()} onSelect={setTab} icon="file alternate outline" label="Reports"
                   count={props.sample.reports} colour="pink" title="Reports written" />
        <Show when={showPrs()}>
          <TabButton id="prs" current={tab()} onSelect={setTab} icon="chart bar" label="Polygenic scores" colour="orange" />
        </Show>
        <Show when={canDo(props.sample, "ancestry")}>
          <TabButton id="ancestry" current={tab()} onSelect={setTab} icon="globe" label="Ancestry" colour="violet" />
        </Show>
        <Show when={props.sample.annotated_modules.length > 0}>
          <TabButton id="tables" current={tab()} onSelect={setTab} icon="table" label="Annotated tables"
                     count={props.sample.annotated_modules.length} colour="teal" title="Modules with a table" />
        </Show>
        <TabButton id="files" current={tab()} onSelect={setTab} icon="folder open outline" label="Files"
                   count={props.sample.annotated_modules.length} colour="grey" title="Modules annotated" />
        <TabButton id="runs" current={tab()} onSelect={setTab} icon="history" label="Analysis runs" colour="blue"
                   running={runsActive()} />
      </nav>
      <div class="ui bottom attached segment tab-body sample-tab-body">
        {/* Always mounted, shown on its tab: it watches the runs, so a run that ends while another tab is open still
            refreshes the reports and the badge. */}
        <div hidden={tab() !== "runs"}>
            <RunsTab sampleIds={[props.sample.sample_id]} user={props.sample.user}
                     label={(id) => (id === props.sample.sample_id ? sampleTitle(props.sample) : id.split("/").pop() ?? id)}
                     onActive={setRunsActive} onFinished={() => props.onChanged?.()} />
        </div>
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
                  <p>This sample has no report yet. <Show when={items().length > 0} fallback={<>No analysis exists for its species yet, so none can be written.</>}>A report is written when an analysis finishes: start one with New analysis.</Show></p>
                </Notice>
              </Match>
              <Match when={reports()}>
                <Show when={genomic().length > 0}>
                  <div class="list-heading">Genomic analysis reports</div>
                  <div class="ui divided relaxed selection list">
                    <For each={genomic()}>{(report) => sampleReportItem(props.sample, report)}</For>
                  </div>
                </Show>
                <Show when={predictions().length > 0}>
                  <div class="list-heading">Prediction reports</div>
                  <div class="ui divided relaxed selection list">
                    <For each={predictions()}>{(report) => sampleReportItem(props.sample, report)}</For>
                  </div>
                </Show>
              </Match>
            </Switch>
            <LocalModelSettings />
          </Match>
          <Match when={tab() === "prs" && showPrs()}>
            <CohortPrsTab sourceKey={props.sample.sample_id} members={[props.sample.sample_id]}
                          label={() => sampleTitle(props.sample)} readOnly={props.readOnly}
                          load={() => getSamplePrs(props.sample)}
                          chart={(ids) => getSamplePrsChart(props.sample, ids, sampleTitle(props.sample))}
                          summary={(ids) => getPrsSummary(`/api/samples/${encodeURIComponent(props.sample.user)}/${encodeURIComponent(props.sample.sample)}`, ids)}
                          score={(ids) => startSamplePrs(props.sample, ids)}
                          emptyHint="No score has been computed for this sample yet." />
          </Match>
          <Match when={tab() === "ancestry" && canDo(props.sample, "ancestry")}>
            <AncestryTab target={{ sample: props.sample }} members={[{ id: props.sample.sample_id, label: sampleTitle(props.sample) }]}
                         readOnly={props.readOnly} />
          </Match>
          <Match when={tab() === "tables"}>
            <AnnotatedTables people={[{ sample: props.sample, label: sampleTitle(props.sample) }]} moduleTitle={props.moduleTitle} />
          </Match>
          <Match when={tab() === "files"}>
            <Show when={props.sample.normalized}>
              <SampleQualityTable members={[{ id: props.sample.sample_id, label: sampleTitle(props.sample) }]} />
            </Show>
            <Show when={!props.sample.normalized}>
              <p class="muted">The file's quality and its tables show here once it is read.</p>
            </Show>
            <Show when={props.sample.normalized}>
              <SampleFiles sample={props.sample} readOnly={props.readOnly} />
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
