import { finishedJob, type JobSample, type JobView, type StepStats } from "../api/client";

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
  conversion_data: { words: "Download of the conversion data", icon: "download" },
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

/** What a Dagster step does, by its asset: while it goes, and once it is done. */
const STEP: Record<string, [string, string]> = {
  user_vcf_normalized: ["normalizing the file", "normalizing"],
  user_hf_module_annotations: ["matching the modules", "matching the modules"],
  user_ancestry: ["reading the ancestry", "ancestry"],
  user_annotated_vcf_duckdb: ["adding Ensembl's columns", "Ensembl"],
  user_longevity_report: ["writing the report", "writing the report"],
};

/** The steps after the modules, whose count stays at its end while they run. */
const MODULES_READ = new Set(["user_ancestry", "user_longevity_report"]);

const runs = (n: number) => (n === 1 ? "1 run" : `${n} runs`);

/** The sample a job works on now; undefined when it works on all of them together. */
function current(job: JobView): JobSample | undefined {
  const samples = job.samples ?? [];
  const going = samples.filter((s) => s.status === "running" || s.status === "preparing");
  // A comparison names everyone as running; the one it annotates first is the one whose run says how far it has come.
  return going.length === 1 ? going[0] : going.find((s) => s.progress);
}

/** How far the going run has come, as a share for its bar; null where its steps count nothing. */
export function shareDone(job: JobView): number | null {
  if (job.status !== "running") return null;
  const now = current(job);
  if (!now?.progress || now.progress.total === 0) return null;
  return MODULES_READ.has(now.step_running ?? "") ? 1 : now.progress.done / now.progress.total;
}

function progressWords(now: JobSample): string | null {
  const step = now.status === "preparing" ? STEP.user_vcf_normalized[0] : STEP[now.step_running ?? ""]?.[0];
  if (MODULES_READ.has(now.step_running ?? "")) {
    return now.progress?.unit === "modules" ? `${now.progress.total} modules read, ${step}` : step ?? null;
  }
  if (!now.progress) return step ?? null;
  const { done, total, unit, doing } = now.progress;
  if (unit === "steps") return doing?.toLowerCase() ?? step ?? null;
  return `${done} of ${total} ${unit}${doing ? `, now ${doing}` : ""}`;
}

/** What an unfinished run is doing now, in a sentence without its end point; null once it has ended. */
export function doing(job: JobView, label: (sampleId: string) => string): string | null {
  if (finishedJob(job)) return null;
  if (job.status === "queued") {
    const before = job.queued_behind?.length ?? 0;
    return before > 0 ? `Waits for ${runs(before)} before it` : "Starting";
  }
  const now = current(job);
  const words = now ? progressWords(now) : null;
  if (job.step) return words ? `${job.step}: ${words}` : job.step;
  const samples = job.samples ?? [];
  if (now === undefined) return samples.length > 1 ? `Working on ${samples.length} samples together` : "Working";
  const place = samples.length > 1 ? ` (${samples.indexOf(now) + 1} of ${samples.length})` : "";
  return [`${label(now.sample_id ?? now.requested)}${place}`, words].filter(Boolean).join(": ");
}

const seconds = (s: number): string => (s < 60 ? `${Math.max(1, Math.round(s))} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);

/** What Dagster recorded of finished steps: each one's time where there are several, and the most memory held. */
function stepWords(steps: StepStats[], always: boolean): string[] {
  const known = steps.filter((s) => STEP[s.name]);
  const times = known.length > 1 ? [known.map((s) => `${STEP[s.name][1]} ${seconds(s.seconds)}`).join(", ")]
    : always && steps.length > 0 ? [seconds(steps.reduce((sum, s) => sum + s.seconds, 0))] : [];
  const peak = Math.max(0, ...steps.map((s) => s.peak_memory_mb ?? 0));
  return [...times, ...(peak > 0 ? [`at most ${(peak / 1024).toFixed(1)} GB of memory`] : [])];
}

/** What a run has done so far, a line per finished person and one for the job's own run, so that nobody has to open
 * Dagster for it (Anton, 2026-12-26). `title` gives the reason for each module left out. */
export function doneSoFar(job: JobView, label: (sampleId: string) => string,
                          moduleTitle: (name: string) => string): { who: string; words: string; title?: string }[] {
  const samples = job.samples ?? [];
  const people = samples.flatMap((s) => {
    if ((s.steps ?? []).length === 0) return [];
    const left = Object.entries({ ...s.skipped_modules, ...s.failed_modules });
    const count = (n: number) => n.toLocaleString("en-US");
    const words = [
      ...(s.modules_asked ? [`${s.modules_read} of ${s.modules_asked} modules read`] : []),
      ...(left.length > 0 ? [`not read: ${left.map(([name]) => moduleTitle(name)).join(", ")}`] : []),
      ...(s.variants_annotated != null ? [`${count(s.variants_annotated)} variants matched${s.variants_restored ? ` and ${count(s.variants_restored)} inferred` : ""}`] : []),
      ...stepWords(s.steps ?? [], samples.length > 1),
    ];
    return words.length > 0 ? [{ who: label(s.sample_id ?? s.requested), words: words.join(" · "), title: left.map(([name, why]) => `${moduleTitle(name)}: ${why}`).join("\n") || undefined }] : [];
  });
  const own = stepWords(job.steps ?? [], people.length > 0);
  return own.length > 0 ? [...people, { who: job.kind === "comparison" ? "The report" : "Everyone", words: own.join(" · ") }] : people;
}

/** "12 s", "3 min 4 s". */
export function lasted(from: string, to: number): string {
  const seconds = Math.max(0, Math.round((to - Date.parse(from)) / 1000));
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
