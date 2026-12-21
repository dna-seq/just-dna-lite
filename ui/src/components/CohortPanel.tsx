import { createMemo, createSignal, For, Match, onCleanup, Show, Switch, type Resource } from "solid-js";
import {
  comparisonUrl,
  finishedJob,
  followJob,
  startComparison,
  type Cohort,
  type CohortList,
  type ComparisonFile,
  type JobView,
  type SampleInfo,
} from "../api/client";
import { Banner, Notice } from "./Fomantic";
import { SampleView } from "./SampleView";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const MISMATCH = "Module versions differ between samples";

/** A member's short name: its label, else the sample's folder name. */
export function shortName(samples: SampleInfo[], id: string): string {
  const sample = samples.find((s) => s.sample_id === id);
  return sample?.label ?? sample?.sample ?? id;
}

const annotated = (samples: SampleInfo[], id: string) =>
  (samples.find((s) => s.sample_id === id)?.annotated_modules.length ?? 0) > 0;

/** A cohort's title: its name, else its members' short names, else "Unnamed cohort". */
export function cohortTitle(samples: SampleInfo[], cohort: Cohort): string {
  return cohort.name || cohort.members.map((id) => shortName(samples, id)).join(", ") || "Unnamed cohort";
}

interface ListProps {
  readOnly: boolean;
  cohorts: Resource<CohortList>;
  samples: SampleInfo[];
  busy: boolean;
  openId: string | null;
  onOpen: (id: string) => void;
  onNew: () => void;
}

/** The cohorts in the sidebar, newest first (Anton, 2026-12-21: "cohorts on the left plus sample registry and when we
 * click it opens on the right"); a click opens one in the main area, New cohort starts an empty one and opens it. */
export function CohortList(props: ListProps) {
  // A resource read while it holds an error throws, so the error is checked first.
  const list = () => (props.cohorts.error ? [] : (props.cohorts()?.cohorts ?? []));
  return (
    <section class="ui segment side-section">
      <h2 class="ui header side-header">
        <i class="users icon" aria-hidden="true" />
        <div class="content">
          Cohorts <span class="ui circular label">{list().length}</span>
        </div>
      </h2>
      <Switch>
        <Match when={props.cohorts.error}>
          <div class="ui negative message">The cohorts could not be read: {String(props.cohorts.error.message)}</div>
        </Match>
        <Match when={list().length === 0}>
          <p class="muted">
            {props.readOnly
              ? "No cohort on this public demo."
              : "A cohort is a group of samples you compare. Start one, then add samples to it."}
          </p>
        </Match>
        <Match when={list().length > 0}>
          <ul class="rows">
            <For each={list()}>
              {(cohort) => {
                const isOpen = () => cohort.cohort_id === props.openId;
                return (
                  <li class="sample-card" classList={{ selected: isOpen() }}>
                    <button type="button" class="sample-select" aria-pressed={isOpen()} onClick={() => props.onOpen(cohort.cohort_id)}>
                      <i class="users icon" aria-hidden="true" />
                      <span class="sample-name">
                        <span class="sample-title">{cohortTitle(props.samples, cohort)}</span>
                        <span class="sample-sub">
                          {cohort.members.length} {cohort.members.length === 1 ? "person" : "people"}
                          <Show when={cohort.name && cohort.members.length > 0}>
                            {" · "}{cohort.members.map((id) => shortName(props.samples, id)).join(", ")}
                          </Show>
                        </span>
                      </span>
                    </button>
                  </li>
                );
              }}
            </For>
          </ul>
        </Match>
      </Switch>
      <Show when={!props.readOnly}>
        <div class="actions">
          <button type="button" class="ui teal button" disabled={props.busy || props.cohorts.error !== undefined} onClick={props.onNew}>
            <i class="plus icon" aria-hidden="true" />
            New cohort
          </button>
        </div>
      </Show>
    </section>
  );
}

interface ViewProps {
  user: string;
  cohort: Cohort;
  readOnly: boolean;
  busy: boolean;
  samples: SampleInfo[];
  comparisons: Resource<ComparisonFile[]>;
  onCompared: () => void;
  onChange: (change: { name?: string; members?: string[] }) => void;
  onDelete: () => void;
}

/** The main area with a cohort open: its name and members (added and removed here), then its tabs (Anton,
 * 2026-12-21): Comparison first, a divider, then one tab per person, each showing that person's own views. The
 * Comparison tab lists the modules every member was annotated with and the ones only some have, a Compare button that
 * renders the comparison report (RM20) in a background job and opens it, and the comparisons written so far. */
export function CohortView(props: ViewProps) {
  const [tab, setTab] = createSignal<string>("comparison");
  const [adding, setAdding] = createSignal("");
  const [job, setJob] = createSignal<JobView | null>(null);
  const [startError, setStartError] = createSignal<string | null>(null);
  let stopFollowing: (() => void) | null = null;
  onCleanup(() => stopFollowing?.());

  const members = () => props.cohort.members;
  const modulesOf = (id: string) => props.samples.find((s) => s.sample_id === id)?.annotated_modules ?? [];
  const modules = createMemo(() => {
    const all = [...new Set(members().flatMap(modulesOf))].sort();
    return all.map((module) => ({
      module,
      missing: members().filter((id) => !modulesOf(id).includes(module)),
    }));
  });
  // A person's tab closes when they leave the cohort.
  const person = () => (tab() === "comparison" ? undefined : props.samples.find((s) => s.sample_id === tab() && members().includes(s.sample_id)));
  // The user's comparisons of exactly these people, in any order (the list is the user's, newest first).
  const ofThisCohort = () => {
    const wanted = [...members()].sort().join("\n");
    return (props.comparisons.error ? [] : (props.comparisons() ?? [])).filter(
      (comparison) => [...comparison.samples].sort().join("\n") === wanted,
    );
  };
  const notMembers = () => props.samples.filter((s) => !members().includes(s.sample_id));
  const shared = () => modules().filter((m) => m.missing.length === 0);
  const running = () => {
    const current = job();
    return current !== null && !finishedJob(current);
  };
  const canCompare = () => !props.readOnly && members().length >= 2 && shared().length > 0 && !running();
  const name = (id: string) => shortName(props.samples, id);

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

  const title = () => cohortTitle(props.samples, props.cohort);
  return (
    <section class="view">
      <Banner icon="users" lead="Cohort" title={title()} />
      <Show when={!props.readOnly}>
        <div class="cohort-edit">
          <div class="ui left icon input cohort-name">
            <input
              type="text"
              maxLength={80}
              placeholder="Name this cohort (optional)"
              aria-label="Cohort name"
              value={props.cohort.name}
              disabled={props.busy}
              onChange={(event) => {
                const value = event.currentTarget.value.trim();
                if (value !== props.cohort.name) props.onChange({ name: value });
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") event.currentTarget.blur();
              }}
            />
            <i class="tag icon" aria-hidden="true" />
          </div>
          <button type="button" class="ui basic red button" disabled={props.busy} onClick={() => {
            if (window.confirm(`Delete the cohort “${title()}”? Its samples and comparisons stay.`)) props.onDelete();
          }}>
            <i class="trash alternate outline icon" aria-hidden="true" />
            Delete cohort
          </button>
        </div>
      </Show>
      <div class="view-meta">
        <Show when={members().length > 0} fallback={<span class="muted">No one in this cohort yet.</span>}>
          <ul class="chips">
            <For each={members()}>
              {(id) => (
                <li class="ui label" classList={{ teal: annotated(props.samples, id), orange: !annotated(props.samples, id) }}
                    title={annotated(props.samples, id) ? id : `${id}: not annotated yet, so it cannot be compared`}>
                  <i class={`${annotated(props.samples, id) ? "user" : "exclamation triangle"} icon`} aria-hidden="true" />
                  {name(id)}
                  <Show when={!props.readOnly}>
                    <button type="button" class="chip-remove" title={`Remove ${id} from the cohort`}
                            aria-label={`Remove ${id} from the cohort`} disabled={props.busy}
                            onClick={() => props.onChange({ members: members().filter((m) => m !== id) })}>
                      <i class="delete icon" aria-hidden="true" />
                    </button>
                  </Show>
                </li>
              )}
            </For>
          </ul>
        </Show>
        <Show when={!props.readOnly && notMembers().length > 0}>
          <select class="ui compact dropdown add-member" aria-label="Add a sample to this cohort" value={adding()}
                  disabled={props.busy}
                  onChange={(event) => {
                    const id = event.currentTarget.value;
                    setAdding("");
                    event.currentTarget.value = "";
                    if (id) props.onChange({ members: [...members(), id] });
                  }}>
            <option value="">+ Add a sample…</option>
            <For each={notMembers()}>{(s) => <option value={s.sample_id}>{s.label ?? s.sample} ({s.user})</option>}</For>
          </select>
        </Show>
      </div>
      <nav class="ui top attached tabular menu" role="tablist" aria-label="Cohort views">
        <button type="button" role="tab" class="item" classList={{ active: tab() === "comparison" }}
                aria-selected={tab() === "comparison"} onClick={() => setTab("comparison")}>
          <i class="balance scale icon" aria-hidden="true" />
          Comparison
          <span class="ui mini circular teal label" title="Modules every member was annotated with">{shared().length}</span>
        </button>
        <Show when={members().length > 0}>
          <span class="tab-divider" aria-hidden="true" />
        </Show>
        <For each={members()}>
          {(id) => (
            <button type="button" role="tab" class="item" classList={{ active: tab() === id }}
                    aria-selected={tab() === id} onClick={() => setTab(id)} title={`${name(id)}'s own results`}>
              <i class="user icon" aria-hidden="true" />
              {name(id)}
            </button>
          )}
        </For>
      </nav>
      <Show when={person()}>
        {(sample) => <div class="ui bottom attached segment tab-body"><SampleView sample={sample()} nested /></div>}
      </Show>
      <div class="ui bottom attached segment tab-body" hidden={person() !== undefined}>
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
                        ? (members().length === 1 ? "annotated" : members().length === 2 ? "annotated for both" : `annotated for all ${members().length}`)
                        : `not annotated for ${m.missing.map(name).join(", ")}, so it is left out`}
                    </div>
                  </div>
                </div>
              )}
            </For>
          </div>
          <Show when={members().length >= 2 && shared().length === 0}>
            <Notice icon="info circle" kind="info">
              <p>No module was annotated for everyone yet, so there is nothing to compare.</p>
            </Notice>
          </Show>
          <div class="actions">
            <button type="button" class="ui big primary button" classList={{ loading: running() }} disabled={!canCompare()}
                    onClick={() => compare(false)}>
              <i class="balance scale icon" aria-hidden="true" />
              {running() ? "Comparing…" : members().length < 2 ? "Add a second person to compare" : `Compare ${members().length} people`}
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
          <div class="content">Comparisons of these people</div>
        </h3>
        <Switch>
          <Match when={props.comparisons.error}>
            <Notice icon="exclamation circle" kind="negative">
              <p>The comparisons could not be read: {String(props.comparisons.error.message)}</p>
            </Notice>
          </Match>
          <Match when={props.comparisons() && ofThisCohort().length === 0}>
            <Notice icon="info circle" kind="info"><p>No comparison of these people has been written yet.</p></Notice>
          </Match>
          <Match when={props.comparisons()}>
            <div class="ui divided relaxed selection list">
              <For each={ofThisCohort()}>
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
