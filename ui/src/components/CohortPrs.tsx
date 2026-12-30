import { createEffect, createMemo, createResource, createSignal, For, Match, onCleanup, onMount, Show, Switch } from "solid-js";
import {
  finishedJob,
  followJob,
  listJobs,
  searchPrsScores,
  type CohortPrs,
  type CohortPrsScore,
  type VegaLiteSpec,
  type PrsScoreRow,
  type JobView,
  type JobSample,
  type PrsCell,
  type PrsModels,
  type PrsPersonSummary,
  type PrsReading,
} from "../api/client";
import { Notice } from "./Fomantic";
import { PrsByTrait } from "./PrsByTrait";
import { useWide } from "./DataGrid";
import { PrsScoreGrid } from "./PrsScoreGrid";
import { ScorePickerGrid } from "./ScorePickerGrid";
import { PrsTraitPicker } from "./PrsTraitPicker";

const PGS_ID = /^PGS\d{6}$/;

/** 1st, 2nd, 3rd, 4th … 11th, 12th, 13th … 21st: a percentile as people say it, cut to its whole number as
 * just-prs's chart labels it (33.91 is "33rd" there), so a row and the chart under it never differ by one. */
const counted = (n: number, word: string): string => `${n} ${word}${n === 1 ? "" : "s"}`;

export function ordinal(n: number): string {
  const v = Math.floor(n);
  if (v < 1) return "under 1st";
  const teen = v % 100 >= 11 && v % 100 <= 13;
  const suffix = teen ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[v % 10] ?? "th";
  return `${v}${suffix}`;
}

/** A worker's text as the start of a sentence. */
const sentence = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

/** A chart's series names, one per stored member in order, as the UI labels them: the API wants them distinct and at
 * most 80 characters, so a label two members share gets its sample id after it. */
export function seriesNames(ids: string[], label: (id: string) => string): string[] {
  const labels = ids.map((id) => label(id).trim() || id);
  return labels.map((l, i) => (labels.indexOf(l) !== labels.lastIndexOf(l) ? `${l} (${ids[i]})` : l).slice(0, 80));
}

/** PGS Catalog ids typed by a person: any separators, upper-cased, checked against the catalog's form. */
export function parsePgsIds(text: string): { ids: string[]; bad: string[] } {
  const words = text.split(/[\s,;]+/).map((w) => w.trim().toUpperCase()).filter(Boolean);
  const ids = [...new Set(words.filter((w) => PGS_ID.test(w)))];
  return { ids, bad: words.filter((w) => !PGS_ID.test(w)) };
}

/** The scores shown as a CSV table, as the old app's results table was saved: a row per score, five columns a person. */
export function scoresCsv(scores: CohortPrsScore[], members: string[], label: (id: string) => string): string {
  const quoted = (value: unknown) => {
    const text = value === null || value === undefined ? "" : String(value);
    return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const person = (name: string) => ["percentile", "compared with", "share of variants found", "z-score", "quality"].map((c) => `${name}: ${c}`);
  const rows = scores.map((s) => [s.pgs_id, s.trait, s.concept, s.higher_percentile_means, ...members.flatMap((m) => {
    const cell = s.results[m];
    return cell ? [cell.percentile, cell.ancestry, cell.match_rate, cell.z_score, cell.quality_label] : ["", "", "", "", ""];
  })]);
  return [["PGS Catalog id", "Trait", "Group", "Higher score means", ...seriesNames(members, label).flatMap(person)], ...rows]
    .map((row) => row.map(quoted).join(",")).join("\r\n");
}

function saveCsv(text: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff", text], { type: "text/csv;charset=utf-8" }));
  link.download = "polygenic_scores.csv";
  link.click();
  URL.revokeObjectURL(link.href);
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
      <Match when={props.cell?.source === "not_for_species"}>
        <small class="muted" title={props.cell?.reason}>No scores for this species</small>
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

type PrsView = "traits" | "scores";

/** The reference groups a percentile can be read against, in just-prs's order and words. */
const GROUPS = [["AFR", "African"], ["AMR", "Admixed American"], ["EAS", "East Asian"], ["EUR", "European"], ["SAS", "South Asian"]] as const;

/** Which models a trait's summary counts, as the old app offered them. */
const MODELS: [PrsModels, string][] = [
  ["high_moderate", "High and moderate quality"], ["high_quality", "High quality only"],
  ["usable", "At least half of the variants found"], ["all", "Every model"],
];

/** The most ids one request may name (`prs_files.max_pgs_ids`'s default). */
const MOST_AT_ONCE = 200;

/** The Polygenic scores tab of a cohort, or of one sample as a cohort of one. It opens **By trait** (Anton, 653739774:
 * "by trait distribution by default"): a row per trait, the open one showing just-prs's distribution chart. **By
 * score** is the table (Anton, 653692725: "datagrid with selection as well as computed results"): one row per score,
 * a column per sample with each person's percentile, a tick per row to score it again for everyone. Scores are added by
 * PGS Catalog id or from the catalog; scoring is the lead's cohort PRS job (0f11601), each person against their own
 * inferred ancestry, and only where `score` is given (a sample alone is scored as a cohort of one, the lead's eacd959);
 * reading computes nothing. */
export function CohortPrsTab(props: {
  /** What identifies the scores read (the cohort, or the sample): a change reads them again. */
  sourceKey: string;
  members: string[];
  label: (id: string) => string;
  readOnly: boolean;
  load: (reading: PrsReading) => Promise<CohortPrs>;
  chart: (pgsIds: string[], reading: PrsReading) => Promise<VegaLiteSpec>;
  summary?: (pgsIds: string[], reading: PrsReading, models: PrsModels) => Promise<{ people: PrsPersonSummary[] }>;
  score?: (pgsIds: string[], reading: PrsReading) => Promise<JobView>;
  /** Remove the saved results of these scores, for everyone here. */
  remove?: (pgsIds: string[]) => Promise<string[]>;
  /** What to say where nothing is scored yet and this tab cannot score. */
  emptyHint?: string;
  onRunning?: (running: boolean) => void;
}) {
  const [against, setAgainst] = createSignal("");
  const [asRead, setAsRead] = createSignal(false);
  const [models, setModels] = createSignal<PrsModels>("high_moderate");
  const reading = (): PrsReading => ({ against: against(), asRead: asRead() });
  const chosenReading = () => against() !== "" || asRead();
  const [prs, { refetch }] = createResource(() => `${props.sourceKey}|${props.members.join("|")}|${against()}|${asRead()}`,
                                            () => props.load(reading()));
  /** The scores somebody has no result for in the reading chosen: a reading of one's own starts with none computed. */
  const notYet = () => (!chosenReading() || prs.loading || prs.error ? [] : (prs()?.scores ?? [])
    .filter((s) => props.members.some((m) => s.results[m] === null && !prs()?.not_ready[m])).map((s) => s.pgs_id));
  const chart = (ids: string[]) => props.chart(ids, reading());
  const [view, setView] = createSignal<PrsView>("traits");
  const canScore = () => !props.readOnly && props.score !== undefined;
  /** Whom a score is computed for, in the buttons' words: a sample alone is "this sample". */
  const everyone = () => (props.members.length === 1 ? "this sample" : "everyone");
  const [selected, setSelected] = createSignal<Set<string>>(new Set());
  const wide = useWide();
  const [typed, setTyped] = createSignal("");
  const [query, setQuery] = createSignal("");
  const [job, setJob] = createSignal<JobView | null>(null);
  const [error, setError] = createSignal<string | null>(null);
  const [picking, setPicking] = createSignal(false);
  // The old app opens on the trait table; individual scores are the second way in.
  const [pickBy, setPickBy] = createSignal<"trait" | "score">("trait");
  let stop: (() => void) | null = null;
  onCleanup(() => stop?.());

  /** The people a finished job left something unscored for: the worker marks them succeeded with the ids in `error`. */
  const unscored = (current: JobView): JobSample[] => (current.samples ?? []).filter((s) => s.error);
  /** The scores a job named as not done and that somebody here still has no result for. */
  const stillMissing = (current: JobView): string[] =>
    [...new Set(unscored(current).flatMap((s) => s.error?.match(/PGS\d{6}/g) ?? []))]
      .filter((id) => props.members.some((m) => !prs()?.scores.find((s) => s.pgs_id === id)?.results[m]));
  /** The job shown is one from before this page was opened: said only while a score it left out is still missing. */
  const [earlier, setEarlier] = createSignal(false);
  const saidJob = () => {
    const current = job();
    return current && earlier() && (prs.loading || prs.error || stillMissing(current).length === 0) ? null : current;
  };
  // A score that could not be computed leaves no row, so after a reload nothing said it was missing (three of ten
  // chronotype scores, the source answering 503, 2026-12-30): the last job of these people that left one says so again.
  onMount(async () => {
    if (!canScore()) return;
    const mine = [...props.members].sort().join("|");
    const past = (await listJobs().catch(() => [])).filter((j) => j.kind === "prs" && finishedJob(j)
      && (j.samples ?? []).map((s) => s.sample_id ?? s.requested).sort().join("|") === mine);
    const left = past.find((j) => unscored(j).some((s) => /PGS\d{6}/.test(s.error ?? "")));
    if (left && job() === null) { setEarlier(true); setJob(left); }
  });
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
      const started = await props.score!(ids, reading());
      setEarlier(false);
      setJob(started);
      props.onRunning?.(true);
      stop = followJob(started.job_id, setJob, (last) => {
        if (last !== null) setJob(last);
        props.onRunning?.(false);
        void refetch();
      });
      setTyped("");
    } catch (failure) {
      setError(String((failure as Error).message));
    }
  };

  /** Asked once more in place before the ticked scores go; a changed choice takes the question back. */
  const [removing, setRemoving] = createSignal(false);
  createEffect(() => { selected(); setRemoving(false); });
  const removeTicked = async () => {
    if (!removing()) { setRemoving(true); return; }
    setError(null);
    try {
      await props.remove!([...selected()]);
      setSelected(new Set<string>());
      void refetch();
    } catch (failure) {
      setError(String((failure as Error).message));
    }
  };

  return (
    <div class="cohort-prs">
      <Show when={canScore()}>
        <div class="prs-add">
          <div class="ui action input prs-add-input">
            <input type="text" placeholder="Add scores by PGS Catalog id, e.g. PGS000018 PGS002308"
                   aria-label={`PGS Catalog ids to score for ${everyone()}`} value={typed()}
                   onInput={(event) => setTyped(event.currentTarget.value)}
                   onKeyDown={(event) => { if (event.key === "Enter" && parsed().ids.length && !running()) void run(parsed().ids); }} />
            <button type="button" class="ui teal button" disabled={parsed().ids.length === 0 || running()}
                    onClick={() => void run(parsed().ids)}>
              <i class="calculator icon" aria-hidden="true" />Score for {everyone()}
            </button>
          </div>
          <button type="button" class="ui basic teal button" aria-expanded={picking() || (prs()?.scores.length ?? 0) === 0}
                  onClick={() => setPicking(!picking())}>
            <i class="list icon" aria-hidden="true" />Choose from the catalog
          </button>
        </div>
        <Show when={picking() || (prs() !== undefined && prs()?.scores.length === 0)}>
          <div class="ui mini buttons picker-mode" role="group" aria-label="Choose by">
            <button type="button" class="ui button" classList={{ teal: pickBy() === "trait" }} aria-pressed={pickBy() === "trait"}
                    onClick={() => setPickBy("trait")}><i class="sitemap icon" aria-hidden="true" />By trait</button>
            <button type="button" class="ui button" classList={{ teal: pickBy() === "score" }} aria-pressed={pickBy() === "score"}
                    onClick={() => setPickBy("score")}><i class="list icon" aria-hidden="true" />Individual scores</button>
          </div>
          <Show when={pickBy() === "trait"}
                fallback={<ScorePicker scored={new Set((prs()?.scores ?? []).map((s) => s.pgs_id))} running={running()} who={everyone()}
                                       onScore={(ids) => { setPicking(false); void run(ids); }} />}>
            <PrsTraitPicker running={running()} who={everyone()} onScore={(ids) => { setPicking(false); void run(ids); }} />
          </Show>
        </Show>
        <Show when={parsed().bad.length > 0}>
          <p class="prs-bad">Not a PGS Catalog id: {parsed().bad.join(", ")} (ids look like PGS000018).</p>
        </Show>
      </Show>
      <Show when={error()}>
        <Notice icon="exclamation circle" kind="negative"><p>The scores did not start: {error()}</p></Notice>
      </Show>
      <Show when={saidJob()}>
        {(current) => (
          <Switch>
            <Match when={!finishedJob(current())}>
              <Notice icon="notched circle loading" kind="info">
                <p>Scoring for {props.members.length === 1 ? "this sample" : `${props.members.length} samples`} ({current().status}): about 40 seconds a score{props.members.length === 1 ? "" : " for each sample"}, less when cached.</p>
              </Notice>
            </Match>
            <Match when={(current().status === "succeeded" || current().status === "partial") && unscored(current()).length > 0}>
              <Notice icon="exclamation triangle" kind="warning">
                <div class="header">Not everything was scored</div>
                <For each={unscored(current())}>
                  {(s) => <p>{props.members.length === 1 ? "" : `${props.label(s.sample_id ?? s.requested)}: `}{sentence(s.error ?? "")}.{s.status === "skipped" ? " This sample was not scored." : " The table has no row for what was not scored; the reason is in the job's log."}</p>}
                </For>
                <Show when={canScore() && stillMissing(current()).length > 0}>
                  <button type="button" class="ui small teal button" onClick={() => void run(stillMissing(current()))}>
                    <i class="redo icon" aria-hidden="true" />Try {stillMissing(current()).length === 1 ? "it" : `these ${stillMissing(current()).length}`} again
                  </button>
                </Show>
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
      <Show when={prs() && Object.keys(prs()?.not_for_species ?? {}).length > 0}>
        <p class="muted">
          No polygenic scores for: {Object.entries(prs()?.not_for_species ?? {}).map(([id, why]) => `${props.label(id)} (${why})`).join("; ")}.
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
            <div class="header">No polygenic score for {props.members.length === 1 ? "this sample" : "this cohort"} yet</div>
            <p>{canScore()
              ? (props.members.length === 1
                ? "Choose scores in the catalog above, or type their PGS Catalog ids: each is computed against this sample's own inferred ancestry."
                : "Choose scores in the catalog above, or type their PGS Catalog ids: each is computed for every sample, against that sample's own inferred ancestry.")
              : (props.emptyHint ?? "No score has been computed here yet.")}</p>
          </Notice>
        </Match>
        <Match when={true}>
          <div class="prs-tools">
            <div class="ui small buttons prs-view" role="group" aria-label="Show the scores">
              <button type="button" class="ui button" classList={{ active: view() === "traits", teal: view() === "traits" }}
                      aria-pressed={view() === "traits"} onClick={() => setView("traits")}>
                <i class="chart area icon" aria-hidden="true" />By trait
              </button>
              <button type="button" class="ui button" classList={{ active: view() === "scores", teal: view() === "scores" }}
                      aria-pressed={view() === "scores"} onClick={() => setView("scores")}>
                <i class="table icon" aria-hidden="true" />By score
              </button>
            </div>
            <div class="ui small icon input">
              <input type="search" placeholder="Filter by trait or id" aria-label="Filter the scores" value={query()}
                     onInput={(event) => setQuery(event.currentTarget.value)} />
              <i class="search icon" aria-hidden="true" />
            </div>
            <span class="muted">
              <Show when={view() === "traits"} fallback={<>{scores().length} of {prs()?.scores.length} scores</>}>
                {counted(prs()?.traits.length ?? 0, "trait")}, {counted(prs()?.scores.length ?? 0, "score")}
              </Show> · percentile within {against() ? `the ${GROUPS.find(([code]) => code === against())?.[1]} reference group` : "each person's reference group"}</span>
            <span class="spacer" />
            <button type="button" class="ui small basic button" title="Every score shown, with each person's percentile, as a table for a spreadsheet"
                    onClick={() => saveCsv(scoresCsv(scores(), props.members, props.label))}>
              <i class="download icon" aria-hidden="true" />Table (CSV)
            </button>
            <Show when={canScore() && view() === "scores"}>
              <button type="button" class="ui small basic teal button" disabled={selected().size === 0 || running()}
                      onClick={() => void run([...selected()])}>
                <i class="redo icon" aria-hidden="true" />Score {selected().size || ""} ticked again{props.members.length === 1 ? "" : " for everyone"}
              </button>
              <Show when={props.remove}>
                <button type="button" class="ui small button" classList={{ basic: !removing(), red: removing() }}
                        disabled={selected().size === 0 || running()} onClick={() => void removeTicked()}
                        title="Takes the saved results away. The genomes and the reports already written stay.">
                  <i class="trash alternate outline icon" aria-hidden="true" />{removing() ? `Yes, remove ${selected().size}` : `Remove ${selected().size || ""} ticked`}{props.members.length === 1 ? "" : " for everyone"}
                </button>
              </Show>
            </Show>
          </div>
          <div class="prs-reading">
            <label>Compare with{" "}
              <select aria-label="Reference group to compare with" value={against()} onChange={(event) => setAgainst(event.currentTarget.value)}>
                <option value="">{props.members.length === 1 ? "The person's own group" : "Each person's own group"}</option>
                <For each={GROUPS}>{([code, name]) => <option value={code}>{name}</option>}</For>
              </select>
            </label>
            <Show when={view() === "traits" && props.summary}>
              <label>Summary counts{" "}
                <select aria-label="Which score models the summary counts" value={models()} onChange={(event) => setModels(event.currentTarget.value as PrsModels)}>
                  <For each={MODELS}>{([key, name]) => <option value={key}>{name}</option>}</For>
                </select>
              </label>
            </Show>
            <label title="A whole genome's file lists only the places that differ from the reference. Normally a place it does not list counts as the usual letters. Files from a chip, an exome or a panel are always scored on what they list.">
              <input type="checkbox" checked={asRead()} onChange={(event) => setAsRead(event.currentTarget.checked)} />
              {" "}Count only positions the file lists
            </label>
          </div>
          <Show when={notYet().length > 0}>
            <div class="ui info message visible prs-not-yet" role="status">
              <span>{counted(notYet().length, "score")} {notYet().length === 1 ? "is" : "are"} not computed this way yet. The results you had stay as they are.</span>
              <Show when={canScore()}>
                <button type="button" class="ui small teal button" disabled={running()} onClick={() => void run(notYet().slice(0, MOST_AT_ONCE))}>
                  <i class="calculator icon" aria-hidden="true" />Compute {notYet().length > MOST_AT_ONCE ? `the first ${MOST_AT_ONCE}` : notYet().length === 1 ? "it" : "them"}
                </button>
              </Show>
            </div>
          </Show>
          <Show when={view() === "traits"}>
            <PrsByTrait prs={prs()!} query={query()} label={props.label} ordinal={ordinal} chart={chart} reading={reading()} models={models()}
                        summary={props.summary && ((ids) => props.summary!(ids, reading(), models()))} />
          </Show>
          <Show when={view() === "scores" && wide()}>
            {/* Remade when the people or the right to score change: a grid's columns are fixed when it is made. */}
            <Show when={`${props.members.join("|")}#${canScore()}`} keyed>
              <PrsScoreGrid scores={scores()} members={props.members} label={props.label} notReady={prs()?.not_ready ?? {}}
                            ordinal={ordinal} canScore={canScore()} selected={selected()} onSelect={setSelected} chart={chart} />
            </Show>
          </Show>
          <Show when={view() === "scores" && !wide()}>
          <div class="prs-table-wrap">
            <table class="ui very basic compact table prs-table">
              <thead>
                <tr>
                  <Show when={canScore()}>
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
                      <Show when={canScore()}>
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
                        {(id) => <td data-label={props.label(id)}><PrsResult cell={score.results[id]} notReady={prs()?.not_ready[id]} /></td>}
                      </For>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
          </Show>
        </Match>
      </Switch>
    </div>
  );
}

const PAGE = 50;

/** Choose scores from the PGS Catalog, as the current app's grid does (Anton, 653692725: "datagrid with selection"): a
 * search over names, traits and just-prs's curated concepts (the lead's `/api/prs/scores`, 4d7b47f), a tick per row,
 * curated scores first. A score that gives no population percentile today says so before it is chosen. */
export function ScorePicker(props: { scored: Set<string>; running: boolean; who?: string; onScore: (ids: string[]) => void }) {
  const [typed, setTyped] = createSignal("");
  const [query, setQuery] = createSignal("");
  const [limit, setLimit] = createSignal(PAGE);
  const [chosen, setChosen] = createSignal<Map<string, string>>(new Map());
  let timer: ReturnType<typeof setTimeout> | undefined;
  onCleanup(() => clearTimeout(timer));
  // Over 600 px the grid reads the catalog itself, page by page as it scrolls; the plain list below is the phone's.
  const wide = useWide();
  const [gridTotal, setGridTotal] = createSignal<number | null>(null);
  const [gridError, setGridError] = createSignal<string | null>(null);
  const [page] = createResource(() => (wide() ? false : { q: query(), limit: limit() }), (k) => searchPrsScores(k.q, k.limit, 0));
  const rows = () => (page.error ? [] : (page()?.scores ?? []));
  const total = () => (wide() ? gridTotal() : (page()?.total ?? null));
  const toggle = (row: PrsScoreRow) => {
    const next = new Map(chosen());
    if (next.has(row.pgs_id)) next.delete(row.pgs_id); else next.set(row.pgs_id, row.concept || row.trait || row.name);
    setChosen(next);
  };
  return (
    <div class="ui segment score-picker">
      <div class="picker-head">
        <b>Choose scores</b>
        <div class="ui small icon input">
          <input type="search" placeholder="Search a trait, e.g. height, coronary, night owl" aria-label="Search the score catalog"
                 value={typed()} onInput={(event) => {
                   const value = event.currentTarget.value;
                   setTyped(value);
                   clearTimeout(timer);
                   timer = setTimeout(() => { setQuery(value.trim()); setLimit(PAGE); }, 300);
                 }} />
          <i class="search icon" aria-hidden="true" />
        </div>
        <span class="muted">
          <Show when={total() !== null} fallback="Reading the catalog…">{total()?.toLocaleString()} scores{query() ? ` match “${query()}”` : ""}</Show>
        </span>
        <span class="spacer" />
        <button type="button" class="ui teal button" disabled={chosen().size === 0 || props.running}
                onClick={() => { props.onScore([...chosen().keys()]); setChosen(new Map()); }}>
          <i class="calculator icon" aria-hidden="true" />Score {chosen().size || ""} chosen for {props.who ?? "everyone"}
        </button>
      </div>
      <Show when={chosen().size > 0}>
        <div class="picker-chosen">
          <For each={[...chosen().entries()]}>
            {([id, label]) => (
              <span class="ui small teal label">{label || id} <small>{id}</small>
                <i class="delete icon" role="button" aria-label={`Unchoose ${id}`}
                   onClick={() => { const next = new Map(chosen()); next.delete(id); setChosen(next); }} />
              </span>
            )}
          </For>
        </div>
      </Show>
      <Show when={wide() ? gridError() : page.error}>
        <Notice icon="exclamation circle" kind="negative"><p>The score catalog could not be read: {wide() ? gridError() : String(page.error?.message)}</p></Notice>
      </Show>
      <Show when={wide()}>
        <ScorePickerGrid query={query()} scored={props.scored} chosen={chosen()} onToggle={toggle} onTotal={setGridTotal} onError={setGridError} />
      </Show>
      <Show when={!wide()}>
      <div class="picker-table-wrap">
        <table class="ui very basic compact selectable table picker-table">
          <thead>
            <tr><th class="tick" /><th>Trait</th><th>Score</th><th>Variants</th><th>Quality</th><th>Higher score means</th></tr>
          </thead>
          <tbody>
            <For each={rows()}>
              {(row) => (
                <tr classList={{ ticked: chosen().has(row.pgs_id) }} onClick={() => toggle(row)}>
                  <td class="tick">
                    <input type="checkbox" aria-label={`Choose ${row.pgs_id}`} checked={chosen().has(row.pgs_id)}
                           onClick={(event) => event.stopPropagation()} onChange={() => toggle(row)} />
                  </td>
                  <td>
                    <b>{row.concept || row.trait || row.name}</b>
                    <Show when={row.concept && row.trait && row.trait !== row.concept}><br /><small class="muted">{row.trait}</small></Show>
                    <Show when={props.scored.has(row.pgs_id)}> <span class="ui mini basic teal label">scored</span></Show>
                  </td>
                  <td>
                    <a href={`https://www.pgscatalog.org/score/${row.pgs_id}/`} target="_blank" rel="noopener"
                       onClick={(event) => event.stopPropagation()}>{row.pgs_id}</a>
                    <Show when={!row.percentile_available}>
                      <br /><small class="prs-caveat" title="Scoring gives a match rate only: no reference distribution to place a person in">
                        <i class="info circle icon" aria-hidden="true" />no percentile yet</small>
                    </Show>
                  </td>
                  <td>{row.n_variants?.toLocaleString() ?? ""}</td>
                  <td><small>{row.quality_label}</small></td>
                  <td>
                    <Show when={row.higher_percentile_means} fallback={<small class="muted">Not reviewed yet</small>}>
                      <small>{row.higher_percentile_means}</small>
                    </Show>
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <Show when={(page()?.total ?? 0) > rows().length}>
        <button type="button" class="ui small basic button" disabled={page.loading} onClick={() => setLimit(limit() + PAGE)}>
          Show {Math.min(PAGE, (page()?.total ?? 0) - rows().length)} more
        </button>
      </Show>
      </Show>
    </div>
  );
}
