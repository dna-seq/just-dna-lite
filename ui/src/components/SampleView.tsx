import { createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import { listReports, reportUrl, type ReportFile, type SampleInfo } from "../api/client";
import { Banner, Notice } from "./Fomantic";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function sampleTitle(sample: SampleInfo): string {
  return sample.label ? `${sample.label} (${sample.sample})` : sample.sample;
}

function reportSize(report: ReportFile): string {
  return report.size_bytes >= 1e6 ? `${(report.size_bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(report.size_bytes / 1e3)} kB`;
}

type SampleTab = "analysis" | "reports";

/** The main area with one sample selected (D5), or a person's tab in an open cohort (`nested`, no banner): its tabs. Analysis lists the modules its latest run annotated;
 * Reports lists the reports written for it. Polygenic scores and Predictions join as their API routes land. */
export function SampleView(props: { sample: SampleInfo; nested?: boolean }) {
  const [tab, setTab] = createSignal<SampleTab>("analysis");
  const [reports] = createResource(() => props.sample, listReports);
  return (
    <section class="view" aria-live="polite">
      <Show when={!props.nested}>
        <Banner icon="dna" lead="Results for" title={sampleTitle(props.sample)} />
      </Show>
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
      <nav class="ui top attached tabular menu" role="tablist" aria-label="Sample views">
        <button type="button" role="tab" class="item" classList={{ active: tab() === "analysis" }}
                aria-selected={tab() === "analysis"} onClick={() => setTab("analysis")}>
          <i class="stethoscope icon" aria-hidden="true" />
          Analysis
          <span class="ui mini circular teal label" title="Modules annotated">{props.sample.annotated_modules.length}</span>
        </button>
        <button type="button" role="tab" class="item" classList={{ active: tab() === "reports" }}
                aria-selected={tab() === "reports"} onClick={() => setTab("reports")}>
          <i class="file alternate outline icon" aria-hidden="true" />
          Reports
          <span class="ui mini circular pink label" title="Reports written">{props.sample.reports}</span>
        </button>
      </nav>
      <div class="ui bottom attached segment tab-body">
        <Switch>
          <Match when={tab() === "analysis"}>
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
              <h3 class="ui header">
                <i class="tasks icon" aria-hidden="true" />
                <div class="content">Modules annotated</div>
              </h3>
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
                  <p>This sample has no report yet. A report is written when an analysis finishes.</p>
                </Notice>
              </Match>
              <Match when={reports()}>
                <div class="ui divided relaxed selection list">
                  <For each={reports()}>
                    {(report) => (
                      <a class="item" href={reportUrl(props.sample, report)} target="_blank" rel="noopener">
                        <i class="large pink file alternate outline icon" aria-hidden="true" />
                        <div class="content">
                          <div class="header">{report.name}</div>
                          <div class="description">
                            {dateFormat.format(new Date(report.modified_at))} · {reportSize(report)}
                          </div>
                        </div>
                      </a>
                    )}
                  </For>
                </div>
              </Match>
            </Switch>
          </Match>
        </Switch>
      </div>
    </section>
  );
}

