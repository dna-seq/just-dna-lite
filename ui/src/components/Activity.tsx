import { createEffect, createSignal, For, onCleanup, Show, type JSX } from "solid-js";
import { dagsterRunUrl, finishedJob, type JobView } from "../api/client";
import { dagsterRuns, doing, kindOf, lasted } from "./jobWords";
import { useJobs } from "./jobsFeed";

const SEEN_KEY = "jdl-runs-seen";
/** How many ended runs the panel names. */
const ENDED_SHOWN = 5;

const nameOf = (sampleId: string) => sampleId.split("/").pop() ?? sampleId;
const sampleHref = (sampleId: string) => {
  const user = new URLSearchParams(window.location.search).get("user") ?? window.sessionStorage.getItem("jdl-user");
  return `/?${user ? `user=${encodeURIComponent(user)}&` : ""}sample=${encodeURIComponent(sampleId)}`;
};

/** Everything the app is working on, in the top bar of every page (Anton, 2026-12-26: "if any work is happening as a
 * user I should be informed about it in ui"): how many runs go and wait, and in the panel each one with its people,
 * what it is doing now, for how long, its run in Dagster, and what ended or failed since the person last looked. */
export function Activity() {
  const feed = useJobs();
  const [open, setOpen] = createSignal(false);
  // What had ended before this visit is old news; opening the panel and closing it makes the rest old too.
  const [seen, setSeen] = createSignal(Number(window.sessionStorage.getItem(SEEN_KEY)) || Date.now());
  createEffect(() => window.sessionStorage.setItem(SEEN_KEY, String(seen())));
  const all = () => feed.jobs() ?? [];
  const running = () => all().filter((job) => job.status === "running");
  const waiting = () => all().filter((job) => job.status === "queued");
  const ended = () => all().filter(finishedJob);
  const news = () => ended().filter((job) => job.finished_at && Date.parse(job.finished_at) > seen());
  // A problem that was tried again since is the newer run's to report, not a second problem.
  const people = (job: JobView) => (job.samples ?? []).map((s) => s.sample_id ?? s.requested).sort().join("+");
  const triedAgain = (job: JobView) =>
    all().some((other) => other.kind === job.kind && (other.created_at ?? "") > (job.created_at ?? "") && people(other) === people(job));
  const failed = () => news().filter((job) => (job.status === "failed" || job.status === "partial") && !triedAgain(job));
  const words = () => {
    if (feed.error() !== null) return "The runs cannot be read";
    if (feed.jobs() === undefined) return "Reading the runs";
    const parts = [running().length > 0 ? `${running().length} running` : "", waiting().length > 0 ? `${waiting().length} waiting` : ""].filter(Boolean);
    if (parts.length > 0) return parts.join(", ");
    if (failed().length > 0) return "Nothing running";
    return news().length > 0 ? `${news().length} finished` : "Nothing running";
  };
  // Kept at once, for a person who leaves by a link in the panel; what is new stays marked until the panel closes.
  const show = () => { setOpen(true); window.sessionStorage.setItem(SEEN_KEY, String(Date.now())); };
  const close = () => { setOpen(false); setSeen(Date.now()); };
  let box: HTMLDivElement | undefined;
  const outside = (event: MouseEvent) => { if (open() && box && !box.contains(event.target as Node)) close(); };
  const escape = (event: KeyboardEvent) => { if (open() && event.key === "Escape") close(); };
  document.addEventListener("click", outside);
  document.addEventListener("keydown", escape);
  onCleanup(() => { document.removeEventListener("click", outside); document.removeEventListener("keydown", escape); });

  const card = (job: JobView): JSX.Element => (
    <li class="activity-run" classList={{ "activity-failed": job.status === "failed" }}>
      <div class="activity-run-head">
        <i class={`${kindOf(job).icon} icon`} aria-hidden="true" />
        <b>{kindOf(job).words}</b>
        <span class="muted">
          {job.status === "running" && job.started_at ? `for ${lasted(job.started_at, feed.now())}`
            : finishedJob(job) ? `${job.status}${job.started_at && job.finished_at ? ` after ${lasted(job.started_at, Date.parse(job.finished_at))}` : ""}` : ""}
        </span>
      </div>
      <Show when={doing(job, nameOf)}>{(now) => <div class="activity-now">{now()}</div>}</Show>
      <Show when={finishedJob(job) && job.error}><div class="activity-error">{job.error}</div></Show>
      <For each={finishedJob(job) && !job.error ? (job.samples ?? []).filter((s) => s.error) : []}>
        {(s) => <div class="activity-error">{nameOf(s.sample_id ?? s.requested)}: {s.error}</div>}
      </For>
      <div class="activity-links">
        <For each={(job.samples ?? []).filter((s) => s.sample_id)}>
          {(s) => <a href={sampleHref(s.sample_id as string)} title={`Open ${s.sample_id}`}>{nameOf(s.sample_id as string)}</a>}
        </For>
        <For each={dagsterRuns(job, nameOf).slice(-1)}>
          {(run) => <a href={dagsterRunUrl(job, run.run_id)} target="_blank" rel="noopener"><i class="external alternate icon" aria-hidden="true" />{run.words}</a>}
        </For>
      </div>
    </li>
  );
  const part = (title: string, list: () => JobView[]): JSX.Element => (
    <Show when={list().length > 0}>
      <div class="side-group">{title}</div>
      <ul class="activity-list"><For each={list()}>{card}</For></ul>
    </Show>
  );
  return (
    <div class="activity" ref={box}>
      <button type="button" class="ui small basic button activity-button" aria-expanded={open()} aria-live="polite"
              classList={{ blue: running().length + waiting().length > 0, red: failed().length > 0 }}
              title="What the app is working on" onClick={() => (open() ? close() : show())}>
        <i class={`${running().length + waiting().length > 0 ? "sync alternate loading" : failed().length > 0 ? "exclamation circle" : news().length > 0 ? "check circle" : "history"} icon`} aria-hidden="true" />
        {words()}
        <Show when={failed().length > 0}><span class="ui mini red label">{failed().length} with a problem</span></Show>
      </button>
      <Show when={open()}>
        <section class="activity-panel" aria-label="What the app is working on">
          <Show when={feed.error()}><div class="ui negative message">The runs could not be read: {feed.error()}</div></Show>
          <Show when={feed.jobs() === undefined && feed.error() === null}><p class="muted">Reading the runs…</p></Show>
          <Show when={running().length + waiting().length === 0 && feed.jobs() !== undefined}>
            <p class="muted">Nothing is running.</p>
          </Show>
          {part("Running now", running)}
          {part("Waiting", () => [...waiting()].reverse())}
          {part(news().length > 0 ? "Ended since you last looked" : "Latest", () => (news().length > 0 ? news() : ended()).slice(0, ENDED_SHOWN))}
        </section>
      </Show>
    </div>
  );
}
