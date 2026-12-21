import { createResource, createSignal, For, Match, Show, Switch } from "solid-js";
import { getStatus, listReports, listSamples, reportUrl, type ReportFile, type SampleInfo } from "../api/client";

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

export default function SampleBrowser() {
  const [status] = createResource(getStatus);
  const [listing] = createResource(listSamples);
  const [selectedId, setSelectedId] = createSignal<string | null>(null);
  const selected = () => listing()?.samples.find((sample) => sample.sample_id === selectedId());

  return (
    <div class="browser">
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
                  <li>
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
                  </li>
                )}
              </For>
            </ul>
          </Match>
        </Switch>
      </section>
      <Show when={selected()} fallback={<section class="panel placeholder">Choose a sample to see its reports.</section>}>
        {(sample) => <Reports sample={sample()} />}
      </Show>
    </div>
  );
}
