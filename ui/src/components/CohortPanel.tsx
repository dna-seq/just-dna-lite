import { createSignal, For, Match, onCleanup, Show, Switch, type Resource } from "solid-js";
import {
  comparisonUrl,
  finishedJob,
  followJob,
  startComparison,
  type CohortState,
  type ComparisonFile,
  type JobView,
  type SampleInfo,
} from "../api/client";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const MISMATCH = "Module versions differ between samples";

interface Props {
  user: string;
  readOnly: boolean;
  cohorts: Resource<CohortState>;
  samples: SampleInfo[];
  busy: boolean;
  onRemove: (sampleId: string) => void;
  onNew: () => void;
  onRestore: () => void;
  onCompared: () => void;
}

/** The cohort above the sample list (Anton, 2026-12-21, layout A) (docs/UI_REWRITE_PLAN.md, "Cohorts in the sample panel"): its members as chips, each
 * with a cross, a Compare button that runs the comparison report (RM20) and opens it, and the previous cohort. */
export default function CohortPanel(props: Props) {
  const [job, setJob] = createSignal<JobView | null>(null);
  const [startError, setStartError] = createSignal<string | null>(null);
  let stopFollowing: (() => void) | null = null;
  onCleanup(() => stopFollowing?.());

  const sampleOf = (id: string) => props.samples.find((sample) => sample.sample_id === id);
  const nameOf = (id: string) => {
    const sample = sampleOf(id);
    return sample?.label ? `${sample.label} (${sample.sample})` : id;
  };
  // A chip names the person, the folder in its tooltip: the panel's heading already names the folder.
  const shortName = (id: string) => sampleOf(id)?.label ?? sampleOf(id)?.sample ?? id;
  const notAnnotated = (id: string) => (sampleOf(id)?.annotated_modules.length ?? 0) === 0;
  // A resource read while it holds an error throws, so the error is checked first.
  const members = () => (props.cohorts.error ? [] : (props.cohorts()?.current ?? []));
  const previous = () => (props.cohorts.error ? [] : (props.cohorts()?.previous ?? []));
  const running = () => {
    const current = job();
    return current !== null && !finishedJob(current);
  };
  const canCompare = () => members().length >= 2 && !running() && !props.busy && !members().some(notAnnotated);

  const compare = async (allowMismatch: boolean) => {
    setStartError(null);
    stopFollowing?.();
    try {
      const started = await startComparison(props.user, members(), allowMismatch);
      setJob(started);
      stopFollowing = followJob(started.job_id, setJob, (last) => {
        if (last === null) return;
        setJob(last);
        if (last.status === "succeeded" && last.output_path) {
          props.onCompared();
          window.open(comparisonUrl(props.user, last.output_path), "_blank", "noopener");
        }
      });
    } catch (error) {
      setStartError(String((error as Error).message));
    }
  };

  return (
    <section class="panel">
      <h2>
        Cohort <span class="heading-meta">· {members().length} {members().length === 1 ? "person" : "people"}, folder {props.user}</span>
      </h2>
      <Switch>
        <Match when={props.readOnly}>
          <p class="notice">
            Comparing samples is turned off on this public demo. Comparisons written beforehand are listed on the right.
          </p>
        </Match>
        <Match when={props.cohorts.error}>
          <p class="notice error">The cohort could not be read: {String(props.cohorts.error.message)}</p>
        </Match>
        <Match when={members().length === 0}>
          <p class="notice">The cohort is empty. Add samples with the + beside each one, then compare them.</p>
        </Match>
        <Match when={members().length > 0}>
          <ul class="chips">
            <For each={members()}>
              {(id) => (
                <li class="chip" classList={{ "chip-warn": notAnnotated(id) }}
                    title={notAnnotated(id) ? `${nameOf(id)}: not annotated yet, so it cannot be compared` : nameOf(id)}>
                  <span>{shortName(id)}</span>
                  <button
                    type="button"
                    class="chip-remove"
                    title={`Remove ${id} from the cohort`}
                    aria-label={`Remove ${id} from the cohort`}
                    disabled={props.busy}
                    onClick={() => props.onRemove(id)}
                  >
                    ✕
                  </button>
                </li>
              )}
            </For>
          </ul>
          <Show when={members().some(notAnnotated)}>
            <p class="row-meta">A member marked in orange is not annotated yet, so it cannot be compared.</p>
          </Show>
        </Match>
      </Switch>

      <Show when={!props.readOnly}>
        <div class="actions">
          <button type="button" class="button primary" disabled={!canCompare()} onClick={() => compare(false)}>
            {running() ? "Comparing…" : `Compare ${members().length >= 2 ? members().length + " people" : ""}`.trim()}
          </button>
          <button type="button" class="button" disabled={members().length === 0 || props.busy} onClick={props.onNew}>
            New cohort
          </button>
        </div>
        <Show when={members().length === 1}>
          <p class="notice">Add one more sample to compare.</p>
        </Show>
        <Show when={startError()}>
          <p class="notice error">The comparison did not start: {startError()}</p>
        </Show>
        <Show when={job()}>
          {(current) => (
            <div aria-live="polite">
              <Switch>
                <Match when={!finishedJob(current())}>
                  <p class="notice">
                    Comparing {members().length} samples ({current().status}). This takes a few minutes on whole genomes.
                  </p>
                </Match>
                <Match when={current().status === "succeeded" && current().output_path}>
                  <p class="notice">
                    The comparison is ready:{" "}
                    <a href={comparisonUrl(props.user, current().output_path ?? "")} target="_blank" rel="noopener">
                      open it
                    </a>
                    .
                  </p>
                </Match>
                <Match when={finishedJob(current())}>
                  <p class="notice error">The comparison {current().status}: {current().error ?? "no reason was given"}</p>
                  <Show when={(current().error ?? "").startsWith(MISMATCH)}>
                    <button type="button" class="button" disabled={!canCompare()} onClick={() => compare(true)}>
                      Compare anyway, noting the versions in each module
                    </button>
                  </Show>
                </Match>
              </Switch>
            </div>
          )}
        </Show>

        <Show when={previous().length > 0}>
          <p class="row-meta previous">
            Previous cohort: {previous().map(shortName).join(", ")}{" "}
            <button type="button" class="link-button" disabled={props.busy} onClick={props.onRestore}>
              restore
            </button>
          </p>
        </Show>
      </Show>

    </section>
  );
}

/** The comparisons written for the cohort's folder, newest first; in the right column beside a sample's reports. */
export function ComparisonList(props: { comparisons: Resource<ComparisonFile[]> }) {
  return (
    <section class="panel">
      <h2>Comparisons</h2>
      <Switch>
        <Match when={props.comparisons.error}>
          <p class="notice error">The comparisons could not be read: {String(props.comparisons.error.message)}</p>
        </Match>
        <Match when={props.comparisons()?.length === 0}>
          <p class="notice">No comparison has been written yet.</p>
        </Match>
        <Match when={props.comparisons()}>
          <ul class="rows">
            <For each={props.comparisons()}>
              {(comparison) => (
                <li>
                  <a class="row" href={comparison.url} target="_blank" rel="noopener">
                    <span class="row-title">{comparison.labels.length ? comparison.labels.join(", ") : comparison.name}</span>
                    <span class="row-meta">
                      {dateFormat.format(new Date(comparison.modified_at))} · {comparison.modules.length}{" "}
                      {comparison.modules.length === 1 ? "module" : "modules"}
                      <Show when={Object.keys(comparison.versions_differ).length > 0}> · versions differ</Show>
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
