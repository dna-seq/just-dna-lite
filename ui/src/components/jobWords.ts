import { finishedJob, type JobView } from "../api/client";

/** What each kind of run is called, wherever runs are shown. */
export const KIND: Record<string, { words: string; icon: string }> = {
  normalize: { words: "Normalization", icon: "file import" },
  annotation: { words: "Annotation", icon: "tasks" },
  comparison: { words: "Comparison report", icon: "columns" },
  prs: { words: "Polygenic scores", icon: "chart bar" },
  download: { words: "Download of public genomes", icon: "download" },
  vcf_export: { words: "Export to VCF", icon: "file export" },
  prediction: { words: "Prediction", icon: "microchip" },
  ancestry: { words: "Ancestry", icon: "globe" },
  kinship: { words: "Relatedness", icon: "sitemap" },
  module_build: { words: "Module build", icon: "cubes" },
};
export const kindOf = (job: JobView) => KIND[job.kind] ?? { words: job.kind, icon: "cog" };

/** A run a job makes for all its people at once, in words; the other kinds make one per sample, linked by its name. */
const JOB_RUN: Record<string, string> = { comparison: "Comparison in Dagster", kinship: "Relatedness in Dagster" };

/** A job's Dagster runs: each sample's, then the job's own. A run is linked by its own page, never by Dagster's front
 * page, which says nothing about this job. */
export const dagsterRuns = (job: JobView, label: (sampleId: string) => string): { run_id: string; words: string }[] => [
  ...(job.samples ?? []).flatMap((s) => (s.run_id
    ? [{ run_id: s.run_id, words: `${label(s.sample_id ?? s.requested)} in Dagster` }] : [])),
  ...(job.run_id ? [{ run_id: job.run_id, words: JOB_RUN[job.kind] ?? "This run in Dagster" }] : []),
];

/** The steps of an annotation run, by the Dagster asset that is going on. */
const STEP: Record<string, string> = {
  user_vcf_normalized: "normalizing the file",
  user_hf_module_annotations: "matching the modules",
  user_longevity_report: "writing the report",
};

const runs = (n: number) => (n === 1 ? "1 run" : `${n} runs`);

/** What an unfinished run is doing now, in a sentence without its end point; null once it has ended. */
export function doing(job: JobView, label: (sampleId: string) => string): string | null {
  if (finishedJob(job)) return null;
  if (job.status === "queued") {
    const before = job.queued_behind?.length ?? 0;
    return before > 0 ? `Waits for ${runs(before)} before it` : "Starting";
  }
  if (job.step) return job.step;
  const samples = job.samples ?? [];
  const going = samples.filter((s) => s.status === "running" || s.status === "preparing");
  if (going.length !== 1) return samples.length > 1 ? `Working on ${samples.length} samples together` : "Working";
  const [now] = going;
  const step = (now.status === "preparing" ? "normalizing the file" : STEP[now.step_running ?? ""]) ?? null;
  if (now.progress?.doing) return `${label(now.sample_id ?? now.requested)}: ${now.progress.doing.toLowerCase()}`;
  const share = now.progress ? `${now.progress.done} of ${now.progress.total} ${now.progress.unit}` : null;
  const place = samples.length > 1 ? `${samples.indexOf(now) + 1} of ${samples.length}` : null;
  return [`${label(now.sample_id ?? now.requested)}${place ? ` (${place})` : ""}`, step, share].filter(Boolean).join(": ");
}

/** "12 s", "3 min 4 s". */
export function lasted(from: string, to: number): string {
  const seconds = Math.max(0, Math.round((to - Date.parse(from)) / 1000));
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
