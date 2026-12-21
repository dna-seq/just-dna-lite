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
import { Banner, Notice } from "./Fomantic";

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
    <section class="ui segment side-section">
      <h2 class="ui header side-header">
        <i class="users icon" aria-hidden="true" />
        <div class="content">
          Cohort{" "}
          <span class="ui circular label" title={`${members().length} ${members().length === 1 ? "person" : "people"}`}>
            {members().length}
          </span>
          <span class="heading-meta"> {members().length === 1 ? "person" : "people"}</span>
        </div>
      </h2>
      <Show when={!props.readOnly && !props.cohorts.error}>
        <div class="ui fluid left icon input cohort-name">
          <input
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
          <i class="tag icon" aria-hidden="true" />
        </div>
      </Show>
      <Switch>
        <Match when={props.cohorts.error}>
          <div class="ui negative message">The cohort could not be read: {String(props.cohorts.error.message)}</div>
        </Match>
        <Match when={props.readOnly}>
          <p class="muted">Comparing is turned off on this public demo. Comparisons written beforehand are listed.</p>
        </Match>
        <Match when={members().length === 0}>
          <p class="muted">
            Add samples with the <i class="plus icon" aria-label="plus" /> beside each one to compare them.
          </p>
        </Match>
        <Match when={members().length > 0}>
          <ul class="chips">
            <For each={members()}>
              {(id) => (
                <li class="ui label" classList={{ teal: annotated(props.samples, id), orange: !annotated(props.samples, id) }}
                    title={annotated(props.samples, id) ? id : `${id}: not annotated yet, so it cannot be compared`}>
                  <i class={`${annotated(props.samples, id) ? "user" : "exclamation triangle"} icon`} aria-hidden="true" />
                  {name(id)}
                  <button type="button" class="chip-remove" title={`Remove ${id} from the cohort`}
                          aria-label={`Remove ${id} from the cohort`} disabled={props.busy}
                          onClick={() => props.onRemove(id)}>
                    <i class="delete icon" aria-hidden="true" />
                  </button>
                </li>
              )}
            </For>
          </ul>
        </Match>
      </Switch>
      <div class="actions">
        <button type="button" class="ui primary button" classList={{ active: props.open }} aria-pressed={props.open}
                disabled={!props.readOnly && members().length < 2} onClick={props.onOpen}>
          <i class="balance scale icon" aria-hidden="true" />
          Open cohort
        </button>
        <Show when={!props.readOnly}>
          <button type="button" class="ui button" disabled={members().length === 0 || props.busy} onClick={props.onNew}>
            <i class="plus icon" aria-hidden="true" />
            New
          </button>
        </Show>
      </div>
      <Show when={!props.readOnly && previous().length > 0}>
        <p class="muted previous">
          <i class="history icon" aria-hidden="true" />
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

  const title = () => props.name || props.members.map(name).join(", ") || "the cohort";
  return (
    <section class="view">
      <Banner icon="users" lead="Comparison of" title={title()} />
      <p class="view-meta">
        <Show when={props.name}>
          <span class="ui basic label"><i class="users icon" aria-hidden="true" />{props.members.map(name).join(", ")}</span>
        </Show>
        <span class="muted">One comparison across everyone in the cohort. Each person's own results are a click away in the sidebar.</span>
      </p>
      <nav class="ui top attached tabular menu" aria-label="Cohort views">
        <span class="active item">
          <i class="balance scale icon" aria-hidden="true" />
          Comparison
          <span class="ui mini circular teal label" title="Modules every member was annotated with">{shared().length}</span>
        </span>
      </nav>
      <div class="ui bottom attached segment tab-body">
        <Show when={!props.readOnly}>
          <div class="ui middle aligned divided relaxed list module-list">
            <For each={modules()}>
              {(m) => (
                <div class="item">
                  <i class={`large ${m.missing.length === 0 ? "green check circle" : "grey minus circle"} icon`} aria-hidden="true" />
                  <div class="content">
                    <div class="header">{m.module}</div>
                    <div class="description">
                      {m.missing.length === 0
                        ? (props.members.length === 2 ? "annotated for both" : `annotated for all ${props.members.length}`)
                        : `not annotated for ${m.missing.map(name).join(", ")}, so it is left out`}
                    </div>
                  </div>
                </div>
              )}
            </For>
          </div>
          <Show when={props.members.length >= 2 && shared().length === 0}>
            <Notice icon="info circle" kind="info">
              <p>No module was annotated for everyone yet, so there is nothing to compare.</p>
            </Notice>
          </Show>
          <div class="actions">
            <button type="button" class="ui big primary button" classList={{ loading: running() }} disabled={!canCompare()}
                    onClick={() => compare(false)}>
              <i class="balance scale icon" aria-hidden="true" />
              {running() ? "Comparing…" : `Compare ${props.members.length} people`}
            </button>
          </div>
          <Show when={startError()}>
            <Notice icon="exclamation circle" kind="negative"><p>The comparison did not start: {startError()}</p></Notice>
          </Show>
          <Show when={job()}>
            {(current) => (
              <div aria-live="polite">
                <Switch>
                  <Match when={!finishedJob(current())}>
                    <Notice icon="notched circle loading" kind="info">
                      <p>Comparing ({current().status}). This takes up to a few minutes on whole genomes.</p>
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
                      <button type="button" class="ui orange button" disabled={!canCompare()} onClick={() => compare(true)}>
                        <i class="exclamation triangle icon" aria-hidden="true" />
                        Compare anyway, noting the versions in each module
                      </button>
                    </Show>
                  </Match>
                </Switch>
              </div>
            )}
          </Show>
        </Show>

        <h3 class="ui header">
          <i class="file alternate outline icon" aria-hidden="true" />
          <div class="content">Comparisons written</div>
        </h3>
        <Switch>
          <Match when={props.comparisons.error}>
            <Notice icon="exclamation circle" kind="negative">
              <p>The comparisons could not be read: {String(props.comparisons.error.message)}</p>
            </Notice>
          </Match>
          <Match when={props.comparisons()?.length === 0}>
            <Notice icon="info circle" kind="info"><p>No comparison has been written yet.</p></Notice>
          </Match>
          <Match when={props.comparisons()}>
            <div class="ui divided relaxed selection list">
              <For each={props.comparisons()}>
                {(comparison) => (
                  <a class="item" href={comparison.url} target="_blank" rel="noopener">
                    <i class="large pink file alternate outline icon" aria-hidden="true" />
                    <div class="content">
                      <div class="header">{comparison.labels.length ? comparison.labels.join(", ") : comparison.name}</div>
                      <div class="description">
                        {dateFormat.format(new Date(comparison.modified_at))} · {comparison.modules.join(", ") || "no module"}
                        <Show when={Object.keys(comparison.versions_differ).length > 0}>
                          {" "}<span class="ui mini orange label">versions differ</span>
                        </Show>
                      </div>
                    </div>
                  </a>
                )}
              </For>
            </div>
          </Match>
        </Switch>
      </div>
    </section>
  );
}
