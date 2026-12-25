import { createRoot, createSignal, onCleanup, type Accessor } from "solid-js";
import { finishedJob, listJobs, onJobStarted, type JobSample, type JobView } from "../api/client";

/** The runs of this machine, read once for every part of the page that shows them (the runs tab, the notice over a
 * cohort, a sample's status label): every 3 s while one is active, every 15 s otherwise, so a run started elsewhere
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
  | { state: "failed"; job: JobView; reason: string };

const entryOf = (job: JobView, sampleId: string): JobSample | undefined =>
  (job.samples ?? []).find((s) => (s.sample_id ?? s.requested) === sampleId);
/** The runs going on or waiting that touch any of these samples. */
export const runsOf = (jobs: JobView[] | undefined, sampleIds: string[]): JobView[] =>
  (jobs ?? []).filter((job) => !finishedJob(job) && (job.samples ?? []).some((s) => sampleIds.includes(s.sample_id ?? s.requested)));
const WAITING = ["queued", "preparing", "running"];

/** The latest word on a sample's file, from the runs newest first; null when no run says anything about it (it was read,
 * or nothing has tried). Reading is a run of its own after an upload, and the first step of an analysis of a file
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
    if (entry.status === "canceled" || job.status === "canceled") return null;
    return { state: "failed", job, reason: entry.error ?? job.error ?? "no reason was given" };
  }
  return null;
}

const runs = (n: number) => `${n} ${n === 1 ? "run" : "runs"}`;

/** Where the reading of one file stands, in a few words; null when it is read and nothing is wrong. */
export function readingWords(reading: Reading | null, isRead: boolean): string | null {
  if (reading?.state === "reading") return "Normalizing now";
  if (reading?.state === "queued") return reading.ahead > 0 ? `Waiting its turn, ${runs(reading.ahead)} first` : "Waiting its turn";
  if (reading?.state === "failed") return `Could not be normalized: ${reading.reason}`;
  return isRead ? null : "Not normalized yet";
}

/** What *Normalize* does, in the New analysis menu of a sample or a cohort, for *waiting* files nothing has read of *all*. */
export const normalizeWords = (waiting: number, all: number): string => {
  const what = "The step before every analysis: the file is read, filtered by quality and brought to GRCh38. It runs by itself after an upload.";
  if (waiting === 0) return `${what} Done${all > 1 ? " for everyone" : ""}: this does it again from the start.`;
  return waiting < all ? `${what} This does it for the ${waiting} of ${all} not normalized yet.` : what;
};
