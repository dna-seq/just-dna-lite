# Compound phenotype calls

Most annotation modules report one match per position. A phenotype like **ABO blood group**, **APOE
ε-status**, an **HFE compound-heterozygous** finding or a **CYP2C19 metaboliser class** is instead a
function of several sites read *together*, as a pair of named alleles (a diplotype). The module format
(`just-dna-format` 0.7) can already *describe* these — with a `haplotypes` table (the variants of each
named allele) plus a combiner — but turning a VCF into a diplotype is **measurement**, and upstream
scopes that to the consumer. This document is that consumer's contract: what a phenotype module is, how
the caller reads one, and what the report says.

The code lives in `just_dna_pipelines.annotation.phenotype_caller`; the report section is built in
`report_logic.build_phenotype_report_data` and rendered by the `phenotype_card` macro in
`longevity_report.html.j2`.

## What makes a module a phenotype module

`hf_modules.module_kind(info)` classifies a module as `variant`, `phenotype`, or `unsupported`. It is
`phenotype` when, and only when:

- its **lead table** is one of `diplotypes`, `haplotypes`, `allele_function`, `activity_phenotype`, **and**
- it carries a `haplotypes` table, **and**
- it carries either `diplotypes` (the **enumerative** combiner) or both `allele_function` and
  `activity_phenotype` (the **score-and-bin** combiner).

Routing is on the lead table, so a weights- or `pharm_variants`-led module — even a mixed one that also
ships a `haplotypes` table — stays a `variant` module and its rows are annotated exactly as before. When
such a module also carries a combiner (`has_pair_combiner`: `haplotypes` plus `diplotypes`, or
`allele_function` plus `activity_phenotype`), the caller runs on it as well, after the weights path: its
manifest entry keeps `kind: variant` and gains `phenotypes_path`, and its pairs show in the report's
*Combined results* (RM8, 2026-12-11; Longevity Map 2.0.0 reads APOE as its ε pair). A failed pair call
is recorded as `failed_modules["<module> (haplotype pairs)"]`, never as the module's.

A module may give one pair several rows, one per trait (Longevity Map 2.0.0 gives each APOE pair an
Alzheimer's row and a lifespan row). Those rows are findings of one answer, not alternatives. Where the
label rule below makes no call, the gene is `called` when every consistent pair gives the same rows; the
headline is `<gene> <a>/<b>` for one pair, and the report shows each row's text. A module whose pairs
share one label across several rows (drug rows) is read by the label rule as before. A phenotype
lead with no usable combiner is `unsupported`: neither the caller's job nor the weights engine's, and it
stays a recorded skip.

The engine (`hf_logic.annotate_vcf_with_all_modules`) dispatches on `module_kind` **before** the weights
call. The caller is reached only from that branch, which is why a phenotype module cannot perturb the
native modules in the same run (verified: a native module's output parquet is byte-identical whether it
runs alone or beside a phenotype module, and the variant totals are unchanged).

## The call: one `PhenotypeCall` per (module, gene)

Written to `{module}_phenotypes.parquet` (one row per gene, nested list/struct columns). Fields:

| field | meaning |
|---|---|
| `status` | `called` \| `ambiguous` \| `not_assessable` \| `no_match`. Never silence, never a default. |
| `phenotype` | set only when every consistent diplotype maps to one phenotype |
| `candidates` | the consistent diplotypes: `{haplotype_a, haplotype_b, phenotype, conclusion, direction, clin_sig, not_assessable, activity_score}` (`activity_score` only on a score-and-bin module) |
| `sites` | per defining site: `{rsid, chrom, start, ref, observed, evidence, matched_by, restored_flank_bp, phased_alleles, phase_set}`. `observed` is sorted; `phased_alleles` keeps homolog order and is set only for a phased call |
| `phase_would_decide` | true when the ambiguity is pure cis/trans — knowing the phase would settle it |
| `structural_evidence` | per `<DEL:length>` allele: `{haplotype, allele, chrom, start, end, calls_in_span, largest_gap_bp, hard_region_fraction, reading, reason}`; `reading` is `copy_present`, `both_deleted` or null |
| `alleles_considered` | the haplotypes the module defines (a coverage statement) |
| `alleles_not_assessable` | alleles needing a structural/copy-number call an SNV VCF cannot make |
| `unpaired_haplotypes` | defined haplotypes no diplotype row pairs |
| `drug_rows` | pharmacogenomic rows, one per `(drug, clinical_context)`; the caller never picks a setting |
| `compiler_warnings` | the module's `manifest.compilation.warnings_summary`, verbatim |

### How a status is reached

1. **Resolve each defining site** against the callset (`gather_site_evidence`), in this order:
   - by `(chrom, start)`, where the record's `ref` equals the site's (a record at that position with
     another `ref` is a different event, such as an indel anchored on the same base). When several
     records share the position, the one whose ALTs include an allele the site defines wins;
   - by rsID, where the site names one and the VCF carries IDs (a `;`-joined ID matches on each part);
   - for an **indel** site only, the same event at another anchor within ±10 bp
     (`INDEL_WINDOW_BP`): `just_dna_format.alleles.parsimony_reduce` of the record must equal the
     site's for one of its non-reference alleles, and **exactly one** record in the window may qualify.
     The record's alleles are rewritten into the site's spelling before any comparison
     (`matched_by = "indel_window"`). Two qualifying records is a refusal, logged as
     `step="indel_window_not_unique"`, and that site is `no_call` — it is **never** restored, because
     the callset demonstrably carries an event of that shape there;
   - otherwise `restoration.restorable_sites`, which restores the site to hom-ref only where the
     callset's coverage supports it (the same gates the weights engine uses): a whole-genome,
     variant-only callset, a call within the flank, and the site **outside** GIAB's low-mappability +
     segdup mask (`hard_regions.py`). Outside the mask a `requires_callable` site restores too; inside
     it nothing does. Everything else is `no_call`.

   Each site records its `evidence` (`called` / `restored_hom_ref` / `no_call`) and `matched_by`.

   **Deletion alleles are read from coverage** (`gather_structural_evidence`). A small-variant VCF
   never lists a large deletion, so a missing `<DEL>` record says nothing; the calls inside the span
   (VCF convention: the `length` bases after the site) do, on a whole-genome callset only:
   - calls inside and no call-free stretch longer than the flank → `copy_present`: the homozygous
     deletion is excluded. One deleted copy cannot be told from none, so that pair stays flagged
     `not_assessable`;
   - no call inside, calls within the flank on both sides, span under 50% in the mask →
     `both_deleted`: only the homozygous deletion fits, and it counts as confirmed (rendered as
     inferred);
   - anything else → no reading, with the reason. A long hole inside an otherwise covered span is the
     case to know: on Anton's genome 51.6 kb of the RHD span `blood_groups` authors has no calls. That
     can be a deletion of part of the span, an imprecise span, or unplaceable reads, and "any call
     inside" would have misread it as RhD positive.

   At its own site a deleted copy contributes no allele: one deleted copy leaves the site hemizygous,
   which a diploid caller writes as a homozygote, so the pair compares as the set of surviving alleles;
   two deleted copies are contradicted by any call there.
2. **Read phase where the callset states it.** A called site is *phased* when its `GT` uses `|` **and**
   it carries a non-null `PS`; its alleles are then kept in homolog order on `phased_alleles` with the
   `phase_set`. The alleles come from the `GT` indices, not from the `genotype` column, which the reader
   sorts and which has therefore lost homolog order. `PS` already reaches the normalized parquet when the
   VCF carries it (polars-bio reads every FORMAT field the header declares), so no normalization change
   was needed. A `|` genotype with no `PS` is read unphased.
3. **List the candidate diplotypes** (`_candidate_rows`). Enumerative module: the `diplotypes` rows as
   authored. Score-and-bin module: every unordered pair of alleles that both `haplotypes` and
   `allele_function` define, with the pair's summed `activity_value` binned by `activity_phenotype`
   (inclusive bounds, `None` open, a shared endpoint owned by the bin with the greater `measure_min`,
   compared in float32 — TABLES.md). The `unresolved` sentinel row never takes part in the bin scan. An
   allele missing from either table cannot be scored and is listed under `unpaired_haplotypes`.
4. **Keep the consistent diplotypes** (`call_gene`). Unphased and restored sites compare as unordered
   pairs. Phased sites are grouped by phase set, and inside one set the diplotype must fit under a
   **single orientation** (haplotype A on the first homolog at every site of the set, or on the second at
   every site). That is what separates the HFE compound heterozygote (trans) from both variants in cis. A
   `no_call` site is a wildcard. A haplotype carries `ref` at any defining site it does not list (the
   PharmVar/CPIC unlisted-site convention).
5. **Set the status**: `called` when all consistent candidates agree on one phenotype; `ambiguous` when
   they disagree; `no_match` when none is consistent; `not_assessable` when nothing was observed at all
   (never a reference default), when the only consistent candidates need an allele an SNV VCF cannot
   confirm, or when they agree on *no* phenotype (a score in no bin, an unstated activity value).
6. **`phase_would_decide`** is true for an `ambiguous` call when the consistent candidates agree on the
   expected genotype at every `no_call` site, so the only remaining unknown is which homolog carries
   which observed allele. It is false when a `no_call` site (a missing *call*, not phase) is what splits
   them. Two `|` genotypes in *different* phase sets say nothing about each other, so such a pair stays
   ambiguous with this flag set.

## Scope (what this version does not do)

- **Diploid.** A site's genotype is compared as a two-allele set and a restored site is `[ref, ref]`, so a
  haploid contig (chrY/chrM, or a male's hemizygous X for G6PD) reads as `no_match` rather than a haploid
  call. The format has no hemizygous diplotype spelling either (`DiplotypeRow.haplotype_b` is required).
- **`*1` is not synthesised.** A diplotype naming a haplotype the module does not define (an implicit
  `*1`) is skipped rather than assumed all-reference. Every module we hold defines every allele
  explicitly, so this does not arise; a module relying on an implicit `*1` needs that rule added.
- **Structural alleles** are detected from the `allele` spelling (there is no `sv_type` column on
  `haplotypes`; a structural allele is a non-nucleotide spelling). Only `<DEL:length>` has a span a
  callset can be read against; every other structural allele is reported `not_assessable`.
- **The hard-region mask is first order.** A site is in or out of GIAB v3.6's low-mappability + segdup
  union (9.9% of GRCh38). The better answer is probabilistic: the chance a variant at this base would
  have been called, from population per-base coverage (gnomAD's genome coverage summaries), weighed
  against the sample's own depth. The wider "all difficult" union (20%) was rejected because it switches
  inference off at both APOE sites and FUT2, which WGS calls well.
- **One gene at a time.** A phenotype over two genes' phenotypes (Lewis = FUT3 × FUT2, warfarin
  CYP2C9 × VKORC1) is not expressible in the format and not attempted here.
- **The indel window is a tolerance, and it says so.** Two spellings that reduce to the same event but
  sit at different anchors are not always the same variant: rs8176719's Ensembl placement
  (`133257520 G>GC`) is a genuinely different event from dbSNP's `133257521 T>TC`, because the flanking
  bases are G and T. The window treats them as one because a reference cache that places an rsID one base
  off is the case it exists for, and because a unique match within 10 bp is a strong signal. Every such
  match is labelled `indel_window` in the report so a reader can see it was not an exact hit.

## Pilot modules

Four phenotype modules are vendored under `just-dna-pipelines/tests/fixtures/phenotypes/`, compiled
strict with the published compiler at test time, and registered locally on the development machine with
`pipelines module register-compiled` (**not published**):

| module | combiner | what it exercises |
|---|---|---|
| `apoe_epsilon` | enumerative | copy of the just-dna-format reference example; the unphased double-het |
| `hfe_compound_het` | enumerative | copy of the reference example; cis vs trans, decided by phase sets |
| `abo_phenotype` | enumerative | five ABO alleles over six sites; the reference genome is O, two indel sites whose spelling varies by source |
| `fut2_secretor` | score-and-bin | three FUT2 alleles; the activity scale is chosen so secretion stays dominant |

Measured on this machine: Anton B/O1 → **Blood group B (III)** and secretor; Livia A1/B → **Blood
group AB (IV)** (her two B markers are `0|1` in one phase set) with ε3/ε3 and wt/wt read from restored
sites; the two other WGS samples O1/O1 → **Blood group O (I)**, one of them H63D/wt.

The fixtures' labels, conclusions, titles and README `## How this works` sections were rewritten in the
report voice ([REPORT_VOICE.md](REPORT_VOICE.md)) on 2026-09-27; their rows and rules still match the
upstream reference examples, and each README says so under *About this copy*.

## Authoring rules (for a phenotype module)

- Define every allele at every defining site explicitly, including the reference-matching one (ABO's `O`,
  HFE's `wt`, APOE's `e3`). `*1` is the only implicit allele the format allows, and this consumer does not
  yet synthesise it.
- Enumerate the diplotypes in `diplotypes.csv` (allele pair → phenotype), or supply
  `allele_function` + `activity_phenotype` for score-and-bin. With score-and-bin, choose the
  `activity_value`s so the bins honour the biology (FUT2: one functional copy must reach the secretor
  bin, since secretion is dominant) and pin that in a test, because an additive scale does not do it by
  itself.
- Author an indel at the left-normalized position a VCF caller writes, checked against the reference
  sequence, and put the phenotype's group in `phenotype` with any subgroup in `conclusion` (ABO:
  `Blood group AB (IV)`, with A2 named in the text), so an unphased callset that cannot resolve the
  subgroup still calls the group.
- Write labels and conclusions for a lay reader ([REPORT_VOICE.md](REPORT_VOICE.md)): the label is the
  result in words, the conclusion starts with it about the reader, and every term (ε4, C282Y) is
  explained in the conclusion that uses it. Put the rule in plain words under `## How this works` in the
  module's `README.md`; the report shows that section after the results, closed.
- A structural or copy-number allele carries its symbolic spelling; the caller reports it not assessable
  from an SNV VCF rather than guessing.

## Tests

- `tests/test_phenotype_caller.py` — the four statuses, phase ambiguity and phase sets, restoration,
  both combiners, the indel window (both spellings of both ABO indels, and the refusal), the parquet
  contract, and a **derived** test that reads each fixture's own candidate list, feeds the exact genotype
  it implies, and requires the module's own phenotype back (runtime ground truth, not magic numbers). The
  score-and-bin test re-bins every pair straight from the authored CSV rather than trusting the caller's
  binning.
- `tests/test_native_module_regression.py` — `module_kind` routing is unchanged for every native module,
  and native annotation is deterministic across runs.
- Fixtures are vendored spec directories (`tests/fixtures/phenotypes/`) compiled at test time with the
  published compiler, so there is no path dependency on a sibling checkout.

## Candidate phenotypes and where the design stops

From the design survey (2026-09-26). Beyond the four pilots, these fit the two combiners with no format
change: CYP2C19 metaboliser status (about 35 star alleles over about 60 sites, enumerated by CPIC in
about 600 diplotype rows, or score-and-bin; `*1` is defined by absence and uncertain-function alleles
give *Indeterminate*), alpha-1 antitrypsin PI*S/PI*Z (enumerative), HbS/HbC (a compound heterozygote
like HFE), and multi-SNP lactase persistence (any-of, several rows).

They do not fit, and are out of scope here:

| case | why |
|---|---|
| RhD | a whole-gene deletion, which a small-variant VCF cannot show; it must render *cannot tell*, never "RhD positive" |
| Lewis (FUT3 × FUT2), warfarin (CYP2C9 × VKORC1) | a phenotype over two genes' phenotypes; not expressible in the format (upstream RM28, parked) |
| G6PD | X-linked; a male's hemizygous call has no diplotype spelling (`haplotype_b` is required) |
| HIrisPlex eye colour | a fitted multinomial model, not a rule; this is where "not PRS" ends |

## Upstream notes

Found while building the pilots, meant for the `just-dna-compiler` consumer inbox
(`docs/CONSUMER_SUGGESTIONS.md`, id from `.claude/triage-state.py --next`). Measure before filing, and
file each as a report with a reproducer.

1. **Filed as S117** (with S120 and S121). Fixed upstream in 0.8 (RM267: the split Ensembl snapshot
   places these insertions on dbSNP's event, and `enrich` withholds a placement two authorities disagree
   on), so the build-side `v1_port/reanchor.py` was retired. Before 0.8 the enricher placed the
   rs8176719 insertion at `9:133257520 G>GC`, where dbSNP, gnomAD and DRAGEN use `133257521 T>TC`; the
   caller's indel window tolerated it either way.

Not yet filed as of 2026-09-27:

2. **No hemizygous diplotype spelling**, which blocks G6PD and other X-linked phenotypes in males.
3. **Cross-gene phenotypes** as corpus evidence for RM28, with the enumerative answer: a table keyed on
   the per-gene phenotypes.
4. **The unlisted-site convention is unstated.** The caller assumes a haplotype carries `ref` at any
   defining site it does not list (the PharmVar/CPIC reading). Ask upstream to state it, or have
   `validate` warn when one gene's haplotypes list different site sets.

## Regression gate for native modules

A phenotype module must not change what any weights- or `pharm_variants`-led module produces.
`scripts/regression_snapshot.py` (Typer `snapshot` / `compare`, baseline under
`data/interim/regression_baseline/`, gitignored) pins, per sample and module: the manifest entry, the
parquet's schema and per-column hashes after a total sort, and the report rows. Run it with the native
modules alone and again beside the phenotype modules (`--with-module`); pass means identical schema,
hashes, manifest counts and report rows, with phenotype calls counted only in
`total_phenotypes_called`. The gate covers `longevitymap` (largest, restoration-heavy), `thrombophilia`
(clinically sharp rows, and the native module most tempting to reroute), `coronary` (the 0.6
annotations join) and `pharmgkb` (the nearest routing neighbour; validate on a sample with rsIDs).
