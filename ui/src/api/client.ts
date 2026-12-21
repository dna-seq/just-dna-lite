// The part of the just-dna-lite API this UI reads. The types follow the API's OpenAPI schema
// (`/openapi.json`: SampleInfo, PublicSample, SampleListing, ReportFile, ApiStatus, Cohort, CohortList,
// ComparisonFile, JobView) and are written by hand; a generated client replaces this file when it grows.

export interface SampleInfo {
  sample_id: string;
  user: string;
  sample: string;
  vcf_size_mb: number | null;
  normalized: boolean;
  label: string | null;
  aliases: string[];
  license: string | null;
  reference_genome: string;
  sex: string | null;
  annotated_modules: string[];
  reports: number;
}

export interface PublicSample {
  alias: string;
  label: string;
  zenodo_url: string;
  filename: string;
  license: string;
  reference_genome: string;
  sex: string | null;
}

export interface SampleListing {
  samples: SampleInfo[];
  public_not_downloaded: PublicSample[];
}

export interface ReportFile {
  name: string;
  size_bytes: number;
  modified_at: string;
  url: string;
}

export interface ApiStatus {
  just_dna_lite_version: string | null;
  modules_discovered: number;
  samples: number;
  immutable_mode: boolean;
}

/** A refusal or failure of the API, with the reason it gave. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export interface Cohort {
  cohort_id: string;
  name: string;
  members: string[];
  created_at: string;
  updated_at: string;
}

export interface CohortList {
  cohorts: Cohort[];
  updated_at: string | null;
}

export interface ComparisonFile {
  name: string;
  size_bytes: number;
  modified_at: string;
  url: string;
  labels: string[];
  samples: string[];
  modules: string[];
  not_compared: string[];
  versions_differ: Record<string, Record<string, (string | null)[]>>;
}

export interface JobView {
  job_id: string;
  kind: string;
  status: string;
  error: string | null;
  output_path: string | null;
}

/** The job states after which a job changes no more (`jobs.ACTIVE` is the other two). */
export const finishedJob = (job: JobView): boolean => job.status !== "queued" && job.status !== "running";

async function request<T>(path: string, init?: { method: string; body?: unknown }): Promise<T> {
  const response = await fetch(path, {
    method: init?.method ?? "GET",
    headers: init?.body === undefined ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
    body: init?.body === undefined ? undefined : JSON.stringify(init.body),
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail =
      typeof body === "object" && body !== null && "detail" in body && typeof body.detail === "string"
        ? body.detail
        : response.statusText;
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

const get = <T>(path: string): Promise<T> => request<T>(path);

export const getStatus = (): Promise<ApiStatus> => get("/api/status");

export const listSamples = (): Promise<SampleListing> => get("/api/samples");

export const listReports = (sample: SampleInfo): Promise<ReportFile[]> =>
  get(`/api/samples/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}/reports`);

/** Where a report opens: the API route, with each part of the path encoded. */
export const reportUrl = (sample: SampleInfo, report: ReportFile): string =>
  `/api/reports/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}/${encodeURIComponent(report.name)}`;

const userPath = (user: string): string => `/api/users/${encodeURIComponent(user)}`;

/** The user's cohorts, newest first. */
export const listCohorts = (user: string): Promise<CohortList> => get(`${userPath(user)}/cohorts`);

const cohortPath = (user: string, id: string): string => `${userPath(user)}/cohorts/${encodeURIComponent(id)}`;

/** A new cohort, first in the list. */
export const createCohort = (user: string, name: string, members: string[]): Promise<Cohort> =>
  request(`${userPath(user)}/cohorts`, { method: "POST", body: { name, members } });

/** Rename a cohort or set its members (adding or removing one is sending the list it becomes). */
export const changeCohort = (user: string, id: string, change: { name?: string; members?: string[] }): Promise<Cohort> =>
  request(cohortPath(user, id), { method: "PATCH", body: change });

/** Remove a cohort; the comparisons written for it stay. */
export async function deleteCohort(user: string, id: string): Promise<void> {
  const response = await fetch(cohortPath(user, id), { method: "DELETE" });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail =
      typeof body === "object" && body !== null && "detail" in body && typeof body.detail === "string"
        ? body.detail
        : response.statusText;
    throw new ApiError(response.status, detail);
  }
}

export const listComparisons = (user: string): Promise<ComparisonFile[]> => get(`${userPath(user)}/comparisons`);

/** Start comparing the samples in one report; answers at once with the job. */
export const startComparison = (user: string, samples: string[], allowMismatch: boolean): Promise<JobView> =>
  request(`${userPath(user)}/comparisons`, { method: "POST", body: { samples, allow_mismatch: allowMismatch } });

/** Where a comparison written by a job opens: the API route for the file the job names. */
export const comparisonUrl = (user: string, outputPath: string): string =>
  `${userPath(user)}/comparisons/${encodeURIComponent(outputPath.split(/[\\/]/).pop() ?? "")}`;

/** Follow a job's event stream: `onJob` for each change, `onEnd` with the last state once it has finished. */
export function followJob(jobId: string, onJob: (job: JobView) => void, onEnd: (job: JobView | null) => void): () => void {
  const source = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`);
  let last: JobView | null = null;
  source.addEventListener("job", (event) => {
    last = JSON.parse((event as MessageEvent<string>).data) as JobView;
    onJob(last);
  });
  const finish = () => {
    source.close();
    onEnd(last);
  };
  source.addEventListener("end", finish);
  source.addEventListener("error", finish);
  return () => source.close();
}
