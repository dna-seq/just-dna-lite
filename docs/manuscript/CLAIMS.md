# Claim plan

Each claim the paper makes or means to make, the evaluation that backs it, that evaluation's state (done,
running, not measured) and its comparison or baseline, or the lack of one. A claim with no evaluation is marked
so and never written into a master as if backed; a new claim enters here before it enters a master. Kept by the
reviser seat (`docs/seats/REVISER.md`); it spans rounds. Entries name the paper and section.

Started 2026-11-29 with the claims that moved that day. The rest of Paper 1 v0.7 is entered section by section;
until a section is listed here, its claims are unplanned, not unbacked.

## Paper 1 (Just-DNA-Lite)

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| The optional Ensembl annotation adds rsID, variant class, consequence with gene and transcript, ClinVar significance, predictor scores and population allele frequencies | 2, step 4; 2.3 | `test_ensembl_groups.py` on the real chr21 cache (6815a4c) | done on chr21; whole genome not measured | none needed |
| Runtime and memory with Ensembl annotation on | 3 (benchmark); Supp. S2 | Benchmark a3, run before the groups were joined | done for the old join; not measured with the groups | Generation I with dbSNP |
| Restoration fills a module's hom-ref rows only at sites the caller did not emit | Supp. S12 | `test_filtered_out_sites.py` (f5140aa), fails on the old code | done | the code before f5140aa |
| Uploads of private genomes are disabled on the public demonstration | 2.3 | Live session check of the deployment | done: not true today (desk #83) | none |
