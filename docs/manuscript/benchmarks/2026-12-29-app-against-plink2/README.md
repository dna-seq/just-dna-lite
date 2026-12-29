# The app's own scoring against the paper's PLINK2 scores (29 December 2026)

**Question.** Section 4.2 compares just-prs 0.10.2 with PLINK2. Does the app, with the just-prs it installs today, give the
same scores?

**What was run.** `PRSCatalog.compute_prs_batch`, the library call the reports, the new web interface and the assistant
tools score through (`annotation/module_prs.py`), with just-prs 0.12.8 at commit beba689d, on the 100 scores and the
genome of Section 4.2 (Anton Kulaga, Zenodo 18370498), chromosomes 1 to 22, absent loci not counted as reference. The older
Reflex interface, which calls the library's `compute_prs`, was not run.

**Compared with** the scores recorded on 11 October 2026 (`benchmark_per_pgs.csv`): PLINK2 v2.0.0-a.6.33 on the PASS
records of the same file, and just-prs 0.10.2. PLINK2 was not run again.

| Records read | Strand correction | Pearson r with PLINK2 | Largest difference | Scores within 0.001 |
|---|---|---|---|---|
| PASS records, as PLINK2 | off | 0.99999996 | 0.049 | 75 of 100 |
| PASS records, as PLINK2 | on (default) | 0.99997 | 1.37 | 49 of 100 |
| After the app's quality filter (default) | off | 0.99996 | 2.11 | 50 of 100 |
| After the app's quality filter (default) | on (default) | 0.99994 | 1.90 | 37 of 100 |

With the correction off, on the PASS records, all 100 scores equal those of just-prs 0.10.2 (largest difference 2.5e-14)
with the same number of matched variants. The correction complements a scoring row whose letters are on the opposite
strand (just-prs issue 16): 6,802 rows in 41 of the 100 scores, which changes 32 scores for this genome.
The app also counts loci absent from a whole-genome VCF as reference by default; that is not in this table (Section 4.2
measures it on the LDL cholesterol scores).

`score_app.py VCF NORMALIZED_PARQUET WORK_DIR THIS_FOLDER` writes `app_scores.csv`; `compare.py THIS_FOLDER` prints the table's numbers.
