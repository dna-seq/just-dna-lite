import { createRoot, createSignal, onCleanup, type Accessor } from "solid-js";
import { finishedJob, listJobs, onJobStarted, type JobSample, type JobView } from "../api/client";

/** The runs of this machine, read once for every part of the page that shows them (the runs tab, the
 * table of samples, a sample's status label): every 3 s while one is active, every 15 s otherwise, so a run started elsewhere
 * (the MCP, another window) still shows, and at once when this page starts one. Read only while something shows it. */
export interface JobsFeed {
  /** Undefined until the first answer. */
  jobs: Accessor<JobView[] | undefined>;
  error: Accessor<string | null>;
  loading: Accessor<boolean>;
  now: Accessor<number>;
  refetch: () => Promise<void>;
}

const TICK_MS = 3000;
const IDLE_TICKS = 5;

const feed = createRoot(() => {
  const [jobs, setJobs] = createSignal<JobView[] | undefined>();
  const [error, setError] = createSignal<string | null>(null);
  const [loading, setLoading] = createSignal(false);
  const [now, setNow] = createSignal(Date.now());
  let again = false;
  const refetch = async (): Promise<void> => {
    if (loading()) { again = true; return; }    // never two reads at once; one asked for meanwhile follows
    setLoading(true);
    try {
      setJobs(await listJobs());
      setError(null);
    } catch (problem) {
      setError(String((problem as Error).message));
    } finally {
      setLoading(false);
    }
    if (again) { again = false; await refetch(); }
  };
  return { jobs, error, loading, now, setNow, refetch };
});

let readers = 0;
let stop: (() => void) | null = null;

function start(): () => void {
  let ticks = 0;
  const timer = setInterval(() => {
    feed.setNow(Date.now());
    ticks += 1;
    if ((feed.jobs() ?? []).some((job) => !finishedJob(job)) || ticks % IDLE_TICKS === 0) void feed.refetch();
  }, TICK_MS);
  const stopListening = onJobStarted(() => void feed.refetch());
  void feed.refetch();
  return () => { clearInterval(timer); stopListening(); };
}

/** The shared runs, for the life of the component that asks. */
export function useJobs(): JobsFeed {
  readers += 1;
  stop ??= start();
  onCleanup(() => {
    readers -= 1;
    if (readers === 0) { stop?.(); stop = null; }
  });
  return feed;
}

/** Where the reading of a sample's file stands. `queued` counts what goes first: other runs, and people of the same run. */
export type Reading =
  | { state: "reading"; job: JobView }
  | { state: "queued"; job: JobView; ahead: number }
  | { state: "failed"; job: JobView; reason: string }
  | { state: "paused" };

/** Normalizing goes on, waits its turn, or neither. */
export const underWay = (reading: Reading | null): boolean => reading?.state === "reading" || reading?.state === "queued";

const entryOf = (job: JobView, sampleId: string): JobSample | undefined =>
  (job.samples ?? []).find((s) => (s.sample_id ?? s.requested) === sampleId);
/** The runs going on or waiting that touch any of these samples. */
export const runsOf = (jobs: JobView[] | undefined, sampleIds: string[]): JobView[] =>
  (jobs ?? []).filter((job) => !finishedJob(job) && (job.samples ?? []).some((s) => sampleIds.includes(s.sample_id ?? s.requested)));
const WAITING = ["queued", "preparing", "running"];

/** The latest word on a sample's file, from the runs newest first; null when no run says anything about it (it was read,
 * or nothing has tried). Paused is a normalization that was stopped: it starts again from the beginning. Reading is a run of its own after an upload, and the first step of an analysis of a file
 * nothing has read yet. */
export function readingOf(jobs: JobView[] | undefined, sampleId: string, isRead: boolean): Reading | null {
  for (const job of jobs ?? []) {
    const entry = entryOf(job, sampleId);
    if (entry === undefined || job.kind === "download") continue;
    if (!finishedJob(job)) {
      if (job.kind !== "normalize" && isRead) continue;
      if (entry.status === "succeeded") return null;
      if (entry.status === "failed") return { state: "failed", job, reason: entry.error ?? "no reason was given" };
      if (job.status === "running" && entry.status !== "queued") return { state: "reading", job };
      const before = (job.samples ?? []).slice(0, (job.samples ?? []).indexOf(entry)).filter((s) => WAITING.includes(s.status)).length;
      return { state: "queued", job, ahead: (job.queued_behind?.length ?? 0) + before };
    }
    if (entry.status === "succeeded") return null;
    if (job.kind !== "normalize") continue;
    if (entry.status === "canceled" || job.status === "canceled") return isRead ? null : { state: "paused" };
    return { state: "failed", job, reason: entry.error ?? job.error ?? "no reason was given" };
  }
  return null;
}

const runs = (n: number) => `${n} ${n === 1 ? "run" : "runs"}`;

/** Whether a reading stopped only for want of the human conversion data, by the command its refusal names
 * (`normalization.waits_for_conversion_data`); the notice on top of the page offers it. */
export const wantsConversionData = (reason: string | null | undefined): boolean =>
  /uv run pipelines prepare-liftover(?! --species)/.test(reason ?? "");
export const waitsForConversionData = (reading: Reading | null): boolean =>
  reading?.state === "failed" && wantsConversionData(reading.reason);

/** Where the reading of one file stands, in a few words; null when it is read and nothing is wrong. */
export function readingWords(reading: Reading | null, isRead: boolean): string | null {
  if (reading?.state === "reading") return "Normalizing now";
  if (reading?.state === "queued") return reading.ahead > 0 ? `Waiting its turn, ${runs(reading.ahead)} first` : "Waiting its turn";
  if (waitsForConversionData(reading)) return "Waits for the conversion data, offered at the top of the page";
  if (reading?.state === "failed") return `Could not be normalized: ${reading.reason}`;
  if (reading?.state === "paused") return "Normalization paused";
  return isRead ? null : "Not normalized yet";
}
