import { createEffect, createSignal, For, Match, Show, Switch } from "solid-js";
import { cancelJob, comparisonUrl, dagsterRunUrl, finishedJob, runJobAgain, type JobView } from "../api/client";
import { dagsterRuns, doing, doneSoFar, kindOf, lasted, shareDone } from "./jobWords";
import { useJobs } from "./jobsFeed";

/** A comparison's address from its output path: the report lies in the folder of the user who ran it
 * (`.../users/<user>/comparisons/<file>`), which need not be the folder open now. */
function reportAddress(job: JobView, fallbackUser: string): string {
  const parts = (job.output_path ?? "").split(/[\\/]/);
  const at = parts.lastIndexOf("comparisons");
  return comparisonUrl(at > 0 ? parts[at - 1] : fallbackUser, job.output_path ?? "");
}

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

/** What stands where a run card has no run to link. Every kind is a Dagster run except a download, which only waits
 * on the network; a run finished before its kind became one has none either. */
function noRun(job: JobView): string {
  if (job.kind === "download") return "not a Dagster run: a background worker of this app";
  return finishedJob(job) ? "no Dagster run is recorded for it" : "its run has not been created yet";
}

/** The kinds that can be run again, with what a new run does (`lite_mcp.rerun.RERUN_KINDS`). */
const AGAIN: Record<string, string> = {
  annotation: "Starts a new run with the same samples and modules. The file is not read again when its earlier reading is still current.",
  comparison: "Writes a new comparison report of the same people from their latest annotations. The earlier report stays.",
  prs: "Scores the same people for the same scores. A score already saved and still current is kept, not computed twice.",
  ancestry: "Runs the same ancestry models for the same people.",
  prediction: "Runs the same model on the same choice of variants. The earlier report stays.",
};

const STATUS_COLOUR: Record<string, string> = {
  queued: "grey", running: "blue", succeeded: "green", partial: "orange", failed: "red", canceled: "grey",
};

function took(job: JobView, now: number): string {
  if (!job.started_at) return "not started yet";
  return job.finished_at ? `took ${lasted(job.started_at, Date.parse(job.finished_at))}` : `running for ${lasted(job.started_at, now)}`;
}

/** Every analysis run that touches the given samples (Anton, 2026-12-22: "why I do not have a tab on Analysis runs
 * ... where the dagster link and status are"): its kind, status, times, samples, modules, error, the end of its log,
 * what it has done so far, and its run in Dagster (one per sample, or one for everyone: a comparison, relatedness), from
 * the page's shared list (`jobsFeed`). A normalization is not one of them (Anton, 2026-12-26: "showing normalization runs
 * is overkill"): its progress stands in the sample's own column. `onActive` tells the tab whether to show its running badge. */
export function RunsTab(props: {
  sampleIds: string[];
  user: string;
  label: (sampleId: string) => string;
  moduleTitle?: (name: string) => string;
  onActive?: (active: boolean) => void;
  onOpenReport?: (url: string, title: string) => void;
  /** A run that was active has ended: the view reads its reports and files again. */
  onFinished?: () => void;
  /** A cohort lists the runs of its own people only (every sample of the run is a member); a sample lists every run
   * that touched it. */
  within?: boolean;
}) {
  const { jobs, error, loading, now, refetch } = useJobs();
  const mine = (): JobView[] => {
    const wanted = new Set(props.sampleIds);
    const has = (s: { sample_id: string | null; requested: string }) => wanted.has(s.sample_id ?? s.requested);
    return (jobs() ?? []).filter((job) => {
      const samples = job.samples ?? [];
      return job.kind !== "normalize" && samples.length > 0 && (props.within ? samples.every(has) : samples.some(has));
    });
  };
  const active = () => mine().some((job) => !finishedJob(job));
  let wasActive = false;
  createEffect(() => {
    const now = active();
    props.onActive?.(now);
    if (wasActive && !now) props.onFinished?.();
    wasActive = now;
  });
  const title = (name: string) => props.moduleTitle?.(name) ?? name;
  // Stop and Run again (the old app's run list had both). Stop asks once more in place, since a stopped run's
  // unfinished samples must be started again; `asking` and `busy` hold the run concerned, `problems` what the API said.
  const [asking, setAsking] = createSignal<string | null>(null);
  const [busy, setBusy] = createSignal<string | null>(null);
  const [problems, setProblems] = createSignal<Record<string, string>>({});
  const act = async (job: JobView, action: () => Promise<unknown>) => {
    setBusy(job.job_id);
    setAsking(null);
    setProblems({ ...problems(), [job.job_id]: "" });
    try {
      await action();
    } catch (problem) {
      setProblems({ ...problems(), [job.job_id]: String((problem as Error).message) });
    } finally {
      setBusy(null);
      void refetch();
    }
  };
  /** A run that ended can be started again with what it was asked for, which the server keeps with the job. */
  const again = (job: JobView, readFileAgain: boolean) => act(job, () => runJobAgain(job.job_id, readFileAgain));
  return (
    <div class="runs">
      <div class="runs-head">
        <span class="list-heading">Analysis runs</span>
        <button type="button" class="ui mini basic button" onClick={() => void refetch()}>
          <i class="sync alternate icon" classList={{ loading: loading() }} aria-hidden="true" />Refresh
        </button>
      </div>
      <Switch>
        <Match when={error()}>
          <div class="ui negative message">The runs could not be read: {error()}</div>
        </Match>
        <Match when={jobs() === undefined}>
          <p class="muted"><i class="notched circle loading icon" />Reading the runs…</p>
        </Match>
        <Match when={mine().length === 0}>
          <p class="muted">No run yet for {props.sampleIds.length === 1 ? "this sample" : "these samples"}.</p>
        </Match>
        <Match when={true}>
          <ul class="run-list">
            <For each={mine()}>
              {(job) => {
                const kind = () => kindOf(job);
                const inDagster = () => dagsterRuns(job, props.label);
                return (
                  <li class="run-card" classList={{ "run-active": !finishedJob(job) }}>
                    <div class="run-top">
                      <i class={`large ${kind().icon} icon`} aria-hidden="true" />
                      <span class="run-title">{kind().words}</span>
                      <span class={`ui small ${STATUS_COLOUR[job.status] ?? "grey"} label`}>
                        <Show when={!finishedJob(job)}><i class="sync alternate loading icon" aria-hidden="true" /></Show>
                        {job.status}
                      </span>
                      <span class="spacer" />
                      <Show when={!finishedJob(job)}>
                        <Show when={asking() === job.job_id}
                              fallback={
                                <button type="button" class="ui small basic red button" disabled={busy() === job.job_id}
                                        classList={{ loading: busy() === job.job_id }} onClick={() => setAsking(job.job_id)}>
                                  <i class="stop icon" aria-hidden="true" />Stop
                                </button>
                              }>
                          <span class="run-ask">Stop this run?</span>
                          <button type="button" class="ui small red button" onClick={() => void act(job, () => cancelJob(job.job_id))}>
                            <i class="stop icon" aria-hidden="true" />Yes, stop it
                          </button>
                          <button type="button" class="ui small basic button" onClick={() => setAsking(null)}>Keep running</button>
                        </Show>
                      </Show>
                      <Show when={finishedJob(job) && AGAIN[job.kind] !== undefined}>
                        <button type="button" class="ui small basic button" disabled={busy() !== null}
                                classList={{ loading: busy() === job.job_id }}
                                title={AGAIN[job.kind]}
                                onClick={() => void again(job, false)}>
                          <i class="redo icon" aria-hidden="true" />Run again
                        </button>
                        <Show when={job.kind === "annotation"}>
                        <button type="button" class="ui small basic button" disabled={busy() !== null}
                                title="Starts a new run with the same samples and modules, and reads each file again from the start instead of reusing its earlier reading. Slower."
                                onClick={() => void again(job, true)}>
                          <i class="sync icon" aria-hidden="true" />Run again from the file
                        </button>
                        </Show>
                      </Show>
                      <Show when={job.kind === "comparison" && job.status === "succeeded" && job.output_path}>
                        <a class="ui small teal button" href={reportAddress(job, props.user)} target="_blank" rel="noopener"
                           onClick={(event) => {
                             if (!props.onOpenReport || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
                             event.preventDefault();
                             props.onOpenReport(reportAddress(job, props.user), "Comparison report");
                           }}>
                          <i class="columns icon" aria-hidden="true" />Open report
                        </a>
                      </Show>
                    </div>
                    <div class="run-meta">
                      {job.created_at ? `Started ${when.format(new Date(job.created_at))}` : "Start time not recorded"} · {took(job, now())}
                      <span class="muted"> · run {job.job_id}</span>
                    </div>
                    <Show when={doing(job, props.label)}>
                      {(now) => (
                        <div class="run-row">
                          <b>Now</b>
                          <div class="run-now" role="status">
                            <span class="activity-now">{now()}</span>
                            <Show when={shareDone(job) !== null}>
                              <div class="ui tiny teal progress active"><div class="bar" style={{ width: `${Math.round(100 * Math.max(0.02, shareDone(job) ?? 0))}%` }} /></div>
                            </Show>
                          </div>
                        </div>
                      )}
                    </Show>
                    <Show when={doneSoFar(job, props.label, title).length > 0}>
                      <div class="run-row">
                        <b>Done</b>
                        <ul class="run-done">
                          <For each={doneSoFar(job, props.label, title)}>{(line) => <li title={line.title}><b>{line.who}</b> {line.words}</li>}</For>
                        </ul>
                      </div>
                    </Show>
                    <div class="run-row">
                      <b>Samples</b>
                      <For each={job.samples ?? []}>
                        {(sample) => (
                          <span class="ui basic label" title={sample.error ?? undefined} classList={{ red: sample.status === "failed" }}>
                            {props.label(sample.sample_id ?? sample.requested)}
                            <Show when={sample.status !== job.status}><span class="detail">{sample.status}</span></Show>
                          </span>
                        )}
                      </For>
                    </div>
                    <For each={(job.samples ?? []).filter((s) => s.note)}>
                      {(sample) => (
                        <div class="run-row">
                          <b>{props.label(sample.sample_id ?? sample.requested)}</b>
                          <span class="muted">{sample.note}</span>
                        </div>
                      )}
                    </For>
                    <div class="run-row">
                      <b>Modules</b>
                      <Show when={(job.modules ?? []).length > 0}
                            fallback={<span class="muted">{job.kind === "comparison" ? "the modules of each sample's latest annotation" : "none: this run reads no modules"}</span>}>
                        <For each={job.modules ?? []}>{(name) => <span class="ui basic label" title={name}>{title(name)}</span>}</For>
                      </Show>
                    </div>
                    <div class="run-row">
                      <b>Dagster</b>
                      <Show when={inDagster().length > 0}
                            fallback={
                              <span class="muted">{noRun(job)}</span>
                            }>
                        <For each={inDagster()}>
                          {(run) => (
                            <a class="ui small basic blue button" href={dagsterRunUrl(job, run.run_id)} target="_blank" rel="noopener">
                              <i class="external alternate icon" aria-hidden="true" />{run.words}
                            </a>
                          )}
                        </For>
                      </Show>
                    </div>
                    <Show when={problems()[job.job_id]}>
                      <div class="ui negative message run-error">{problems()[job.job_id]}</div>
                    </Show>
                    <Show when={job.error}>
                      <div class="ui negative message run-error">{job.error}</div>
                    </Show>
                    <Show when={(job.log_tail ?? []).length > 0}>
                      <details class="run-log" open={!finishedJob(job) || job.status === "failed"}>
                        <summary>Log, last {(job.log_tail ?? []).length} lines</summary>
                        <pre>{(job.log_tail ?? []).join("\n")}</pre>
                      </details>
                    </Show>
                  </li>
                );
              }}
            </For>
          </ul>
        </Match>
      </Switch>
    </div>
  );
}
