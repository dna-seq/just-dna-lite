import { createMemo, createSignal, For, Match, onCleanup, Show, Switch, type Resource } from "solid-js";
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

/** A member's short name: its label, else the sample's folder name. */
export function shortName(samples: SampleInfo[], id: string): string {
  const sample = samples.find((s) => s.sample_id === id);
  return sample?.label ?? sample?.sample ?? id;
}

const annotated = (samples: SampleInfo[], id: string) =>
  (samples.find((s) => s.sample_id === id)?.annotated_modules.length ?? 0) > 0;

interface StripProps {
  user: string;
  readOnly: boolean;
  cohorts: Resource<CohortState>;
  samples: SampleInfo[];
  busy: boolean;
  open: boolean;
  onOpen: () => void;
  onRemove: (sampleId: string) => void;
  onNew: () => void;
  onRestore: () => void;
  onName: (name: string) => void;
}

/** The cohort in the sidebar, above the samples (D5): its members as chips with a cross, Open cohort, a new cohort,
 * the previous one. The comparison itself is the main area's (`CohortView`). */
export function CohortStrip(props: StripProps) {
  // A resource read while it holds an error throws, so the error is checked first.
  const members = () => (props.cohorts.error ? [] : (props.cohorts()?.current ?? []));
  const previous = () => (props.cohorts.error ? [] : (props.cohorts()?.previous ?? []));
  const name = (id: string) => shortName(props.samples, id);
  const cohortName = () => (props.cohorts.error ? "" : (props.cohorts()?.current_name ?? ""));
  const previousName = () => (props.cohorts.error ? "" : (props.cohorts()?.previous_name ?? ""));
  return (
    <section class="side-section">
      <h2>
        Cohort <span class="heading-meta">· {members().length} {members().length === 1 ? "person" : "people"}</span>
      </h2>
      <Show when={!props.readOnly && !props.cohorts.error}>
        <input
          class="search cohort-name"
          type="text"
          maxLength={80}
          placeholder="Name this cohort (optional)"
          aria-label="Cohort name"
          value={cohortName()}
          disabled={props.busy}
          onChange={(event) => {
            const value = event.currentTarget.value.trim();
            if (value !== cohortName()) props.onName(value);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter") event.currentTarget.blur();
          }}
        />
      </Show>
      <Switch>
        <Match when={props.cohorts.error}>
          <p class="notice error">The cohort could not be read: {String(props.cohorts.error.message)}</p>
        </Match>
        <Match when={props.readOnly}>
          <p class="notice">Comparing is turned off on this public demo. Comparisons written beforehand are listed.</p>
        </Match>
        <Match when={members().length === 0}>
          <p class="notice">Add samples with the + beside each one to compare them.</p>
        </Match>
        <Match when={members().length > 0}>
          <ul class="chips">
            <For each={members()}>
              {(id) => (
                <li class="chip" classList={{ "chip-warn": !annotated(props.samples, id) }}
                    title={annotated(props.samples, id) ? id : `${id}: not annotated yet, so it cannot be compared`}>
                  <span>{name(id)}</span>
                  <button type="button" class="chip-remove" title={`Remove ${id} from the cohort`}
                          aria-label={`Remove ${id} from the cohort`} disabled={props.busy}
                          onClick={() => props.onRemove(id)}>
                    ✕
                  </button>
                </li>
              )}
            </For>
          </ul>
        </Match>
      </Switch>
      <div class="actions">
        <button type="button" class="button primary" aria-pressed={props.open}
                disabled={!props.readOnly && members().length < 2} onClick={props.onOpen}>
          Open cohort
        </button>
        <Show when={!props.readOnly}>
          <button type="button" class="button" disabled={members().length === 0 || props.busy} onClick={props.onNew}>
            New
          </button>
        </Show>
      </div>
      <Show when={!props.readOnly && previous().length > 0}>
        <p class="row-meta previous">
          Previous: {previousName() || previous().map(name).join(", ")}{" "}
          <button type="button" class="link-button" disabled={props.busy} onClick={props.onRestore}>
            restore
          </button>
        </p>
      </Show>
    </section>
  );
}

interface ViewProps {
  user: string;
  name: string;
  readOnly: boolean;
  members: string[];
  samples: SampleInfo[];
  comparisons: Resource<ComparisonFile[]>;
  onCompared: () => void;
}

/** The main area with a cohort open (D5): one comparison across the members, never a view per person. Lists the
 * modules every member was annotated with (those it can compare) and the ones only some have, a Compare button that
 * renders the comparison report (RM20) in a background job and opens it, and the comparisons written so far. */
export function CohortView(props: ViewProps) {
  const [job, setJob] = createSignal<JobView | null>(null);
  const [startError, setStartError] = createSignal<string | null>(null);
  let stopFollowing: (() => void) | null = null;
  onCleanup(() => stopFollowing?.());

  const modulesOf = (id: string) => props.samples.find((s) => s.sample_id === id)?.annotated_modules ?? [];
  const modules = createMemo(() => {
    const all = [...new Set(props.members.flatMap(modulesOf))].sort();
    return all.map((module) => ({
      module,
      missing: props.members.filter((id) => !modulesOf(id).includes(module)),
    }));
  });
  const shared = () => modules().filter((m) => m.missing.length === 0);
  const running = () => {
    const current = job();
    return current !== null && !finishedJob(current);
  };
  const canCompare = () => !props.readOnly && props.members.length >= 2 && shared().length > 0 && !running();
  const name = (id: string) => shortName(props.samples, id);

  const compare = async (allowMismatch: boolean) => {
    setStartError(null);
    stopFollowing?.();
    try {
      const started = await startComparison(props.user, props.members, allowMismatch);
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
    <section class="view">
      <header class="view-head">
        <h2>
          {props.name || props.members.map(name).join(", ") || "Cohort"} <span class="mode-badge">Cohort</span>
        </h2>
        <Show when={props.name}>
          <p class="row-meta">{props.members.map(name).join(", ")}</p>
        </Show>
        <p class="row-meta">One comparison across everyone in the cohort. Each person's own results are a click away in the sidebar.</p>
      </header>
      <nav class="tabs" aria-label="Cohort views">
        <span class="tab active">Comparison</span>
      </nav>
      <div class="tab-body">
        <Show when={!props.readOnly}>
          <ul class="rows">
            <For each={modules()}>
              {(m) => (
                <li class="module-row">
                  <span>
                    <span class="row-title">{m.module}</span>
                    <span class="row-meta">
                      {m.missing.length === 0
                        ? (props.members.length === 2 ? "annotated for both" : `annotated for all ${props.members.length}`)
                        : `not annotated for ${m.missing.map(name).join(", ")}, so it is left out`}
                    </span>
                  </span>
                </li>
              )}
            </For>
          </ul>
          <Show when={props.members.length >= 2 && shared().length === 0}>
            <p class="notice">No module was annotated for everyone yet, so there is nothing to compare.</p>
          </Show>
          <div class="actions">
            <button type="button" class="button primary big" disabled={!canCompare()} onClick={() => compare(false)}>
              {running() ? "Comparing…" : `Compare ${props.members.length} people`}
            </button>
          </div>
          <Show when={startError()}>
            <p class="notice error">The comparison did not start: {startError()}</p>
          </Show>
          <Show when={job()}>
            {(current) => (
              <div aria-live="polite">
                <Switch>
                  <Match when={!finishedJob(current())}>
                    <p class="notice">Comparing ({current().status}). This takes up to a few minutes on whole genomes.</p>
                  </Match>
                  <Match when={current().status === "succeeded" && current().output_path}>
                    <p class="notice">
                      The comparison is ready:{" "}
                      <a href={comparisonUrl(props.user, current().output_path ?? "")} target="_blank" rel="noopener">open it</a>.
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
        </Show>

        <h3>Comparisons written</h3>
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
                        {dateFormat.format(new Date(comparison.modified_at))} · {comparison.modules.join(", ") || "no module"}
                        <Show when={Object.keys(comparison.versions_differ).length > 0}> · versions differ</Show>
                      </span>
                    </a>
                  </li>
                )}
              </For>
            </ul>
          </Match>
        </Switch>
      </div>
    </section>
  );
}
