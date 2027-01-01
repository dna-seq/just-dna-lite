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
  /** The build the normalized file is on (null before it is read); absent from a server that does not say. */
  analysed_build?: string | null;
  /** The build a lifted file came from (GRCh37), else null. */
  lifted_from?: string | null;
  /** The build the file or the sample form declares. */
  declared_build?: string | null;
  species?: string | null;
  /** The species' id in `GET /api/species`; null when the text names no known species. */
  species_id?: string | null;
  /** `recognised`, `not_given` (read as human), `other` (the form's own "Other") or `unrecognised`. */
  species_status?: "recognised" | "not_given" | "other" | "unrecognised";
  /** What the app can do for this sample's species; absent from a server that does not say. */
  capabilities?: SpeciesCapabilities;
  /** The family role and family its details give (the relatedness contract); absent or "" when not given. */
  family_role?: string | null;
  family_id?: string | null;
}

export interface SpeciesCapabilities {
  annotation_modules: boolean;
  prs: boolean;
  ancestry: boolean;
  restoration: boolean;
  predictions: boolean;
  liftover: boolean;
}

/** One species the app knows (`GET /api/species`). */
export interface Species {
  id: string;
  common_name: string;
  scientific_name: string;
  taxon_id: number;
  assemblies: string[];
  capabilities: SpeciesCapabilities;
}

/** Whether the app can do `what` for the sample's species; a server that does not say is read as yes. */
export const canDo = (sample: SampleInfo, what: keyof SpeciesCapabilities): boolean => sample.capabilities?.[what] ?? true;

/** Why nothing can be analysed for a sample whose species is "Other" or not one the app knows; null otherwise. */
export function speciesProblem(sample: SampleInfo): string | null {
  if (sample.species_status === "other") {
    return 'The species of this genome is given as "Other". No analysis exists for other species yet: everything here is for human.';
  }
  if (sample.species_status === "unrecognised") {
    return `The species of this genome is given as "${sample.species ?? ""}", which is not a species the app knows, so nothing can be matched to it. Set the species in the sample's details (Sample editor).`;
  }
  return null;
}

/** The build a sample is on, as a person reads it: the one it was analysed on, saying when it was lifted, else the
 * one it declares, marked as not read yet. */
export function buildText(sample: SampleInfo): string {
  const analysed = sample.analysed_build;
  if (analysed) return sample.lifted_from ? `${analysed}, lifted from ${sample.lifted_from}` : analysed;
  const declared = sample.declared_build ?? sample.reference_genome;
  if (sample.analysed_build === null && declared) return `${declared} (declared, not read yet)`;
  return declared;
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

/** One named group of samples (`just_dna_lite.api.cohorts.Cohort`). */
export interface Cohort {
  cohort_id: string;
  name: string;
  members: string[];
  description: string;
  created_at: string;
  updated_at: string;
  /** Members that are public genomes not on this machine yet (set when served); `startDownloads` fetches them. */
  not_downloaded: string[];
  /** Members that are neither a sample here nor a public genome to download (a sample since deleted). */
  missing: string[];
}

/** An annotation module this installation discovers (`catalog.ModuleSummary`, the part the UI reads). */
export interface ModuleSummary {
  name: string;
  title: string | null;
  /** Its icon by Fomantic's name, and its colour, as the report draws them (`module_icons.chosen_icon`). */
  icon?: string | null;
  color?: string | null;
  /** The family that leads the module (`weights`, `pharm_variants`, ...): a comparison merges `weights` modules only. */
  lead_table: string;
  version: string | null;
  /** Added on this machine from an upload (or the MCP), so it may be removed here; a store module is not. */
  trial_install?: boolean;
  /** The species the module is for (an id of `GET /api/species`, empty when unknown) and the reference genome of its positions. */
  species?: string;
  assembly?: string;
}

/** One public genome of an example cohort, as it stands for the user (`examples.ExampleMember`). */
export interface ExampleMember {
  label: string;
  license: string;
  sample_id: string;
  on_this_machine: boolean;
}

/** An example cohort from `modules.yaml` `example_cohorts` (`examples.ExampleCohortView`). */
export interface ExampleCohort {
  example_id: string;
  name: string;
  description: string;
  members: ExampleMember[];
  all_on_this_machine: boolean;
}

export interface CohortList {
  cohorts: Cohort[];
  updated_at: string | null;
}

/** What a PATCH changes: each field given replaces the cohort's, the rest stay. */
export interface CohortChange {
  name?: string;
  members?: string[];
  description?: string;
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
  /** The modules each person's report showed apart (Drug Response), from the comparison's own manifest; absent or
   * null for a file written before the manifest kept them, or a server that does not pass them yet. */
  per_person?: string[] | null;
}

/** One sample's part of a job; `error` may be set on a succeeded entry (a PRS job names the ids it could not score). */
/** How far a sample's work has come: a scoring's ids settled out of those asked, a normalization's steps (`doing` says which). */
export interface JobProgress { done: number; total: number; unit: string; doing?: string | null }

export interface JobSample {
  sample_id: string | null;
  requested: string;
  status: string;
  error: string | null;
  /** What the job did for this sample beyond what was asked: a comparison that annotated it again first says so. */
  note?: string | null;
  /** This sample's Dagster run, set as it starts: an annotation, scores, ancestry, an export or a prediction, or the
   * annotation a comparison made again first. A sample whose work never started has none. */
  run_id?: string | null;
  /** The Dagster step going on, of a sample whose run is. */
  step_running?: string | null;
  progress?: JobProgress | null;
  /** When the work on this sample began. */
  started_at?: string | null;
  /** What Dagster recorded of its run's finished steps. */
  steps?: StepStats[];
  /** An annotation's result, once it ended. */
  modules_read?: number | null;
  modules_asked?: number | null;
  variants_annotated?: number | null;
  variants_restored?: number | null;
  skipped_modules?: Record<string, string>;
  failed_modules?: Record<string, string>;
}

/** One finished Dagster step: its asset, its time and the most memory it held. */
export interface StepStats {
  name: string;
  seconds: number;
  peak_memory_mb: number | null;
}

export interface JobView {
  job_id: string;
  kind: string;
  status: string;
  error: string | null;
  output_path: string | null;
  samples?: JobSample[];
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
  /** The finished steps of the job's own run (a comparison, relatedness). */
  steps?: StepStats[];
  /** The modules an annotation job runs; empty for the other kinds. */
  modules?: string[];
  /** What the worker is doing now, where the samples' own states do not say it (a comparison's steps). */
  step?: string | null;
  /** While the job waits its turn: its place in the queue (1 is next) and the jobs that go first. */
  queue_position?: number | null;
  queued_behind?: string[];
  /** The last lines of the worker's log. */
  log_tail?: string[];
  /** Dagster's address on this machine; a run is `${dagster_ui}/runs/${run_id}`. */
  dagster_ui?: string;
  /** The Dagster run of a job that is one run for everything it does (a comparison, relatedness, a module build); set
   * as that run starts. */
  run_id?: string | null;
}

/** A run's own page in Dagster, never Dagster's front page, which says nothing about this job. */
export const dagsterRunUrl = (job: JobView, runId: string): string => `${job.dagster_ui}/runs/${runId}`;

/** A trait of the PGS Catalog with the scores under it (`GET /api/prs/traits`), grouped as the old trait table is. */
export interface PrsTrait {
  trait: string;
  also_known_as: string;
  pgs_ids: string[];
  n_scores: number;
  n_with_percentile: number;
}

export type TraitGrouping = "concept" | "ontology" | "reported";

/** A list's order: a column, ascending or descending; none is the server's own order. */
export interface ListSort { field: string; dir: "asc" | "desc" }
const sortQuery = (sort?: ListSort): Record<string, string> => (sort ? { sort: sort.field, descending: String(sort.dir === "desc") } : {});

export const searchPrsTraits = (query: string, groupBy: TraitGrouping, limit: number, offset: number, sort?: ListSort, filters?: string[]): Promise<{ total: number; traits: PrsTrait[] }> =>
  get(`/api/prs/traits?${filtered({ query, group_by: groupBy, limit: String(limit), offset: String(offset), ...sortQuery(sort) }, filters)}`);

/** One person's summary of a trait's scores (`.../prs/summary`), the old report's cards. */
export interface PrsPersonSummary {
  /** How much of the differences between people of this person's reference group comes from common DNA variants. */
  heritability: { low: number; high: number; group: string; trait: string; sources: string[]; uncertain: boolean } | null;
  member: string;
  label: string;
  ancestry: string | null;
  n_models: number;
  n_counted: number;
  median_percentile: number | null;
  spread: number | null;
  most_reliable: string | null;
  most_reliable_percentile: number | null;
  absolute_risk: string | null;
  /** What the absolute risk counts, of whom and where, or why none is shown. */
  absolute_risk_basis?: string;
  signal: string | null;
  consistency: string | null;
  /** Models listed but left out of the median, each with why. */
  not_counted: { pgs_id: string; reason: string }[];
  /** What a higher median means; empty while no model's direction is reviewed. */
  axis: string;
  /** Counted models that point the other way: their percentiles are turned round. */
  turned: string[];
}

export const getPrsSummary = (base: string, pgsIds: string[], reading?: PrsReading, models: PrsModels = "high_moderate"): Promise<{ pgs_ids: string[]; people: PrsPersonSummary[] }> =>
  get(`${base}/prs/summary?${new URLSearchParams({ pgs_ids: pgsIds.join(","), models, ...readingQuery(reading) })}`);

/** How scores are read (the API's `ScoreBasis`): against each person's own reference group or one chosen for everyone,
 * and whether only the positions the file lists count. */
export interface PrsReading { against: string; asRead: boolean }

/** Which score models a trait's summary counts. */
export type PrsModels = "high_quality" | "high_moderate" | "usable" | "all";

const readingQuery = (reading?: PrsReading): Record<string, string> => ({
  ...(reading?.against ? { against: reading.against } : {}),
  ...(reading?.asRead ? { as_read: "true" } : {}),
});

/** A path with the reading in its query, nothing added for the default one. */
const read = (path: string, reading?: PrsReading): string => {
  const query = new URLSearchParams(readingQuery(reading)).toString();
  return query ? `${path}?${query}` : path;
};

const scoringBody = (pgsIds: string[], reading?: PrsReading) =>
  ({ pgs_ids: pgsIds, basis: { against: reading?.against || null, as_read: reading?.asRead ?? false } });

/** A module store this installation knows (`GET /api/store/stores`). */
export interface ModuleStore {
  key: string;
  url: string;
  label: string;
  default: boolean;
}

/** One module of a store, with what is installed here (`GET /api/store/modules`). */
export interface StoreModule {
  namespace: string;
  name: string;
  title: string | null;
  description: string | null;
  icon: string | null;
  color: string | null;
  logo_url: string | null;
  latest_version: string | null;
  /** The version installed on this machine, null when it is not installed. */
  installed_version: string | null;
  is_default: boolean;
  local_key: string;
  /** When the module was first released in the store and last updated there; absent from a server that does not say. */
  first_released?: string | null;
  last_updated?: string | null;
  license?: string | null;
  owner?: string | null;
  species?: string;
  assembly?: string;
  /** The store's newest version when an install here passed it over because this app cannot read it (#68). */
  newer_needs_newer_app?: string | null;
  variant_count?: number | null;
  gene_count?: number | null;
  downloads?: number | null;
}

export interface StorePage {
  store: string;
  url: string;
  total: number;
  page: number;
  per_page: number;
  items: StoreModule[];
  /** Modules of this page left out by the species or the reference genome chosen. */
  filtered_out?: number;
}

export const listStores = (): Promise<ModuleStore[]> => get("/api/store/stores");

/** The store's own listings and orders, as the Catalog words them. Without a listing the store hides its test namespaces. */
export const STORE_GROUPS = [["", "All modules"], ["featured", "Featured"], ["curated", "Curated"], ["popular", "Popular"], ["new", "New"], ["test", "Test and sandbox"]] as const;
export const STORE_SORTS = [["name", "Name"], ["downloads", "Most downloaded"], ["recent", "Recently updated"], ["popular", "Most popular"]] as const;

export interface StoreChoice { assembly?: string; group?: string; namespace?: string; sort?: string }

export const listStoreModules = (store: string | null, query: string, page: number, perPage = 50, species: string | null = null, choice: StoreChoice = {}): Promise<StorePage> =>
  get(`/api/store/modules?${new URLSearchParams({
    ...(store ? { store } : {}), ...(species ? { species } : {}), ...(choice.assembly ? { assembly: choice.assembly } : {}), ...(choice.group ? { group: choice.group } : {}),
    ...(choice.namespace ? { namespace: choice.namespace } : {}), ...(choice.sort ? { sort: choice.sort } : {}),
    q: query, page: String(page), per_page: String(perPage),
  })}`);

export const listSpecies = (): Promise<Species[]> => get("/api/species");

/** The saved local model settings (`just_dna_lite.api.local_model`). The API key is never sent back. */
export interface LocalModelSettings {
  available: boolean;
  base_url: string;
  model: string;
  api_key_set: boolean;
  configured: boolean;
}

export interface LocalModelForm { base_url: string; model: string; api_key: string | null; clear_api_key?: boolean }

export const getLocalModelSettings = (): Promise<LocalModelSettings> => get("/api/settings/local-model");

/** What a local model would be asked about one saved score result (`getPrsQuestion`); nothing is sent by reading it. */
export const getPrsQuestion = (sample: string, pgsId: string, reading?: PrsReading): Promise<{ question: string }> =>
  get(read(`/api/samples/${sample.split("/").map(encodeURIComponent).join("/")}/prs/${encodeURIComponent(pgsId)}/question`, reading));

/** The variants that move one saved score most, as a file (`top` 0 is all of them). The server takes from some seconds
 * to a minute over it, so it is fetched here, where the wait and a refusal can be shown, and not by a plain link. */
export async function getPrsVariants(sample: string, pgsId: string, top: number, format: "csv" | "parquet", reading: PrsReading | undefined,
                                     signal: AbortSignal): Promise<{ name: string; file: Blob }> {
  const path = `/api/samples/${sample.split("/").map(encodeURIComponent).join("/")}/prs/${encodeURIComponent(pgsId)}/variants`;
  const response = await fetch(`${path}?${new URLSearchParams({ top: String(top), format, ...readingQuery(reading) })}`, { signal });
  if (!response.ok) {
    const detail = ((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
    throw new Error(typeof detail === "string" ? detail : `The server answered ${response.status}`);
  }
  const named = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "")?.[1];
  return { name: named ?? `${pgsId}_variants.${format}`, file: await response.blob() };
}

/** Ask the saved local model, giving its name once it starts and its words as they arrive. */
export async function streamLocalAnswer(
  prompt: string, signal: AbortSignal, onModel: (name: string) => void, onText: (piece: string) => void,
): Promise<void> {
  const response = await fetch("/api/explain-local", {
    method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt }),
  });
  if (!response.ok || response.body === null) {
    // A model that could not start answers in plain text; every other refusal is JSON.
    const text = await response.text();
    let detail = text;
    try { detail = String((JSON.parse(text) as { detail?: unknown }).detail ?? text); } catch { /* plain text */ }
    throw new ApiError(response.status, detail || response.statusText);
  }
  onModel(response.headers.get("X-Local-Model") ?? "");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let part = await reader.read(); !part.done; part = await reader.read()) onText(part.value);
}

export const saveLocalModelSettings = (form: LocalModelForm): Promise<LocalModelSettings> =>
  request("/api/settings/local-model", { method: "PUT", body: form });

/** Ask the server at the form's address which models it has; a null key means the saved one (sent to the saved address only). */
export const testLocalModelConnection = (form: Omit<LocalModelForm, "clear_api_key">): Promise<{ ok: boolean; message: string }> =>
  request("/api/settings/local-model/test", { method: "POST", body: form });

const storeModulePath = (m: { namespace: string; name: string }): string =>
  `/api/store/modules/${encodeURIComponent(m.namespace)}/${encodeURIComponent(m.name)}`;

/** One published version of a store module (`GET .../versions`), newest first. */
export interface StoreVersion { version: string; released: string | null; notes: string | null; installed: boolean }
export const listStoreVersions = (m: { namespace: string; name: string }, store: string | null): Promise<StoreVersion[]> =>
  get(`${storeModulePath(m)}/versions${store ? `?${new URLSearchParams({ store })}` : ""}`);
/** A module of this machine as a zip of its folder. */
export const moduleDownloadUrl = (name: string): string => `/api/modules/${encodeURIComponent(name)}/download`;

/** Install a store module here (its latest version unless one is named). */
/** A default module this installation should have and does not: its start could not reach the store. */
export interface MissingDefault { namespace: string; name: string; title: string; version: string | null }
export const listMissingDefaults = (): Promise<MissingDefault[]> => get("/api/store/missing-defaults");

/** Whether files on GRCh37 and chip files can be read here, and which samples wait for the data that takes. */
export interface ConversionData {
  ready: boolean; waiting: string[]; download_bytes: number; disk_bytes: number; job_id: string | null; problem: string | null;
}
export const getConversionData = (): Promise<ConversionData> => get("/api/conversion-data");
export const downloadConversionData = (): Promise<JobView> => request("/api/conversion-data", { method: "POST" });

export const installStoreModule = (m: { namespace: string; name: string }, store: string | null, version?: string): Promise<{ version: string; local_key: string; passed_over?: string | null; note?: string | null }> =>
  request(`${storeModulePath(m)}/install`, { method: "POST", body: { ...(version ? { version } : {}), ...(store ? { store } : {}) } });

/** Remove a store module from this machine; a default one is recorded so it is not installed again. */
export const removeStoreModule = (m: StoreModule): Promise<{ removed: boolean; declined_default: boolean }> =>
  request(storeModulePath(m), { method: "DELETE" });

/** Start annotating the samples with the modules (`POST /api/annotations`); answers at once with the job. */
export const startAnnotation = (samples: string[], modules: string[], user: string,
                                options: { ensembl?: boolean; pgsIds?: string[]; readFileAgain?: boolean } = {}): Promise<JobView> =>
  request("/api/annotations", { method: "POST", body: { samples, modules, user, ensembl: options.ensembl ?? false, pgs_ids: options.pgsIds ?? [],
                                                        reuse_normalized: !(options.readFileAgain ?? false) } });

/** Stop a queued or running job (`POST /api/jobs/{id}/cancel`); samples already finished keep their results. */
export const cancelJob = (jobId: string): Promise<JobView> => request(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" });

/** Start a finished run again with what it was asked for (`POST /api/jobs/{id}/again`): a new job, every check made again. */
export const runJobAgain = (jobId: string, readFileAgain = false): Promise<JobView> =>
  request(`/api/jobs/${encodeURIComponent(jobId)}/again`, { method: "POST", body: { read_file_again: readFileAgain } });

/** One prediction model, as `GET /api/predictions/models` describes it (the API's ModelCard). */
export interface PredictionModel {
  id: string;
  title: string;
  summary: string;
  author: string;
  licence: string;
  licence_url: string;
  card_url: string;
  research_note: string;
  window: number;
  checkpoint_step: number;
  output_stem: string;
  /** The model's files are on this machine; else the first run fetches them. */
  cached: boolean;
  /** The model outputs a run reads; a score exists only for a head listed here. */
  heads: string[];
  /** Measured CPU time to score one variant with this model. */
  seconds_per_variant: number;
  /** Another model has replaced this one as the default; it still runs. */
  superseded: boolean;
  /** The HuggingFace collection the model belongs to, when it has one. */
  collection_url: string | null;
}

export interface PredictionModels {
  models: PredictionModel[];
  default_model: string;
  default_max_variants: number;
  max_variants_limit: number;
  max_region_bp: number;
}

export const listPredictionModels = (): Promise<PredictionModels> => get("/api/predictions/models");

/** Start a prediction run for one sample (`POST /api/samples/{user}/{sample}/predictions`); answers at once with
 * the job. `region` is sent only for the region set. */
export const startPrediction = (sample: SampleInfo, body: { model_id: string; variant_set: "annotated" | "region";
                                                           region?: string; max_variants: number }): Promise<JobView> =>
  request(`/api/samples/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}/predictions`,
          { method: "POST", body });

/** The latest jobs of this installation, newest first (`GET /api/jobs`, at most 100). */
export const listJobs = (limit = 100): Promise<JobView[]> => get(`/api/jobs?limit=${limit}`);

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
  if (response.status === 204) return undefined as T;
  const answer = (await response.json()) as T;
  // A request that started a job (202 with the job) is told to whoever lists the runs, so a run shows the moment
  // it starts: the runs tab read the list only while it already held an active run, and so never saw a new one.
  if (response.status === 202 && init?.method === "POST") for (const listener of jobStartListeners) listener();
  return answer;
}

const jobStartListeners = new Set<() => void>();

/** Call `listener` each time this page starts a job; returns the function that stops it. */
export function onJobStarted(listener: () => void): () => void {
  jobStartListeners.add(listener);
  return () => jobStartListeners.delete(listener);
}

const get = <T>(path: string): Promise<T> => request<T>(path);

// Asked once per page: the header and the app both read it (the review, 2026-12-22: two calls per page).
let statusOnce: Promise<ApiStatus> | undefined;
export const getStatus = (): Promise<ApiStatus> => (statusOnce ??= get<ApiStatus>("/api/status"));

export const listSamples = (): Promise<SampleListing> => get("/api/samples");

/** `refresh` looks at the disk again: a module built in a job is not seen by the server until it does. */
export const listModules = (species: string | null = null, refresh = false): Promise<ModuleSummary[]> =>
  get(`/api/modules?${new URLSearchParams({ ...(species ? { species } : {}), ...(refresh ? { refresh: "true" } : {}) })}`);

/** What the compiler's check said of a module's source files (`own_modules.SpecFindings`). */
export interface SpecFindings {
  valid: boolean;
  errors: string[];
  warnings: string[];
}

/** What became of an uploaded module: a build job for source files, an install for a built one. */
export interface ModuleUpload {
  kind: "spec" | "compiled";
  module_name: string;
  validation: SpecFindings | null;
  job: JobView | null;
  install: { warnings?: string[] } | null;
}

/** An upload whose source files do not pass the check, with what the check found. */
export class ModuleRefused extends ApiError {
  constructor(message: string, readonly findings: SpecFindings) {
    super(422, message);
  }
}

/** Upload your own module as a zip; a 409 means its name is on this machine (send again with replace). */
export async function uploadModule(file: File, replace: boolean): Promise<ModuleUpload> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch(`/api/modules/uploads?replace=${replace}`, { method: "POST", headers: { Accept: "application/json" }, body });
  const answer = (await response.json().catch(() => null)) as { detail?: string | { message: string; validation: SpecFindings } } | null;
  if (!response.ok) {
    const detail = answer?.detail;
    if (typeof detail === "object" && "validation" in detail) throw new ModuleRefused(detail.message, detail.validation);
    throw new ApiError(response.status, typeof detail === "string" ? detail : response.statusText);
  }
  return answer as unknown as ModuleUpload;
}

/** One module store and the account this machine holds there; the token itself is never served. */
export interface StoreAccount {
  key: string;
  label: string;
  url: string;
  mode: string;
  is_default: boolean;
  token_set: boolean;
  account: string;
  display_name: string;
  namespaces: string[];
}

/** A module on this machine as a publish would send it (`registry.LocalModule`). */
export interface PublishableModule {
  name: string;
  catalog_name: string;
  version: string;
  namespace: string;
  title: string;
  has_spec: boolean;
}

/** What the store says a publish would meet; `files` means its variants were not looked up. */
export interface PublishCheck {
  would_publish: boolean;
  scope: "full" | "files";
  message: string;
  errors: string[];
  warnings: string[];
}

const storeAccountPath = (key: string): string => `/api/registry/stores/${encodeURIComponent(key)}`;
export const listStoreAccounts = (): Promise<{ selected: string; stores: StoreAccount[] }> => get("/api/registry/stores");
export const saveStoreToken = (key: string, token: string): Promise<{ store: StoreAccount; verified: boolean; message: string }> =>
  request(`${storeAccountPath(key)}/token`, { method: "PUT", body: { token } });
export const forgetStoreToken = (key: string): Promise<StoreAccount> => request(`${storeAccountPath(key)}/token`, { method: "DELETE" });
export const listPublishable = (): Promise<PublishableModule[]> => get("/api/registry/local-modules");
export const checkBeforePublishing = (key: string, module: string, namespace: string): Promise<PublishCheck> =>
  request(`${storeAccountPath(key)}/check`, { method: "POST", body: { module, namespace } });
export const publishModule = (key: string, module: string, namespace: string, changelog: string): Promise<{ message: string }> =>
  request(`${storeAccountPath(key)}/publish`, { method: "POST", body: { module, namespace, changelog } });

/** Make an account at a store, or get this machine's earlier one back; signs in. */
export const createStoreAccount = (key: string, display_name: string): Promise<{ store: StoreAccount; message: string }> =>
  request(`${storeAccountPath(key)}/account`, { method: "POST", body: { display_name } });
export const claimNamespace = (key: string, namespace: string): Promise<{ store: StoreAccount; message: string }> =>
  request(`${storeAccountPath(key)}/namespaces`, { method: "POST", body: { namespace } });

/** One version of a module the account published; `withdrawn` is out of the listings, still downloadable by version. */
export interface PublishedVersion {
  version: string;
  withdrawn: boolean;
  notes: string;
  published: string | null;
  downloads: number;
}

const publishedPath = (key: string, namespace: string, module?: string, version?: string): string =>
  [`${storeAccountPath(key)}/published/${encodeURIComponent(namespace)}`, ...(module ? [encodeURIComponent(module), "versions"] : []),
    ...(version ? [encodeURIComponent(version)] : [])].join("/");
export const listPublished = (key: string, namespace: string): Promise<{ name: string; title: string }[]> => get(publishedPath(key, namespace));
export const listPublishedVersions = (key: string, namespace: string, module: string): Promise<PublishedVersion[]> =>
  get(publishedPath(key, namespace, module));
export const changePublishedVersion = (
  key: string, namespace: string, module: string, version: string, change: { withdrawn: boolean } | { notes: string },
): Promise<{ message: string }> => request(publishedPath(key, namespace, module, version), { method: "PATCH", body: change });
export async function replacePublishedLogo(key: string, namespace: string, module: string, version: string, file: File): Promise<{ message: string }> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch(`${publishedPath(key, namespace, module, version)}/logo`, { method: "PUT", headers: { Accept: "application/json" }, body });
  const answer = (await response.json().catch(() => null)) as { detail?: unknown; message?: string } | null;
  if (!response.ok) throw new ApiError(response.status, typeof answer?.detail === "string" ? answer.detail : response.statusText);
  return { message: answer?.message ?? "" };
}

/** Remove a module added on this machine; reports written with it stay. */
export const removeOwnModule = (name: string): Promise<unknown> => request(`/api/modules/${encodeURIComponent(name)}`, { method: "DELETE" });

/** Upload a VCF into a user's folder; a 409 means a sample of that file name is there (send again with replace). */
export async function uploadSample(user: string, file: File, replace: boolean, species = ""): Promise<SampleInfo> {
  const body = new FormData();
  body.append("file", file);
  if (species) body.append("species", species);
  const response = await fetch(`/api/users/${encodeURIComponent(user)}/samples${replace ? "?replace=true" : ""}`, {
    method: "POST",
    headers: { Accept: "application/json" },
    body,
  });
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof answer === "object" && answer !== null && "detail" in answer && typeof answer.detail === "string"
      ? answer.detail : response.statusText;
    throw new ApiError(response.status, detail);
  }
  for (const listener of jobStartListeners) listener();    // the server reads the new file at once, a run of its own
  return answer as SampleInfo;
}

/** Read the samples' files, the step before every analysis: an upload does it by itself, this is for a file that was
 * here before, or to try again. */
export const startReading = (user: string, samples: string[]): Promise<JobView> =>
  request(`${userPath(user)}/readings`, { method: "POST", body: { samples } });

/** Read every file of this folder and its cohorts that nothing has read yet, each in a run of its own; a paused or failed
 * one is left as it is. The runs started, often none. */
export const startWaitingReadings = (user: string): Promise<JobView[]> =>
  request(`${userPath(user)}/readings/waiting`, { method: "POST" });

/** Remove a sample's VCF; its outputs and reports stay. */
export const deleteSample = (sample: SampleInfo): Promise<void> =>
  request(`/api/samples/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}`, { method: "DELETE" });

/** What the sample form holds (`just_dna_lite.api.samples.SampleDetails`); an empty string is a field not given. */
export interface SampleDetails {
  species: string;
  reference_genome: string;
  subject_id: string;
  sex: string;
  /** YYYY-MM-DD, or "" when not given; absent from a server before it. */
  birth_date?: string;
  tissue: string;
  study_name: string;
  notes: string;
  custom_fields: Record<string, string>;
  /** The family fields (the relatedness contract, the lead's 654808963); absent from a server before them. */
  family_id?: string;
  /** One of `GET /api/kinship/vocabulary`'s `family_roles` ids, or "" for not given. */
  family_role?: string;
  family_note?: string;
  /** Sample ids, "user/sample", or "". */
  father?: string;
  mother?: string;
}

const samplePath = (sample: SampleInfo): string =>
  `/api/samples/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}`;

export const getSampleDetails = (sample: SampleInfo): Promise<SampleDetails> => get(`${samplePath(sample)}/details`);

/** Each field given replaces the stored one, the rest stay; the answer is the record as stored. */
export const changeSampleDetails = (sample: SampleInfo, change: Partial<SampleDetails>): Promise<SampleDetails> =>
  request(`${samplePath(sample)}/details`, { method: "PATCH", body: change });

export const listReports = (sample: SampleInfo): Promise<ReportFile[]> =>
  get(`/api/samples/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}/reports`);

/** Where a report opens: the API route, with each part of the path encoded. */
export const reportUrl = (sample: SampleInfo, report: ReportFile): string =>
  `/api/reports/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}/${encodeURIComponent(report.name)}`;

/** The report as a file to keep (`.../download`), as the old app's download button gives it. */
export const reportDownloadUrl = (sample: SampleInfo, report: ReportFile): string => `${reportUrl(sample, report)}/download`;

/** One data file of a sample's runs (`GET /api/samples/{user}/{sample}/outputs`). */
export interface OutputFile {
  name: string;
  kind: string;
  module: string | null;
  folder: string;
  size_bytes: number;
  modified_at: string;
  url: string;
  table_url: string | null;
}

/** A page of a table file (`.../table`, `.../input`'s `table`, `.../input/filtered-out`). */
export interface TablePage {
  /** The table's row count before the filters; a server without filters does not say. */
  unfiltered_total?: number;
  columns: { name: string; dtype: string }[];
  rows: Record<string, unknown>[];
  total: number;
  offset: number;
  limit: number;
  sort: string | null;
  descending: boolean;
}

/** The input VCF as it was read (`GET /api/samples/{user}/{sample}/input`): what the quality filter kept and dropped. */
export interface InputPreview {
  sample_id: string;
  status: string;
  normalization: {
    rows_before_filter: number | null;
    rows_after_filter: number | null;
    rows_removed: number | null;
    kept_depth_unstated?: number | null;
    kept_qual_unstated?: number | null;
  } | null;
  filtered_out_sites: number | null;
  filtered_out_url: string | null;
  table: TablePage | null;
}

export interface TableAsk { offset: number; limit: number; sort: string | null; descending: boolean; filters?: string[] }

/** A query with its filters, each its own `filter=column:op:value` (all must hold). */
const filtered = (params: Record<string, string>, filters: string[] = []): string =>
  new URLSearchParams([...Object.entries(params), ...filters.map((f) => ["filter", f])]).toString();

const tableQuery = (ask: TableAsk): string =>
  filtered({ offset: String(ask.offset), limit: String(ask.limit), ...(ask.sort ? { sort: ask.sort, descending: String(ask.descending) } : {}) }, ask.filters);

const sampleApi = (sample: { user: string; sample: string }): string =>
  `/api/samples/${encodeURIComponent(sample.user)}/${encodeURIComponent(sample.sample)}`;

export const listOutputs = (sample: SampleInfo): Promise<OutputFile[]> => get(`${sampleApi(sample)}/outputs`);

/** A page of any table address the API hands out (`OutputFile.table_url`, `InputPreview.filtered_out_url`). */
export const tablePage = (tableUrl: string, ask: TableAsk): Promise<TablePage> => get(`${tableUrl}?${tableQuery(ask)}`);

export const inputPreview = (sample: SampleInfo, ask: TableAsk): Promise<InputPreview> => get(`${sampleApi(sample)}/input?${tableQuery(ask)}`);

/** Start writing the annotated results as VCF files (one per module, or one combined): answers at once with a job of
 * kind `vcf_export`, to follow like a comparison; 409 while another export of the sample runs. */
export const exportVcf = (sample: SampleInfo, compression: "gz" | "bgz" | "none", combined: boolean): Promise<JobView> =>
  request(`${sampleApi(sample)}/vcf-exports`, { method: "POST", body: { compression, combined } });

const userPath = (user: string): string => `/api/users/${encodeURIComponent(user)}`;

export const listCohorts = (user: string): Promise<CohortList> => get(`${userPath(user)}/cohorts`);

/** A new cohort, put first in the list. */
export const createCohort = (user: string, name: string, members: string[]): Promise<Cohort> =>
  request(`${userPath(user)}/cohorts`, { method: "POST", body: { name, members } });

/** Rename a cohort, set its members or its About text (`description`) (adding or removing a member is sending the list it becomes). */
export const changeCohort = (user: string, cohortId: string, change: CohortChange): Promise<Cohort> =>
  request(`${userPath(user)}/cohorts/${encodeURIComponent(cohortId)}`, { method: "PATCH", body: change });

/** One person's result for one score in a cohort (`cohort_prs.PrsCell`). */
export interface PrsCell {
  percentile: number | null;
  reliable: boolean | null;
  caveat: string;
  match_rate: number | null;
  ancestry: string;
  /** `cohort`, `prs_tab`, or `not_for_species`: the member's species has no polygenic scores, and `reason` says so. */
  source: string;
  reason?: string;
  /** The raw score, its distance from the reference group's mean in standard deviations, and just-prs's quality. */
  score: number | null;
  z_score: number | null;
  quality_label: string;
  /** The percentile on its trait's own axis (turned round for a model that points the other way); null where the
   * trait's middle percentile leaves this result out, `not_counted` saying why. */
  axis_percentile: number | null;
  not_counted: string;
}

/** One score across a cohort's members (`cohort_prs.CohortPrsScore`); a member's result is null when not scored. */
export interface CohortPrsScore {
  pgs_id: string;
  trait: string;
  /** just-prs's curated concept; empty when the score is not curated. */
  concept: string;
  higher_percentile_means: string;
  curation_status: string;
  results: Record<string, PrsCell | null>;
}

/** The scores of one trait, what one distribution chart shows (`cohort_prs.CohortPrsTrait`). */
export interface CohortPrsTrait {
  label: string;
  pgs_ids: string[];
  /** What a higher percentile of the trait means; empty while no model's direction is reviewed. */
  axis: string;
}

export interface CohortPrs {
  members: string[];
  not_ready: Record<string, string>;
  /** Members whose species has no polygenic scores, each with the reason; their cells say the same. */
  not_for_species?: Record<string, string>;
  scores: CohortPrsScore[];
  /** The scores grouped by trait (curated concept, else reported trait), sorted by label. */
  traits: CohortPrsTrait[];
}

/** A Vega-Lite spec, drawn as it comes (just-prs's `plot_trait_scores`). */
export type VegaLiteSpec = Record<string, unknown>;

/** One score of the PGS Catalog as just-prs lists it (`prs_catalog.PrsScoreRow`). */
export interface PrsScoreRow {
  pgs_id: string;
  name: string;
  trait: string;
  trait_efo: string;
  concept: string;
  n_variants: number | null;
  quality_label: string;
  curation_status: string;
  higher_percentile_means: string;
  /** False: scoring gives only a match rate, no population percentile (PGS000018 today). */
  percentile_available: boolean;
}

export interface PrsScorePage {
  total: number;
  scores: PrsScoreRow[];
}

/** Search the score catalog the way the current app's trait search does (names, trait, EFO, concept labels, aliases). */
export const searchPrsScores = (query: string, limit: number, offset: number, sort?: ListSort, filters?: string[]): Promise<PrsScorePage> =>
  get(`/api/prs/scores?${filtered({ query, limit: String(limit), offset: String(offset), ...sortQuery(sort) }, filters)}`);

/** The polygenic scores computed for a cohort's members, read only (computing nothing). */
export const getCohortPrs = (user: string, cohortId: string, reading?: PrsReading): Promise<CohortPrs> =>
  get(read(`${userPath(user)}/cohorts/${encodeURIComponent(cohortId)}/prs`, reading));

/** A chart's query: the score ids, and the series' names when given (one per stored member, in order, all distinct). */
const chartQuery = (pgsIds: string[], names?: string[], reading?: PrsReading): string => {
  const query = new URLSearchParams({ pgs_ids: pgsIds.join(","), ...readingQuery(reading) });
  for (const name of names ?? []) query.append("names", name);
  return query.toString();
};

/** just-prs's distribution chart of these scores for the cohort, each member a series named as the UI names them
 * (`names`, one per stored member in order); a 422 says why there is none. */
export const getCohortPrsChart = (user: string, cohortId: string, pgsIds: string[], names?: string[], reading?: PrsReading): Promise<VegaLiteSpec> =>
  get(`${userPath(user)}/cohorts/${encodeURIComponent(cohortId)}/prs/chart?${chartQuery(pgsIds, names, reading)}`);

/** One sample's polygenic scores, as a cohort of one (read only). */
export const getSamplePrs = (sample: SampleInfo, reading?: PrsReading): Promise<CohortPrs> => get(read(`${samplePath(sample)}/prs`, reading));

/** A per-call value's spread over the passing calls that state it (`Spread`). */
export interface QcSpread {
  median: number | null;
  p10: number | null;
  p90: number | null;
  stated: number;
}

/** A sample's sequencing quality (`SampleQc`, `GET /api/samples/{user}/{sample}/qc`): null where the file or its
 * normalization record does not state a value. */
export interface SampleQc {
  sample_id: string;
  status: "ready" | "not_normalized";
  build: string | null;
  lifted_from: string | null;
  ancestry: string | null;
  ancestry_confidence: number | null;
  /** What the file itself shows, for a sample whose details do not say; absent from an older server. */
  sex?: string | null;
  sex_basis?: string;
  species?: string | null;
  records_in_vcf: number | null;
  records_passing: number | null;
  records_dropped: number | null;
  normalization_version: number | null;
  kept_depth_unstated: number | null;
  kept_qual_unstated: number | null;
  calls: number;
  snvs: number;
  indels: number;
  other_variants: number;
  multiallelic_sites: number;
  heterozygous: number;
  homozygous_alt: number;
  het_hom_ratio: number | null;
  ti_tv: number | null;
  phased_share: number | null;
  depth: QcSpread;
  genotype_quality: QcSpread;
  callset_scope: string | null;
  callset_scope_reason: string;
  calls_per_chromosome: Record<string, number>;
  chrx_het_share: number | null;
  chry_calls: number;
  mt_calls: number;
}

/** A sample's sequencing quality, by its id (`user/sample`); the first read of a genome takes about ten seconds. */
export const getSampleQc = (sampleId: string): Promise<SampleQc> => {
  const [user, ...rest] = sampleId.split("/");
  return get(`/api/samples/${encodeURIComponent(user)}/${encodeURIComponent(rest.join("/"))}/qc`);
};

/** The distribution chart of these scores for one sample. */
export const getSamplePrsChart = (sample: SampleInfo, pgsIds: string[], name?: string, reading?: PrsReading): Promise<VegaLiteSpec> =>
  get(`${samplePath(sample)}/prs/chart?${chartQuery(pgsIds, name === undefined ? undefined : [name], reading)}`);

/** Score PGS Catalog ids for one sample, against its own inferred ancestry unless the reading names a group; answers at once with the job. */
export const startSamplePrs = (sample: SampleInfo, pgsIds: string[], reading?: PrsReading): Promise<JobView> =>
  request(`${samplePath(sample)}/prs`, { method: "POST", body: scoringBody(pgsIds, reading) });

/** Score PGS Catalog ids for every member, each against their own inferred ancestry unless the reading names a group; answers at once with the job. */
export const startCohortPrs = (user: string, cohortId: string, pgsIds: string[], reading?: PrsReading): Promise<JobView> =>
  request(`${userPath(user)}/cohorts/${encodeURIComponent(cohortId)}/prs`, { method: "POST", body: scoringBody(pgsIds, reading) });

/** Remove the saved results of these scores, of every member or of one sample; answers with the ids removed. */
export const removeCohortPrs = (user: string, cohortId: string, pgsIds: string[]): Promise<string[]> =>
  request(`${userPath(user)}/cohorts/${encodeURIComponent(cohortId)}/prs?pgs_ids=${pgsIds.join(",")}`, { method: "DELETE" });
export const removeSamplePrs = (sample: SampleInfo, pgsIds: string[]): Promise<string[]> =>
  request(`${samplePath(sample)}/prs?pgs_ids=${pgsIds.join(",")}`, { method: "DELETE" });

export const listExampleCohorts = (user: string): Promise<ExampleCohort[]> => get(`${userPath(user)}/example-cohorts`);

/** Make an example cohort the user's own: a new cohort, first in the list. */
export const addExampleCohort = (user: string, exampleId: string): Promise<Cohort> =>
  request(`${userPath(user)}/cohorts/from-example/${encodeURIComponent(exampleId)}`, { method: "POST" });

/** Fetch public genomes not on this machine yet (a cohort's `not_downloaded`); answers at once with the job. */
export const startDownloads = (user: string, samples: string[]): Promise<JobView> =>
  request(`${userPath(user)}/downloads`, { method: "POST", body: { samples } });

/** Import the VCF of a Zenodo record (its address, DOI or number) into a user's folder; answers at once with the job,
 * a download whose one entry names the sample once the record is read, or the reason it failed. */
export const importFromZenodo = (user: string, record: string, species = ""): Promise<JobView> =>
  request(`${userPath(user)}/zenodo-imports`, { method: "POST", body: { record, species } });

/** Remove a cohort from the list; its comparisons stay. */
export const deleteCohort = (user: string, cohortId: string): Promise<void> =>
  request(`${userPath(user)}/cohorts/${encodeURIComponent(cohortId)}`, { method: "DELETE" });

export const listComparisons = (user: string): Promise<ComparisonFile[]> => get(`${userPath(user)}/comparisons`);

/** Start comparing the samples in one report, each column headed by its label; answers at once with the job. */
/** Samples annotated with different module versions are annotated again first, by the job itself. */
export const startComparison = (user: string, samples: string[], labels: string[]): Promise<JobView> =>
  request(`${userPath(user)}/comparisons`, { method: "POST", body: { samples, labels } });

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
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const finish = () => {
    stopped = true;
    source.close();
    clearTimeout(timer);
    onEnd(last);
  };
  // A stream that breaks (a proxy that cuts it, a server restart) is not the job's end: the job is then asked for
  // every few seconds until it has finished (the review, 2026-12-22: a cohort said "running" until a reload).
  const poll = () => {
    if (stopped) return;
    get<JobView>(`/api/jobs/${encodeURIComponent(jobId)}`).then((job) => {
      if (stopped) return;
      last = job;
      onJob(job);
      if (finishedJob(job)) finish(); else timer = setTimeout(poll, 3000);
    }, () => { if (!stopped) timer = setTimeout(poll, 5000); });
  };
  source.addEventListener("end", finish);
  source.addEventListener("error", () => {
    if (stopped) return;
    source.close();
    if (last && finishedJob(last)) finish(); else poll();
  });
  return () => { stopped = true; source.close(); clearTimeout(timer); };
}

// ---- Ancestry (the lead's backend on branch `ancestry-models`, 6601f94; its 654709595 lists the fields) ----

/** One ancestry model the installation knows (`GET /api/ancestry/models`). */
export interface AncestryModel {
  id: string;
  title: string;
  description: string;
  kind: "population" | "mixture" | "share";
  version: number;
  /** `region`: the broad group a population belongs to (a continental group is its own); null where the model names none. */
  /** `short_name`: the name a list shows, the whole `name` on hover; `lat`/`lon`: where a panel population was
   * sampled, for the map (the fine model). All three optional: the UI falls back without them. */
  groups: { id: string; name: string; region?: string | null; short_name?: string | null; lat?: number | null; lon?: number | null }[];
  /** The one sentence that stays visible when the model's text folds; the first caveat stands in without it. */
  headline?: string | null;
  /** What the model does and how to read its answer, and how it did when tested: the HTML report's own words. */
  plain?: string[];
  tested?: { tested: string; people: string; result: string }[];
  caveats: string[];
  installed: boolean;
  /** Not installed, and every missing file is published: the first run downloads them, so a run can be offered. */
  downloadable?: boolean;
  reference: { name: string; licence: string; source: string };
  artefacts: { filename: string; size_bytes: number; description: string }[];
  /** What a reader may unfold: how it works, what it was made from, how it was tested and where it goes wrong. */
  details?: { method: string; training: string; validation: string; accuracy: string; fails_on: string } | null;
  /** The leading group may head the page, its `reading` beside it (the European model); false folds the groups. */
  show_populations?: boolean;
  /** The genomes this population model is the default for, in words. */
  default_for?: string;
  /** Models a run of this one computes first. */
  requires?: string[];
}

/** A population model's answer. `close_to_panel` and `distance` are null for a model that does not measure them
 * (the superpopulation model, which says `confident` instead); `ranked` holds at most ten labels of 0.005 or more. */
export interface PopulationResult {
  ranked: { label: string; name: string; short_name?: string | null; probability: number }[];
  broad_group: string | null;
  broad_group_name?: string | null;
  broad_groups?: { group: string; name: string; probability: number }[];
  distance: number | null;
  distance_threshold?: number | null;
  close_to_panel: boolean | null;
  confident?: boolean | null;
  note?: string;
  /** What the leading group stands for; shown beside it, never folded. */
  reading?: string;
  confidence_words?: "weak" | "fair" | "strong";
  confidence_reading?: string;
  absent_read_as?: string;
  sites?: { panel: number; used: number; observed: number; absent_read_as_reference: number; unusable: number;
            hard_region_mask?: boolean | string | null; left_out_in_hard_regions?: number; required?: number };
}

/** A mixture model's answer. Each share's `name` already reads "like gnomAD's ... group"; `reading` is the sentence
 * that must be shown with it. */
export interface MixtureResult {
  shares: { group: string; name: string; short_name?: string | null; share: number; low: number | null; high: number | null }[];
  /** The gnomAD mixture's continental view: its European groups as one entry (the one with several `members`) whose
   * range comes from the fit's own draws. Absent from a result stored before 2026-12-25. */
  coarse_shares?: { id: string; name: string; short_name?: string | null; share: number; low: number | null; high: number | null; members: string[] }[];
  markers: { in_table: number; used: number; called: number; restored: number; absent: number; unreadable: number };
  absent_read_as?: string;
  intervals?: boolean;
  converged?: boolean;
  /** The ancient mixture's verdict; `edge` explains itself in `note`, `outside` is served as not assessed. */
  fit?: "inside" | "edge" | "outside";
  note?: string;
  reading?: string;
}

/** One number with its range (the Neanderthal share), fractions of the genome; `comparison` holds the mean share of
 * present-day groups measured the same way, `reading` the sentence that must be shown with the number. */
export interface ShareResult {
  share: number;
  low: number;
  high: number;
  error: number;
  comparison: { name: string; people: number; share: number }[];
  markers: { in_table: number; used: number; called: number; restored: number; absent: number; unreadable: number };
  note?: string;
  reading?: string;
}

export interface AncestryAnswer {
  id: string;
  status: "computed" | "not_computed" | "not_installed" | "not_assessed";
  reason: string;
  computed_at: string | null;
  stale: boolean;
  /** Why it is stale: the sample's file changed, the model did, or another model's answer it was computed from did. */
  stale_reason?: "" | "file" | "model" | "inputs";
  /** This is the population model to show first for this sample. */
  default_for_sample?: boolean;
  result: PopulationResult | MixtureResult | ShareResult | null;
}

/** One sample's answers; `species_refusal` non-empty (and every model `not_assessed`) for a sample that is not human. */
export interface SampleAncestry {
  sample_id?: string;
  species_refusal: string;
  /** The population model to show first, and why the European one, which would lead, cannot. */
  default_population_model?: string;
  default_population_reason?: string;
  models: AncestryAnswer[];
}

export const listAncestryModels = (): Promise<AncestryModel[]> => get("/api/ancestry/models");

const ancestryBase = (target: { sample: SampleInfo } | { user: string; cohortId: string }): string =>
  "sample" in target
    ? `${samplePath(target.sample)}/ancestry`
    : `/api/users/${encodeURIComponent(target.user)}/cohorts/${encodeURIComponent(target.cohortId)}/ancestry`;

/** Every member's answers in member order: one sample's answer is read as a cohort of one. */
export async function getAncestry(target: { sample: SampleInfo } | { user: string; cohortId: string }): Promise<SampleAncestry[]> {
  const answer = await get<SampleAncestry | { cohort_id: string; members: SampleAncestry[] }>(ancestryBase(target));
  if ("members" in answer) return answer.members;
  return [{ ...answer, sample_id: "sample" in target ? target.sample.sample_id : answer.sample_id }];
}

/** Runs the chosen models (202, a job of kind `ancestry`; an empty list runs every installed one); intervals take
 * minutes per genome, so they are asked for. 400: a model unknown or not installed, a sample not prepared; 409: no
 * member of a species ancestry is offered for. */
export const startAncestry = (target: { sample: SampleInfo } | { user: string; cohortId: string }, models: string[],
                              intervals: boolean): Promise<JobView> =>
  request(ancestryBase(target), { method: "POST", body: { models, intervals } });

// ---- Relatedness (the backend on branch `exomes-kinship`; the lead's 654808963 is the contract) ----

/** The words the relatedness features use (`GET /api/kinship/vocabulary`), so the UI hardcodes none. */
export interface KinshipVocabulary {
  family_roles: { id: string; label: string }[];
  relations: { id: string; label: string }[];
  agreements: { id: string; label: string }[] | string[];
}

let vocabulary: Promise<KinshipVocabulary> | null = null;

/** Read once per page; a failed read is asked again next time. */
export function getKinshipVocabulary(): Promise<KinshipVocabulary> {
  if (!vocabulary) vocabulary = get<KinshipVocabulary>("/api/kinship/vocabulary").catch((e) => { vocabulary = null; throw e; });
  return vocabulary;
}

/** One unordered pair of a cohort's members: what the DNA says, what the labels expect, and whether they agree. */
export interface KinshipPair {
  a: string;
  b: string;
  status: "computed" | "not_computed" | "not_assessed";
  reason: string;
  estimated_relation: string | null;
  estimated_relation_words: string;
  kinship: number | null;
  ibs0: number | null;
  sites: number | null;
  expected_relation: string | null;
  expected_relation_words: string;
  expected_from: "pedigree_links" | "family_roles" | "";
  agreement: "agrees" | "disagrees" | "no_label" | "not_assessed";
  agreement_words: string;
  region?: string;
  /** The estimate can only understate how related the two are; `notes` says why. */
  lower_bound?: boolean;
  notes: string[];
  computed_at: string | null;
}

export interface CohortKinship {
  cohort_id: string;
  members: string[];
  disagreements: number;
  pairs: KinshipPair[];
}

const kinshipPath = (user: string, cohortId: string): string =>
  `/api/users/${encodeURIComponent(user)}/cohorts/${encodeURIComponent(cohortId)}/kinship`;

/** The stored pairs; reading computes nothing. */
export const getCohortKinship = (user: string, cohortId: string): Promise<CohortKinship> => get(kinshipPath(user, cohortId));

/** Estimates every pair (202, a job of kind `kinship`); `force` computes pairs already stored again. 400 with fewer
 * than two prepared members, 403 on the public demo. */
export const startKinship = (user: string, cohortId: string, force = false): Promise<JobView> =>
  request(kinshipPath(user, cohortId), { method: "POST", body: { force } });
