import { createResource, createSignal, For, Match, onCleanup, Show, Switch } from "solid-js";
import {
  finishedJob,
  followJob,
  getAncestry,
  listAncestryModels,
  startAncestry,
  type AncestryAnswer,
  type AncestryModel,
  type JobView,
  type MixtureResult,
  type PopulationResult,
  type SampleAncestry,
  type SampleInfo,
} from "../api/client";

/** Where a person's answers come from: one sample, or a cohort whose answers come in member order. */
export type AncestryTarget = { sample: SampleInfo } | { user: string; cohortId: string };

const percent = (x: number): string => {
  const p = x * 100;
  return p >= 99.5 ? "over 99 %" : p > 0 && p < 1 ? "under 1 %" : `${Math.round(p)} %`;
};

/** A population model's answer. Not close to any population of the panel (both public genomes, the lead's contract):
 * it leads with that, and the ranked list is the nearest ones, never the answer. */
function PopulationAnswer(props: { result: PopulationResult }) {
  const top = () => props.result.ranked.slice(0, 5);
  return (
    <div class="ancestry-population">
      <Show when={props.result.close_to_panel} fallback={
        <p class="ancestry-lead"><strong>Not close to any population in the panel.</strong> The nearest ones are listed
          below as the nearest, not as an answer.</p>
      }>
        <p class="ancestry-lead">Closest population in the panel: <strong>{top()[0]?.name ?? "none"}</strong>
          {top()[0] ? ` (${percent(top()[0].probability)})` : ""}.</p>
      </Show>
      <Show when={props.result.broad_group}>
        <p class="ancestry-broad">Broad group: {props.result.broad_group}</p>
      </Show>
      <ol class="ancestry-ranked">
        <For each={top()}>
          {(row) => (
            <li>
              <span class="ancestry-name" title={row.label}>{row.name}</span>
              <span class="ancestry-bar" role="img" aria-label={percent(row.probability)}>
                <span class="ancestry-fill" style={{ width: `${Math.max(1, row.probability * 100)}%` }} />
              </span>
              <span class="ancestry-value">{percent(row.probability)}</span>
            </li>
          )}
        </For>
      </ol>
    </div>
  );
}

/** A mixture model's answer: each share is "like gnomAD's group X", never "ancestors from X" (the contract). */
function MixtureAnswer(props: { result: MixtureResult; reference: string }) {
  const shares = () => [...props.result.shares].sort((a, b) => b.share - a.share);
  return (
    <div class="ancestry-mixture">
      <ul class="ancestry-ranked">
        <For each={shares()}>
          {(row) => (
            <li>
              <span class="ancestry-name">like {props.reference}'s group <strong>{row.name}</strong></span>
              <span class="ancestry-bar" role="img" aria-label={percent(row.share)}>
                <span class="ancestry-fill" style={{ width: `${row.share * 100}%` }} />
                <Show when={row.low !== null && row.high !== null}>
                  <span class="ancestry-interval" title={`From ${percent(row.low ?? 0)} to ${percent(row.high ?? 0)}`}
                        style={{ left: `${(row.low ?? 0) * 100}%`, width: `${((row.high ?? 0) - (row.low ?? 0)) * 100}%` }} />
                </Show>
              </span>
              <span class="ancestry-value">{percent(row.share)}
                <Show when={row.low !== null && row.high !== null}>
                  <small> ({percent(row.low ?? 0)} to {percent(row.high ?? 0)})</small>
                </Show>
              </span>
            </li>
          )}
        </For>
      </ul>
      <p class="ancestry-markers">Positions used: {props.result.markers.called.toLocaleString()} read from the file,
        {" "}{props.result.markers.restored.toLocaleString()} inferred, {props.result.markers.absent.toLocaleString()} not in the file.</p>
    </div>
  );
}

function AnswerCell(props: { model: AncestryModel; answer: AncestryAnswer | undefined; refusal: string | null;
                             readOnly: boolean; busy: boolean; onRun: () => void }) {
  const a = () => props.answer;
  return (
    <div class="ancestry-cell">
      <Switch fallback={<p class="muted">No answer from the server for this model.</p>}>
        <Match when={props.refusal}>
          <p class="muted">{props.refusal}</p>
        </Match>
        <Match when={!props.model.installed || a()?.status === "not_installed"}>
          <p class="muted">This model's files are not on this machine.</p>
        </Match>
        <Match when={a()?.status === "not_assessed"}>
          <p class="muted">Not assessed: {a()?.reason ?? "no reason given"}</p>
        </Match>
        <Match when={a()?.status === "not_computed"}>
          <p class="muted">Not computed yet.</p>
          <Show when={!props.readOnly}>
            <button type="button" class="ui mini teal button" disabled={props.busy} onClick={() => props.onRun()}>
              <i class="play icon" aria-hidden="true" />Run
            </button>
          </Show>
        </Match>
        <Match when={a()?.status === "computed" && a()?.result}>
          <Show when={a()?.stale}>
            <p class="ancestry-stale"><i class="exclamation triangle icon" aria-hidden="true" />Computed before this file
              last changed: run it again for an answer about the file as it is.</p>
          </Show>
          <Show when={props.model.kind === "population"}
                fallback={<MixtureAnswer result={a()!.result as MixtureResult} reference={props.model.reference.name} />}>
            <PopulationAnswer result={a()!.result as PopulationResult} />
          </Show>
          <Show when={a()?.computed_at}>
            <p class="muted ancestry-when">Computed {new Date(a()!.computed_at!).toLocaleString()}</p>
          </Show>
        </Match>
      </Switch>
    </div>
  );
}

/** The Ancestry tab (Anton, 2026-12-24: "ancestry tab in results with possible models"): one block per model, its
 * description, reference and caveats visible (the contract: never in a tooltip), then each person's answer. */
export function AncestryTab(props: { target: AncestryTarget; members: { id: string; label: string }[]; readOnly: boolean }) {
  const [models] = createResource(listAncestryModels);
  const [answers, { refetch }] = createResource(() => props.target, getAncestry);
  const [job, setJob] = createSignal<JobView | null>(null);
  const [error, setError] = createSignal<string | null>(null);
  const [intervals, setIntervals] = createSignal(false);
  let stop: (() => void) | null = null;
  onCleanup(() => stop?.());

  const running = () => { const j = job(); return j !== null && !finishedJob(j); };
  const answerOf = (memberIndex: number, modelId: string): { answer?: AncestryAnswer; refusal: string | null } => {
    const list: SampleAncestry[] = answers() ?? [];
    const person = list.find((p) => p.sample_id === props.members[memberIndex].id) ?? list[memberIndex];
    return { answer: person?.models.find((m) => m.id === modelId), refusal: person?.species_refusal ?? null };
  };
  const run = async (ids: string[]) => {
    setError(null);
    try {
      const started = await startAncestry(props.target, ids, intervals());
      setJob(started);
      stop?.();
      stop = followJob(started.job_id, setJob, (last) => { if (last) setJob(last); void refetch(); });
    } catch (e) {
      setError(String((e as Error).message));
    }
  };
  const runnable = () => (models() ?? []).filter((m) => m.installed).map((m) => m.id)
    .filter((id) => props.members.some((_, i) => answerOf(i, id).answer?.status !== "computed" && !answerOf(i, id).refusal));

  return (
    <div class="ancestry-tab">
      <Show when={models.error || answers.error}>
        <div class="ui negative message">The ancestry models could not be read: {String((models.error ?? answers.error)?.message ?? "")}</div>
      </Show>
      <Show when={!props.readOnly && (models() ?? []).some((m) => m.installed)}>
        <div class="ancestry-controls">
          <button type="button" class="ui teal button" disabled={running() || runnable().length === 0} onClick={() => void run(runnable())}>
            <i class="play icon" aria-hidden="true" />{runnable().length ? "Run the models not computed yet" : "Every installed model is computed"}
          </button>
          <label class="ancestry-intervals">
            <input type="checkbox" checked={intervals()} onChange={(e) => setIntervals(e.currentTarget.checked)} />
            {" "}With uncertainty ranges for the shares (8 to 17 minutes per genome instead of about half a minute)
          </label>
          <Show when={job()}>
            <span class={`ui label ${running() ? "blue" : job()!.status === "succeeded" ? "green" : "orange"}`}>
              {running() ? "Running" : job()!.status}
            </span>
          </Show>
        </div>
      </Show>
      <Show when={error()}><div class="ui negative message">{error()}</div></Show>
      <For each={models() ?? []}>
        {(model) => (
          <section class="ui segment ancestry-model">
            <h4 class="ui header">{model.title}
              <div class="sub header">{model.description}</div>
            </h4>
            <Show when={model.caveats.length}>
              <ul class="ancestry-caveats">
                <For each={model.caveats}>{(c) => <li><i class="info circle icon" aria-hidden="true" />{c}</li>}</For>
              </ul>
            </Show>
            <p class="muted ancestry-reference">Reference: {model.reference.name}
              {model.reference.licence ? `, ${model.reference.licence}` : ""}
              <Show when={model.reference.source}>{" · "}<a href={model.reference.source} target="_blank" rel="noopener">source</a></Show></p>
            <div class="ancestry-people">
              <For each={props.members}>
                {(member, i) => (
                  <div class="ancestry-person">
                    <h5>{member.label}</h5>
                    <AnswerCell model={model} answer={answerOf(i(), model.id).answer} refusal={answerOf(i(), model.id).refusal}
                                readOnly={props.readOnly} busy={running()} onRun={() => void run([model.id])} />
                  </div>
                )}
              </For>
            </div>
          </section>
        )}
      </For>
      <Show when={models() && models()!.length === 0}>
        <p class="muted">No ancestry model is known to this installation.</p>
      </Show>
    </div>
  );
}
