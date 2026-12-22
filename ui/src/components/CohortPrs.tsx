import { createMemo, createResource, createSignal, For, Match, onCleanup, Show, Switch } from "solid-js";
import {
  finishedJob,
  followJob,
  getCohortPrs,
  startCohortPrs,
  type CohortPrsScore,
  type JobView,
  type PrsCell,
} from "../api/client";
import { Notice } from "./Fomantic";

const PGS_ID = /^PGS\d{6}$/;

/** 1st, 2nd, 3rd, 4th … 11th, 12th, 13th … 21st: a percentile as people say it. */
export function ordinal(n: number): string {
  const v = Math.round(n);
  const teen = v % 100 >= 11 && v % 100 <= 13;
  const suffix = teen ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[v % 10] ?? "th";
  return `${v}${suffix}`;
}

/** PGS Catalog ids typed by a person: any separators, upper-cased, checked against the catalog's form. */
export function parsePgsIds(text: string): { ids: string[]; bad: string[] } {
  const words = text.split(/[\s,;]+/).map((w) => w.trim().toUpperCase()).filter(Boolean);
  const ids = [...new Set(words.filter((w) => PGS_ID.test(w)))];
  return { ids, bad: words.filter((w) => !PGS_ID.test(w)) };
}

/** One person's result: a bar to their percentile with the number, or the reason there is none, never an empty or
 * zero bar (the lead, 653706886: PGS000018 has no calibrated percentile today). */
function PrsResult(props: { cell: PrsCell | null | undefined; notReady?: string }) {
  return (
    <Switch>
      <Match when={props.notReady}>
        <small class="muted" title={props.notReady}>Not ready: {props.notReady}</small>
      </Match>
      <Match when={props.cell === null || props.cell === undefined}>
        <small class="muted">Not scored yet</small>
      </Match>
      <Match when={props.cell && props.cell.percentile === null}>
        <small class="prs-caveat" title={props.cell?.caveat}>
          <i class="info circle icon" aria-hidden="true" />No population percentile yet
          <span class="prs-why">{props.cell?.caveat}</span>
        </small>
      </Match>
      <Match when={props.cell}>
        {(cell) => (
          <span class="prs-cell" title={`${ordinal(cell().percentile ?? 0)} percentile against ${cell().ancestry || "the reference"}; ${((cell().match_rate ?? 0) * 100).toFixed(1)}% of the score's variants in the file`}>
            <span class="prs-bar"><span class="prs-bar-fill" style={{ width: `${Math.max(2, Math.min(100, cell().percentile ?? 0))}%` }} /></span>
            <b>{ordinal(cell().percentile ?? 0)}</b>
            <Show when={cell().reliable === false || cell().caveat}>
              <i class="orange exclamation triangle icon" aria-label={cell().caveat || "less reliable"} />
            </Show>
          </span>
        )}
      </Match>
    </Switch>
  );
}

/** The cohort's Polygenic scores tab (Anton, 653692725: "similar to current UI ... datagrid with selection as well as
 * computed results"): a table of scores, one column per sample with each person's percentile, a tick per row to score
 * it again for everyone, and a box to add scores by PGS Catalog id. Scoring is the lead's cohort PRS job (0f11601),
 * each person against their own inferred ancestry; reading computes nothing. */
export function CohortPrsTab(props: {
  user: string;
  cohortId: string;
  members: string[];
  label: (id: string) => string;
  readOnly: boolean;
  onRunning: (running: boolean) => void;
}) {
  const [prs, { refetch }] = createResource(() => ({ user: props.user, id: props.cohortId, n: props.members.join("|") }),
                                            (k) => getCohortPrs(k.user, k.id));
  const [selected, setSelected] = createSignal<Set<string>>(new Set());
  const [typed, setTyped] = createSignal("");
  const [query, setQuery] = createSignal("");
  const [job, setJob] = createSignal<JobView | null>(null);
  const [error, setError] = createSignal<string | null>(null);
  let stop: (() => void) | null = null;
  onCleanup(() => stop?.());

  const running = () => {
    const current = job();
    return current !== null && !finishedJob(current);
  };
  const scores = createMemo<CohortPrsScore[]>(() => {
    const q = query().trim().toLowerCase();
    const all = prs.error ? [] : (prs()?.scores ?? []);
    return all.filter((s) => !q || s.pgs_id.toLowerCase().includes(q) || s.trait.toLowerCase().includes(q));
  });
  const toggle = (id: string) => {
    const next = new Set(selected());
    if (next.has(id)) next.delete(id); else next.add(id);
    setSelected(next);
  };
  const allTicked = () => scores().length > 0 && scores().every((s) => selected().has(s.pgs_id));
  const parsed = () => parsePgsIds(typed());

  const run = async (ids: string[]) => {
    setError(null);
    stop?.();
    try {
      const started = await startCohortPrs(props.user, props.cohortId, ids);
      setJob(started);
      props.onRunning(true);
      stop = followJob(started.job_id, setJob, (last) => {
        if (last !== null) setJob(last);
        props.onRunning(false);
        void refetch();
      });
      setTyped("");
    } catch (failure) {
      setError(String((failure as Error).message));
    }
  };

  return (
    <div class="cohort-prs">
      <Show when={!props.readOnly}>
        <div class="prs-add">
          <div class="ui action input prs-add-input">
            <input type="text" placeholder="Add scores by PGS Catalog id, e.g. PGS000018 PGS002308"
                   aria-label="PGS Catalog ids to score for everyone" value={typed()}
                   onInput={(event) => setTyped(event.currentTarget.value)}
                   onKeyDown={(event) => { if (event.key === "Enter" && parsed().ids.length && !running()) void run(parsed().ids); }} />
            <button type="button" class="ui teal button" disabled={parsed().ids.length === 0 || running()}
                    onClick={() => void run(parsed().ids)}>
              <i class="calculator icon" aria-hidden="true" />Score for everyone
            </button>
          </div>
          <a class="muted" href="https://www.pgscatalog.org/browse/scores/" target="_blank" rel="noopener">Find scores in the PGS Catalog</a>
        </div>
        <Show when={parsed().bad.length > 0}>
          <p class="prs-bad">Not a PGS Catalog id: {parsed().bad.join(", ")} (ids look like PGS000018).</p>
        </Show>
      </Show>
      <Show when={error()}>
        <Notice icon="exclamation circle" kind="negative"><p>The scores did not start: {error()}</p></Notice>
      </Show>
      <Show when={job()}>
        {(current) => (
          <Switch>
            <Match when={!finishedJob(current())}>
              <Notice icon="notched circle loading" kind="info">
                <p>Scoring for {props.members.length} samples ({current().status}): about 40 seconds a score for each sample, less when cached.</p>
              </Notice>
            </Match>
            <Match when={current().status === "succeeded"}>
              <Notice icon="check circle" kind="positive"><p>Scored. The table shows the new results.</p></Notice>
            </Match>
            <Match when={true}>
              <Notice icon="exclamation circle" kind="negative">
                <p>The scoring {current().status}: {current().error ?? "no reason was given"}</p>
              </Notice>
            </Match>
          </Switch>
        )}
      </Show>
      <Show when={prs() && Object.keys(prs()?.not_ready ?? {}).length > 0}>
        <p class="muted">
          Not scored: {Object.entries(prs()?.not_ready ?? {}).map(([id, why]) => `${props.label(id)} (${why})`).join("; ")}.
        </p>
      </Show>
      <Switch>
        <Match when={prs.error}>
          <Notice icon="exclamation circle" kind="negative"><p>The scores could not be read: {String(prs.error.message)}</p></Notice>
        </Match>
        <Match when={prs.loading && !prs()}>
          <Notice icon="notched circle loading" kind="info"><p>Reading the scores…</p></Notice>
        </Match>
        <Match when={(prs()?.scores.length ?? 0) === 0}>
          <Notice icon="chart bar" kind="info">
            <div class="header">No polygenic score for this cohort yet</div>
            <p>Add a score by its PGS Catalog id above: it is computed for every sample, each against their own inferred ancestry.</p>
          </Notice>
        </Match>
        <Match when={true}>
          <div class="prs-tools">
            <div class="ui small icon input">
              <input type="search" placeholder="Filter by trait or id" aria-label="Filter the scores" value={query()}
                     onInput={(event) => setQuery(event.currentTarget.value)} />
              <i class="search icon" aria-hidden="true" />
            </div>
            <span class="muted">{scores().length} of {prs()?.scores.length} scores · percentile within each person's reference group</span>
            <span class="spacer" />
            <Show when={!props.readOnly}>
              <button type="button" class="ui small basic teal button" disabled={selected().size === 0 || running()}
                      onClick={() => void run([...selected()])}>
                <i class="redo icon" aria-hidden="true" />Score {selected().size || ""} ticked again for everyone
              </button>
            </Show>
          </div>
          <div class="prs-table-wrap">
            <table class="ui very basic compact table prs-table">
              <thead>
                <tr>
                  <Show when={!props.readOnly}>
                    <th class="tick">
                      <input type="checkbox" aria-label="Tick every score shown" checked={allTicked()}
                             onChange={() => setSelected(allTicked() ? new Set() : new Set(scores().map((s) => s.pgs_id)))} />
                    </th>
                  </Show>
                  <th>Trait</th>
                  <th>Higher score means</th>
                  <For each={props.members}>{(id) => <th class="prs-person">{props.label(id)}</th>}</For>
                </tr>
              </thead>
              <tbody>
                <For each={scores()}>
                  {(score) => (
                    <tr classList={{ ticked: selected().has(score.pgs_id) }}>
                      <Show when={!props.readOnly}>
                        <td class="tick">
                          <input type="checkbox" aria-label={`Tick ${score.pgs_id}`} checked={selected().has(score.pgs_id)}
                                 onChange={() => toggle(score.pgs_id)} />
                        </td>
                      </Show>
                      <td>
                        <b>{score.trait || score.pgs_id}</b>
                        <br />
                        <a class="muted" href={`https://www.pgscatalog.org/score/${score.pgs_id}/`} target="_blank" rel="noopener">{score.pgs_id}</a>
                      </td>
                      <td>
                        <Show when={score.higher_percentile_means} fallback={<small class="muted" title={score.curation_status}>Direction not reviewed yet</small>}>
                          {score.higher_percentile_means}
                        </Show>
                      </td>
                      <For each={props.members}>
                        {(id) => <td><PrsResult cell={score.results[id]} notReady={prs()?.not_ready[id]} /></td>}
                      </For>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </Match>
      </Switch>
    </div>
  );
}
