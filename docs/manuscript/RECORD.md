# Running record for the papers

One entry per result or decision a paper may use, written the day it lands, never reconstructed later from
memory. Each entry says what was run or decided, on what data, what came out, and where it came from (a
commit, a benchmark file, a message). Kept by the reviser seat (`docs/seats/REVISER.md`); it spans rounds.

The record starts on 2026-11-29, when the seat took on writing. Earlier results are in the round folders, their
`changes-from-*.md` files, `benchmarks/` and the git history; they are not copied here.

## 2026-11-29

- **Restoration never treats a quality-filtered call as an absent site** (main f5140aa, lead; GitHub issue 39,
  outside reporter, synthetic data). Before it, a site the caller emitted but the quality filter dropped could be
  restored as homozygous reference. Normalization now keeps the dropped positions beside the parquet
  (`user_vcf_filtered_out_sites.parquet`, normalization version 3) and restoration counts them as emitted,
  RefCall records included; with no such record, restoration is off. Its test fails on the old code and passes on
  the new (commit message). Paper: Supplementary S12, "at sites the caller did not emit", holds as written.
- **Format, compiler and enricher 0.9 and registry 0.35 taken** (main 857d0b7, lead). Both registries
  report registry 0.35.0, format 0.9.0 (correspondence seat). The Ensembl lane's Parquet files still carry
  `chrom, start, ref, alt, id, row_idx` only (read from the cached chr21 file), so the optional Ensembl join adds
  the rsID alone; joining the consequence, ClinVar and frequency tables is RM5, not started and with no date
  (lead, #just-dna-lite > paper). Paper: Section 2 step 4 and the interface paragraph rewritten to say so
  (Paper 1 v0.7, run changes 0092-0094).
- **The public demonstration still accepts uploads**: a session of its web socket hydrates with
  `is_immutable_mode` false and `allow_zenodo_import` true (checked 2026-11-29, as on 11-22 and 11-24).
  Paper: the sentence that uploads are disabled there is not true today; desk #83 holds the choice.
