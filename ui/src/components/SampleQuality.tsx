import { createMemo, createResource, createSignal, For, mapArray, Match, Show, Switch, type JSX } from "solid-js";
import {
  cancelJob, changeSampleDetails, finishedJob, getSampleDetails, getSampleQc, listSpecies, type JobView, type QcSpread, type SampleDetails, type SampleInfo, type SampleQc,
} from "../api/client";
import { lasted } from "./jobWords";
import { readingOf, readingWords, underWay, useJobs, waitsForConversionData } from "./jobsFeed";
import { SEXES, SPECIES, TISSUES } from "./sampleOptions";

const NOT_RECORDED = "not recorded";

const count = (n: number | null | undefined): string => (n === null || n === undefined ? NOT_RECORDED : n.toLocaleString("en-US"));

const share = (part: number, whole: number | null | undefined): string =>
  whole ? ` (${((100 * part) / whole).toFixed(part / whole < 0.01 ? 2 : 1)} %)` : "";

const decimal = (n: number | null | undefined, digits = 2): string =>
  n === null || n === undefined ? NOT_RECORDED : n.toFixed(digits);

const percent = (n: number | null | undefined): string =>
  n === null || n === undefined ? NOT_RECORDED : `${(100 * n).toFixed(1)} %`;

const spread = (s: QcSpread): string =>
  s.median === null ? NOT_RECORDED : `${s.median} (10th to 90th percentile: ${s.p10} to ${s.p90})`;

const SCOPE_WORDS: Record<string, string> = { wgs: "Whole genome", targeted: "Targeted (exome or panel)" };

/** A row of the table: what it measures in plain words, the term a geneticist looks for, what is usual, and the value. */
interface QcRow {
  label: string;
  term?: string;
  help: string;
  value: (qc: SampleQc) => JSX.Element | string;
}

const ROWS: QcRow[] = [
  {
    label: "Genome build",
    help: "The reference genome the positions are on. A file on GRCh37 is lifted to GRCh38 when it is read.",
    value: (qc) => (qc.build ? `${qc.build}${qc.lifted_from ? `, lifted from ${qc.lifted_from}` : ""}` : NOT_RECORDED),
  },
  {
    label: "What was sequenced",
    term: "callset scope",
    help: "Whole genome or a targeted test, judged from how evenly the calls cover the chromosomes.",
    value: (qc) =>
      qc.callset_scope ? <span title={qc.callset_scope_reason}>{SCOPE_WORDS[qc.callset_scope] ?? qc.callset_scope}</span> : NOT_RECORDED,
  },
  {
    label: "Records in the file",
    help: "Lines in the VCF before the quality filter.",
    value: (qc) => count(qc.records_in_vcf),
  },
  {
    label: "Records kept by the quality filter",
    help: "Records whose caller marked them as passing and that meet the depth and quality limits in force.",
    value: (qc) => (qc.records_passing === null ? NOT_RECORDED : `${count(qc.records_passing)}${share(qc.records_passing, qc.records_in_vcf)}`),
  },
  {
    label: "Variants read",
    term: "calls",
    help: "Positions where this person differs from the reference genome, after the filter.",
    value: (qc) => count(qc.calls),
  },
  {
    label: "Single-letter changes",
    term: "SNVs",
    help: "One letter swapped for another. Usually about 85 % of a genome's variants.",
    value: (qc) => `${count(qc.snvs)}${share(qc.snvs, qc.calls)}`,
  },
  {
    label: "Insertions and deletions",
    term: "indels",
    help: "Letters added or removed.",
    value: (qc) => `${count(qc.indels)}${share(qc.indels, qc.calls)}`,
  },
  {
    label: "Positions with more than one alternative",
    term: "multi-allelic sites",
    help: "Positions where the file lists two or more alternative versions.",
    value: (qc) => count(qc.multiallelic_sites),
  },
  {
    label: "One copy changed : both copies changed",
    term: "het : hom-alt ratio",
    help: "Heterozygous over homozygous-alternative calls. A whole genome usually gives about 1.5 to 2; much lower can mean heterozygous calls were lost, or long stretches where both copies match.",
    value: (qc) => `${decimal(qc.het_hom_ratio)} (${count(qc.heterozygous)} : ${count(qc.homozygous_alt)})`,
  },
  {
    label: "Transitions : transversions",
    term: "Ti/Tv",
    help: "Among single-letter changes, A↔G and C↔T over the other swaps. About 2.0 to 2.1 for a whole genome, about 3 for an exome; far below 2 suggests false calls.",
    value: (qc) => decimal(qc.ti_tv),
  },
  {
    label: "Reads covering a variant",
    term: "depth, FORMAT/DP",
    help: "How many sequencing reads cover each kept call: the median, and the range of the middle 80 %. Around 30 is usual for a clinical whole genome.",
    value: (qc) => spread(qc.depth),
  },
  {
    label: "Confidence in each genotype",
    term: "genotype quality, GQ",
    help: "The caller's confidence in each genotype, on a log scale: 20 means about 1 in 100 wrong, 30 about 1 in 1,000.",
    value: (qc) => spread(qc.genotype_quality),
  },
  {
    label: "Genotypes written phased",
    term: "phased share",
    help: "Share of genotypes that say which parent's copy each version is on. Usually zero for short-read sequencing.",
    value: (qc) => percent(qc.phased_share),
  },
  {
    label: "One copy changed on chromosome X",
    term: "chrX het share",
    help: "A sex check: a male has one X, so his X calls should be nearly all two-copy; a female's are often one-copy.",
    value: (qc) => percent(qc.chrx_het_share),
  },
  {
    label: "Variants on chromosome Y",
    help: "A second sex check: a female has no Y, so only a few calls in regions shared with X are expected.",
    value: (qc) => count(qc.chry_calls),
  },
  {
    label: "Variants in mitochondrial DNA",
    term: "MT",
    help: "Calls on the mitochondrial genome. None can mean the caller left it out.",
    value: (qc) => count(qc.mt_calls),
  },
  {
    label: "Ancestry, inferred",
    help: "The broad population this file's variants match best, inferred with just-prs; used to say whether studies include people like this person.",
    value: (qc) =>
      qc.ancestry ? `${qc.ancestry}${qc.ancestry_confidence === null ? "" : ` (confidence ${qc.ancestry_confidence.toFixed(2)})`}` : NOT_RECORDED,
  },
  {
    label: "Reading code version",
    term: "normalization version",
    help: "The version of the code that read this file; a newer version reads it again.",
    value: (qc) => (qc.normalization_version === null ? NOT_RECORDED : String(qc.normalization_version)),
  },
];

/** What a person writes about a sample, edited in its column; the rest (family, own fields) is in the Sample editor. */
type Field = "subject_id" | "sex" | "birth_date" | "species" | "tissue" | "study_name" | "notes";
const FIELDS: { key: Field; label: string; choices?: string[]; date?: boolean }[] = [
  { key: "subject_id", label: "Person" },
  { key: "sex", label: "Sex", choices: SEXES.filter((s) => s !== "N/A") },
  { key: "birth_date", label: "Birth date", date: true },
  { key: "species", label: "Species", choices: SPECIES },
  { key: "tissue", label: "Sample taken from", choices: TISSUES.filter((s) => s !== "Sample tissue") },
  { key: "study_name", label: "Study" },
  { key: "notes", label: "Notes" },
];
const EMPTY = ["", "N/A", "Sample tissue"];

/** Brings a sample's column into view: called when a file has just joined the cohort. */
export function showColumn(id: string | undefined): void {
  if (id === undefined) return;
  requestAnimationFrame(() => document.querySelector(`[data-sample="${CSS.escape(id)}"]`)
    ?.scrollIntoView({ behavior: "smooth", block: "center", inline: "end" }));
}

/** The table of a cohort's samples, or of one: a column per sample, a row per field and per measure (Anton, 2026-12-22:
 * "technical info on sample: depth, number of variants and so on, what geneticists might need"). A sample that has just
 * been added has its column at once, with the progress of its normalization at the top; its values follow, and its fields
 * can be edited in place (Anton, 2026-12-26: "it should start normalizing to show what is there with some progress
 * indication, and I then would be able to edit the fields"). A value the file does not state reads "not recorded". */
export function SampleQualityTable(props: {
  members: { id: string; label: string }[];
  sampleOf: (id: string) => SampleInfo | undefined;
  /** Normalizes these samples; undefined where nothing may be changed (an example, a public demo). */
  onNormalize?: (ids: string[]) => void;
  /** After a field was saved: the lists that show it are read again. */
  onChanged: () => void;
}) {
  const feed = useJobs();
  const [known] = createResource(listSpecies);
  const editable = () => props.onNormalize !== undefined;
  const choicesOf = (field: { key: Field; choices?: string[] }): string[] | undefined =>
    field.key === "species" && !known.error && (known()?.length ?? 0) > 0 ? [...known()!.map((s) => s.scientific_name), "Other"] : field.choices;

  const columns = createMemo(mapArray(() => props.members.map((m) => m.id), (id) => {
    const sample = () => props.sampleOf(id);
    const label = () => props.members.find((m) => m.id === id)?.label ?? id;
    const reading = () => readingOf(feed.jobs(), id, sample()?.normalized === true);
    // The values are read once the file is normalized, and again after each later normalization of it.
    const lastRead = createMemo(() => (feed.jobs() ?? []).find((job) => job.kind === "normalize" && finishedJob(job)
      && (job.samples ?? []).some((s) => (s.sample_id ?? s.requested) === id && s.status === "succeeded"))?.job_id ?? "before");
    const [qc] = createResource(() => (sample()?.normalized && (feed.jobs() !== undefined || feed.error()) ? lastRead() : undefined), () => getSampleQc(id));
    const [details, { mutate }] = createResource(() => (sample() ? id : undefined), () => getSampleDetails(sample()!));
    const [saves, setSaves] = createSignal<Partial<Record<Field, "saving" | "saved" | string>>>({});
    // One save after another, in the order made: two sent together may arrive in either order.
    let queue: Promise<void> = Promise.resolve();
    const save = (key: Field, text: string): Promise<void> => {
      if (text !== (details()?.[key] ?? "")) setSaves({ ...saves(), [key]: "saving" });
      return (queue = queue.then(() => send(key, text)));
    };
    const send = async (key: Field, text: string) => {
      const before = details()?.[key] ?? "";
      if (!sample() || text === before || (text === "" && EMPTY.includes(before))) {
        if (saves()[key] === "saving") setSaves({ ...saves(), [key]: undefined });
        return;
      }
      setSaves({ ...saves(), [key]: "saving" });
      try {
        mutate(await changeSampleDetails(sample()!, { [key]: text }));
        setSaves({ ...saves(), [key]: "saved" });
        props.onChanged();
      } catch (problem) {
        setSaves({ ...saves(), [key]: `Not saved: ${String((problem as Error).message)}` });
      }
    };
    const ready = () => (!qc.error && qc.latest?.status === "ready" ? qc.latest : undefined);
    const coming = () => underWay(reading()) || qc.loading;
    return { id, label, sample, reading, qc, details, saves, save, ready, coming };
  }));
  type Column = ReturnType<typeof columns>[number];

  const [pausing, setPausing] = createSignal<string | null>(null);
  const pause = async (id: string, job: JobView) => {
    setPausing(id);
    try {
      await cancelJob(job.job_id);
    } finally {
      setPausing(null);
      void feed.refetch();
    }
  };

  const bar = (c: Column): JSX.Element => {
    const job = () => { const now = c.reading(); return now?.state === "reading" || now?.state === "queued" ? now.job : undefined; };
    const entry = () => (job()?.samples ?? []).find((s) => (s.sample_id ?? s.requested) === c.id);
    const steps = () => (entry()?.progress?.unit === "steps" ? entry()?.progress : null);
    const going = () => c.reading()?.state === "reading";
    const share = () => (going() ? Math.round((100 * ((steps()?.done ?? 0) + 0.5)) / (steps()?.total ?? 4)) : 0);
    const since = () => entry()?.started_at ?? job()?.started_at;
    return (
      <div class="normalizing" role="status">
        <div class="ui tiny teal progress" classList={{ active: going() }}><div class="bar" style={{ width: `${share()}%` }} /></div>
        <Show when={going()} fallback={<span>{readingWords(c.reading(), false)}</span>}>
          <span>{steps()?.doing ?? "Starting"}</span>
          <small class="muted">
            Step {(steps()?.done ?? 0) + 1} of {steps()?.total ?? 4}<Show when={since()}>{(from) => <>, {lasted(from(), feed.now())}</>}</Show>
          </small>
        </Show>
        <Show when={props.onNormalize && job()}>
          {(now) => (
            <button type="button" class="ui mini basic button" aria-label={`Pause ${c.label()}`} disabled={pausing() === c.id}
                    title="Stops normalizing this file. Resume starts it from the beginning, about a minute for a whole genome."
                    onClick={() => void pause(c.id, now())}>
              <i class="pause icon" aria-hidden="true" />Pause
            </button>
          )}
        </Show>
      </div>
    );
  };
  const normalizeButton = (c: Column, words: string) => (
    <Show when={props.onNormalize}>
      <button type="button" class="ui mini teal button" aria-label={`${words} ${c.label()}`} onClick={() => props.onNormalize?.([c.id])}>{words}</button>
    </Show>
  );

  const field = (c: Column, f: (typeof FIELDS)[number]): JSX.Element => {
    // A memo, so that this field is written only when its own value changes: every save replaces all the details, and
    // writing the stored value again emptied the field a person was typing in while another one was being saved.
    const stored = createMemo(() => { const text = c.details()?.[f.key] ?? ""; return EMPTY.includes(text) ? "" : text; });
    const note = () => c.saves()[f.key];
    const name = () => `${f.label} of ${c.label()}`;
    // What the file shows stands where nobody has said; a choice made here is saved and wins.
    const shown = () => (stored() !== "" ? null : f.key === "sex" ? c.ready()?.sex : f.key === "species" ? c.ready()?.species : null) ?? null;
    const from = () => (
      <small class="muted" title={f.key === "sex" ? `${c.ready()?.sex_basis} It counts X chromosomes only, so XXY reads Female.` : "The file's reference genome is this species'."}>
        {f.key === "sex" ? "from the genome" : "from the file"}
      </small>
    );
    return (
      <Show when={!c.details.error && c.details()} fallback={<Show when={c.details.error} fallback={<span class="value-coming" />}><span class="muted">could not be read</span></Show>}>
        <Show when={editable()} fallback={stored() || <Show when={shown()} fallback={<span class="muted">not given</span>}>{shown()} {from()}</Show>}>
          <Show when={choicesOf(f)} fallback={
            <Show when={f.date} fallback={<input type="text" aria-label={name()} value={stored()} placeholder="not given" onChange={(e) => void c.save(f.key, e.currentTarget.value.trim())} />}>
              {/* Saved on leaving the cell: a date input reports a change at every digit of the year. */}
              <input type="date" aria-label={name()} value={stored()} max={new Date().toISOString().slice(0, 10)}
                     onBlur={(e) => { if (e.currentTarget.value !== stored()) void c.save(f.key, e.currentTarget.value); }} />
            </Show>
          }>
            {(choices) => (
              <select aria-label={name()} onChange={(e) => void c.save(f.key, e.currentTarget.value)}>
                <option value="" selected={stored() === ""}>{shown() ?? "not given"}</option>
                <For each={[...new Set([...choices(), stored()])].filter(Boolean)}>{(o) => <option value={o} selected={o === stored()}>{o}</option>}</For>
              </select>
            )}
          </Show>
          <Show when={shown()}>{from()}</Show>
          <Show when={note()}>
            <small class={note() === "saving" ? "muted" : note() === "saved" ? "field-saved" : "field-failed"} role="status">
              {note() === "saving" ? "Saving…" : note() === "saved" ? "Saved" : note()}
            </small>
          </Show>
        </Show>
      </Show>
    );
  };

  return (
    <div class="sample-quality">
      <div class="list-heading">Samples and sequencing quality</div>
      <div class="table-scroll-x">
        <table class="ui celled compact definition table quality-table phone-labelled">
          <thead>
            <tr>
              <th />
              <For each={columns()}>{(c) => <th data-sample={c.id}>{c.label()}</th>}</For>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td title="The step before every analysis: the file is read, filtered by quality and brought to GRCh38. It starts by itself after an upload.">
                Normalized
              </td>
              <For each={columns()}>
                {(c) => (
                  <td data-label={columns().length > 1 ? c.label() : undefined}>
                    <Switch>
                      <Match when={waitsForConversionData(c.reading())}>{readingWords(c.reading(), false)}</Match>
                      <Match when={c.reading()?.state === "failed"}><span class="field-failed">{readingWords(c.reading(), false)}</span><br />{normalizeButton(c, "Try again")}</Match>
                      <Match when={underWay(c.reading())}>{bar(c)}</Match>
                      <Match when={c.sample()?.normalized}><i class="green check icon" aria-hidden="true" />Yes</Match>
                      <Match when={c.reading()?.state === "paused"}>Paused<br />{normalizeButton(c, "Resume")}</Match>
                      <Match when={true}>Not yet</Match>
                    </Switch>
                  </td>
                )}
              </For>
            </tr>
            <For each={FIELDS}>
              {(f) => (
                <tr class="field-row">
                  <td>{f.label}</td>
                  <For each={columns()}>{(c) => <td data-label={columns().length > 1 ? c.label() : undefined}>{field(c, f)}</td>}</For>
                </tr>
              )}
            </For>
            <For each={ROWS}>
              {(row, i) => (
                <tr>
                  <td title={row.help}>
                    {row.label}
                    <Show when={row.term}><br /><small class="muted">{row.term}</small></Show>
                  </td>
                  <For each={columns()}>
                    {(c) => (
                      // Stacked on a phone, each cell names its person (with more than one) and a cell with nothing in it is left out.
                      <td data-label={columns().length > 1 ? c.label() : undefined} data-empty={c.ready() || (i() === 0 && c.qc.error) ? undefined : ""}>
                        <Switch>
                          <Match when={c.ready()}>{(qc) => row.value(qc())}</Match>
                          <Match when={c.coming()}><span class="value-coming" /></Match>
                          <Match when={c.qc.error}>{i() === 0 ? `Could not be read: ${String((c.qc.error as Error).message)}` : ""}</Match>
                        </Switch>
                      </td>
                    )}
                  </For>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <p class="muted quality-note">Hover a measure to see what it means and what is usual. "Not recorded" means the file or its reading does not state it.</p>
    </div>
  );
}
