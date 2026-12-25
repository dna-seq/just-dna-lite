import { createResource, For, Match, Show, Switch, type JSX } from "solid-js";
import { getSampleQc, type QcSpread, type SampleQc } from "../api/client";
import { Notice } from "./Fomantic";
import { readingOf, useJobs } from "./jobsFeed";
import { readingWords } from "./Reading";

/** One person's column: their quality record, or why there is none. */
interface QcColumn {
  id: string;
  label: string;
  qc: SampleQc | null;
  error: string | null;
}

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

async function loadColumns(members: { id: string; label: string }[]): Promise<QcColumn[]> {
  const read = await Promise.allSettled(members.map((m) => getSampleQc(m.id)));
  return members.map((m, i) => {
    const r = read[i];
    return r.status === "fulfilled"
      ? { ...m, qc: r.value, error: null }
      : { ...m, qc: null, error: String((r.reason as Error)?.message ?? r.reason) };
  });
}

/** Sequencing quality (Anton, 2026-12-22: "technical info on sample: depth, number of variants and so on, what
 * geneticists might need"): a row per measure, a column per person, each measure named in plain words with the term a
 * geneticist looks for and what is usual on hover. A value the file does not state reads "not recorded". */
export function SampleQualityTable(props: { members: { id: string; label: string }[]; heading?: string }) {
  const [columns] = createResource(() => props.members.map((m) => ({ ...m })), loadColumns);
  const feed = useJobs();
  const unread = (c: QcColumn) => readingWords(readingOf(feed.jobs(), c.id, false), false);
  return (
    <div class="sample-quality">
      <div class="list-heading">{props.heading ?? "Sequencing quality"}</div>
      <Switch>
        <Match when={columns.latest === undefined && !columns.error}>
          <Notice icon="notched circle loading" kind="info">
            <p>Reading the {props.members.length === 1 ? "file" : "files"}: the first time takes about ten seconds a genome.</p>
          </Notice>
        </Match>
        <Match when={columns.error}>
          <Notice icon="exclamation circle" kind="negative"><p>The quality could not be read: {String(columns.error?.message)}</p></Notice>
        </Match>
        {/* No file read yet: a sentence, never a table of empty cells (a new cohort's fresh uploads, 2026-12-25). */}
        <Match when={columns.latest?.every((c) => !c.error && c.qc && c.qc.status !== "ready")}>
          <p class="muted">Shown here as soon as {props.members.length === 1 ? "the file is" : "a file is"} read.</p>
        </Match>
        <Match when={columns.latest}>
          {(cols) => (
            <div class="table-scroll-x">
              <table class="ui celled compact definition table quality-table phone-labelled">
                <thead>
                  <tr>
                    <th />
                    <For each={cols()}>{(c) => <th>{c.label}</th>}</For>
                  </tr>
                </thead>
                <tbody>
                  <For each={ROWS}>
                    {(row, i) => (
                      <tr>
                        <td title={row.help}>
                          {row.label}
                          <Show when={row.term}><br /><small class="muted">{row.term}</small></Show>
                        </td>
                        <For each={cols()}>
                          {(c) => (
                            // Stacked on a phone, each cell names its person (with more than one) and a cell with
                            // nothing in it is left out: a member not read says so on the first measure only.
                            <td classList={{ muted: !c.qc || c.qc.status !== "ready" }}
                                data-label={cols().length > 1 ? c.label : undefined}
                                data-empty={i() > 0 && (c.error || (c.qc && c.qc.status !== "ready")) ? "" : undefined}>
                              <Switch>
                                <Match when={c.error}>{i() === 0 ? `Could not be read: ${c.error}` : ""}</Match>
                                <Match when={c.qc && c.qc.status !== "ready"}>{i() === 0 ? unread(c) : ""}</Match>
                                <Match when={c.qc}>{(qc) => row.value(qc())}</Match>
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
          )}
        </Match>
      </Switch>
      <p class="muted quality-note">Hover a measure to see what it means and what is usual. "Not recorded" means the file or its reading does not state it.</p>
    </div>
  );
}
