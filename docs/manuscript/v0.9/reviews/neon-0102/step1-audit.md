# Step 1 Independent Audit of `paper1-just-dna-lite.md` (v0.9, Abstract & Section 4)

**Checked revision:** `origin/main` commit `38673905` (`docs/manuscript/v0.9/paper1-just-dna-lite.md`).
**Method:** Every number and factual claim in the Abstract and Section 4 (4.0 through 4.6) was checked directly against primary files (`docs/VALIDATION.md`, `docs/ANCESTRY.md`, `docs/validation/*.json`, `docs/validation/*.csv`, `docs/validation/*.md`, `docs/manuscript/benchmarks/**`, `docs/manuscript/v0.9/supplementary/S5_pgs_coverage.csv`, `modules.yaml`, `pyproject.toml`, and `~/.cache/just-prs/`), plus git history where `VALIDATION.md` summarized an earlier run.

---

## (a) Numbers and Facts That Differ From Primary Sources

1. **Section 4.5 (`@rev MV1`, L521) — V6 compared module effects (`1,809` / `1,231` vs `2,020` / `1,442`) [HIGH]**
   - **Manuscript:** *"They cover 1,809 module effects: 1,231 agreed with every score they were compared with, 18 with none and 560 with some."*
   - **Primary source (`docs/validation/production_2026-12-28.json`, all 11 V6 records with `effects_compared > 0`):**
     - `effects_compared` = **2,020** (not 1,809)
     - `effects_all_agree` = **1,442** (not 1,231)
     - `effects_all_disagree` = **18** (matches)
     - `effects_mixed` = **560** (matches; `1,442 + 18 + 560 = 2,020`)
   - **Cause:** Summed only the 8 modules listed under `## Disagreements` in `docs/validation/production_2026-12-28.md`, omitting the 3 modules with zero disagreements (`eyes_ears`: 163/163, `gut_liver_teeth`: 5/5, `skin_looks`: 43/43; +211 effects, all agreeing).

2. **Section 4.6 (`@rev PP1`, L570) — V9 "before" exome >10-point count (`167` vs `168`) [HIGH]**
   - **Manuscript:** *"Before this rule for partial files, the exome showed a percentile for all 231 pairs of person and score that had one from the genome, and 167 of them lay more than 10 points from the genome's."*
   - **Primary source (`b2cce406:docs/validation/v9_giab_2026-12-25.json` and `b2cce406:docs/validation/v9_giab_2026-12-25.md`):**
     - 231 pairs, median move **26.0** (not 25), largest 93.0, **168** moved by >10 points (not 167). (Commit `f4edead` introduced `167`, `25`, and chip >10 `148` vs `149` when editing `docs/VALIDATION.md`.)

3. **Section 4.6 (`@rev PP1`, L570) — V9 "after" counts (`31 of 238`, `Eight of those 31`) double-count `PGS000010` (`25 of 231`, `8 of 25`) [HIGH]**
   - **Manuscript:** *"The chip-like file shows 31 of 238, each with at least 90% of the score's variants. Eight of those 31 still lie more than 10 points from the genome's percentile (at most 37), all in three scores."*
   - **Primary source (`docs/validation/v9_giab_2026-12-25.json`, `people[*].scores`):**
     - Each person has 44 entries for 42 distinct PGS IDs (`PGS000010` appears twice per person, once from `just_dna_seq__coronary` and once as `requested`; `PGS000018` also appears twice).
     - Counting distinct `(person, pgs_id)` pairs (matching *"pairs of person and score"* in the preceding sentence): **231** pairs have a genome percentile, **25 of 231** have a chip-like percentile (6 of the 31 are duplicate `PGS000010` rows), and **8 of those 25** (32.0%, not 8 of 31 = 25.8%) lie >10 points from the genome's percentile (max 37.0, across `PGS000001`, `PGS000002`, `PGS000062`).

4. **Section 4 overview (`@rev ST5`, L387) — *"results inferred this way were compared for six people only"* [HIGH, stale]**
   - **Manuscript:** *"The software can infer the reference genotype where a whole-genome file lists no variant, and results inferred this way were compared for six people only."*
   - **Primary sources:** `v8_giab_benchmark_2026-12-25.json` (6 GIAB people), `v8_pgp_uk_2027-01-02.json` (11 realigned PGP UK people: 2 blood group, 2 eye colour, 7 red hair inferred — at least 7 distinct people, all agreeing), `v8_genom_austria_2027-01-02.json` (23 Austrian people: 2 inferred red-hair answers, both agreeing), and `genom_austria_2015_files_2027-01-02.md` (7,217 inferred report results across 23 Austrian people checked against DeepVariant full files, 7,196 = 99.7% two reference copies). Even for self-reported traits alone, inferred results were compared across three cohorts (40 GRCh38 genomes; at least 15 distinct individuals with inferred trait answers).

5. **Section 4.5 (`@rev MV1`, L517) — Code commits for `production_2026-12-28` (`5995fe50` / `7cad2cc8` vs `c0d3e41b`) [MEDIUM]**
   - **Manuscript:** *"made with the code at commits 75a2273b, 5995fe50 and 7cad2cc8"*
   - **Primary sources:** `docs/validation/production_2026-12-28.md` cites `75a2273b` (V7/V6), `c0d3e41b` (V5), and `7cad2cc8` (all three for 4 modules). `docs/validation/production_2026-12-28.json` records `"code": "75a2273b"` on every V7/V6 record (all 25 modules) and `"code": "c0d3e41b"` on every V5 record (20 modules); neither `5995fe50` (the rebased `main` twin of `c0d3e41b` with identical Python code) nor `7cad2cc8` appears in the JSON.

6. **Abstract (`@rev C2a`, L37), Section 4.1 (`@rev CT2`, L413), & Supplementary S20 (L516) — Stale *"current release"* (`0.3.26` vs `0.3.30`) and `cluster-control` commit (`13d01a4` vs `f162472`) [MEDIUM]**
   - **Abstract L37** calls the 3.5-minute 19-module benchmark *"the current release"* (and Table S7 still lists `v0.3.26`), whereas `pyproject.toml` is at `0.3.30` (cited in Section 4.2 L481) and `modules.yaml` lowered `min_qual` to 15 on 2027-01-02; the 3.5-minute timing was on version `0.3.26` (`13d01a4`, 23 Dec 2026).
   - **Section 4.1 L413 & S20 L516** attribute all four cluster configurations (including the 10-October-modules control: `106.7 s` full, `56.1 s` warm) to `13d01a4`, whereas `docs/manuscript/benchmarks/2026-12-23/cluster-control/result-lines.txt` L10 records `today commit f162472` (20 files changed vs `13d01a4`). Note also 19-module warm peak memory was `3.03–3.12 GB` vs `3.17–3.25 GB` full (binary GiB: `2.89–3.10 GiB`).

7. **Section 4.6 (`@rev PP1`, L570) — V9 exome positions read (`about 130`) and synthetic exome calls (`about 21,700`) state maxima as typical values [LOW–MEDIUM]**
   - `docs/validation/v9_giab_2026-12-25.json`: exome positions read across 7 people = **102–130** (median **122**, mean **117.6**; 130 is the maximum).
   - `docs/validation/v9_giab_2026-12-25.md` L413–421: synthetic exome calls = **20,993–21,704** (median **21,519**, mean **21,458**; 21,704 is the maximum, HG002).

8. **Section 4.6 (`@rev PP1`, L546) — Commit attribution for first two checks omits 2 January 2027 runs [LOW–MEDIUM]**
   - **Manuscript:** *"the first two were run with the code at commit f4edead, of 26 December 2026"*.
   - **Primary sources:** The first check now also includes the 2 January 2027 PGP UK (`6065f72c`), Genom Austria (`0782419b`), and QUAL 15 (`2fa72b1c`) runs.

9. **Minor rounding split (Figure 6 caption L309 vs `2027-01-01-ldl-percentiles/README.md` L8)**
   - Pre-repair A.K. LDL median in `2026-12-28/figure-5-ldl-percentiles.json` is `1.5050` (Figure 6 caption rounds half-up to `1.51`, README rounds half-to-even to `1.50`).

---

## (b) Statements With No Machine-Readable Primary File Openable Locally (Prose-Only or External)

1. **Section 4.3 (`@rev F6`, L497–498):** Reference-distribution audit of 2 September 2026 (`6,117`/`6,977`, `860` withheld, `778` EFO traits, `847` outermost 1% + scale check, `783` all seven, `12` too few variants, `1` undefined spread). HF revision `5570095` is not in the repo or local cache; `~/.cache/just-prs/percentiles/1000g_distribution_audit_summary.json` is a newer 2026-12-25 audit (`7,038` input / `6,185` published / `853` fully removed / `855` affected).
2. **Section 4.2 (`@rev A3h`, L455–459) & S3/S9:** `just-prs 0.10.2` variant-cause breakdown (`92%` multi-allelic in `30 scores`, `8%` third allele in `15 scores`), `0.10.2` per-score runtimes (`0.082`/`0.309`/`0.602 s`), and `0.10.4` 195-score sex-chr CSV live in the external `just-prs` repo (`docs/benchmarks.md`, `benchmarks/results/2026-10-11/`), not locally.
3. **Section 4.4 (`@rev AX2`, L511) & S19:** All five further ancestry models (`86.8%` of `3,329`; `91.8%` / `690 of 752`; `97%` / `535 of 550`; Eastern European non-reference counts; 23 Austrians `17/4/2` and `4` strong; A.K. `0.98` / L.Z. `0.69`; ancient `5.3–7.5` / up to `20`; Neanderthal `1.77%` / `0.09%` / `0.33` / `0.25`) match `docs/ANCESTRY.md` and `docs/ancestry/*.md`, but no machine-readable JSON/CSV result outputs are committed.
4. **Section 4.6 (`@rev PP1`, L566, L576):** QUAL 15 gained-call ranges (`112,000–135,000` British; `210,000–273,000` Austrian) and identical V8 outcomes appear only as prose in `docs/VALIDATION.md` (commit `2fa72b1c`), with no committed JSON/CSV.
5. **Section 4.6 (`@rev PP1`, L572):** HG002 lifted GRCh37 vs GRCh38 PRS comparison (`12` scores, median `5.6`, max `15.7`) appears only in `docs/VALIDATION.md` prose, with no committed JSON/CSV. (Note `VALIDATION.md` L322 also cites `6,960` dropped rows vs `7,314` in `docs/LIFTOVER.md` L142 / Section 5.4.)
6. **Section 4.6 (`@rev PP1`, L580):** Harvard PGP demographics (`38 of 43 describe themselves as White`) appear only in `docs/VALIDATION.md` L176 prose; `v8_pgp_hms_2026-12-25.json` contains no ethnicity/race field.
7. **Section 4.6 (`@rev PP1`, L574):** openSNP cohort metadata (`394` accounts, `332` read and scored, `38–39%` coverage, `median reported IQ = 138`) appear only in `opensnp_scores_2026-12-27.md`, not in `opensnp_scores_2026-12-27.json` (which confirms all correlation rows).
8. **Section 4.6 (`@rev PP1`, L578):** Genom Austria 2015 vs new aggregate totals (`283,745`, `70,745/70,799`, `900/911`, `2,353`, `1,003`/`977`, `693`/`677`, `18`, `20/23`, `6,929`, `7,189`, `28`/`25`/`23`, `7,217`/`7,196`/`14`/`6`/`7`) match `genom_austria_2015_files_2027-01-02.md` with consistent internal arithmetic, and all 61 differing rows match `.csv`, but no raw JSON/script for the aggregate denominators is committed.
9. **Section 4.5 (`@rev MV1`, L523):** Earlier same-day `Thrombophilia 3.0.13` `rs2394251` allele-swap finding matches `docs/validation/finngen_2026-12-28.md` prose; no pre-fix JSON is committed.

---

## (c) Claims Stronger Than Their Source Supports / Missing Caveats / Stale Summaries

1. **Abstract (`@rev C2a`, L35):** *"For each score whose distribution in a reference population has been audited, it reports the genome's percentile..."* — all 6,977 scores were audited, and 860 failed and were withheld (Section 4.3). Should say *"passed our audit"* (matching Section 1.2 L86).
2. **Abstract (`@rev C2a`, L33):** *"with an AI assistant of the researcher's choice"* — Section 3.2.1 L320 specifies skills for Claude Code and Codex.
3. **Section 4 overview (`@rev ST5`, L371, L375, L383):** Stale against 2027-01-01/02 updates:
   - L371 says *"seven tests"* (Section 4 now reports more than seven checks).
   - L375 says *"one genome's median percentile over one trait's models"* (Section 4.2 now checks two genomes across 106 LDL models plus 23 Austrian genomes across 68 models against PLINK2).
   - L383 mentions only Harvard PGP for participant-answer comparisons and says *"Most participants who answered got no result, because their files were converted from the older reference genome and the software then infers nothing."* This omits PGP UK (11 realigned genomes, 100% matched), GIAB (6), and Genom Austria (23), and misattributes 33 of the 94 missing Harvard person-trait cells (15 undecided chrX sex band, 11 `C/T` eye-colour heterozygotes, 5 headerless file, 2 depth-filtered); moreover, a majority of answering Harvard participants *did* receive results for lactase (31/43) and ABO (18/35).
4. **Section 4.2 (`@rev A3h`, L455):** Reports only the `pass_records` comparison of `just-prs 0.12.8` against PLINK2 (`r = 0.99997`, max `1.37`, `49/100` within `0.001` with strand on), omitting the `"After the app's quality filter (default)"` row in `2026-12-29-app-against-plink2/README.md` (`r = 0.99994`, max `1.90` strand on / `2.11` strand off, `37/100` within `0.001`).
5. **Section 4.4 (`@rev AX2`, L511):** Reports non-reference Eastern European array placements (`10` Belarusians, `10` Lithuanians, `10` Czechs, `10` Croatians, `49/51` Russians) without noting that those Human Origins arrays covered only `75,898 / 185,292` sites (`41%`, below the app's 75% gate) and gave probability >0.5 for `0/10` Croatians and `1/10` Czechs (`docs/ANCESTRY.md` L143, L540, L549–550, L567).
6. **Section 4.6 (`@rev PP1`, L576):** States *"every compared record passes the caller's filter and has a depth of at least 10, so the software's quality filter keeps it"* — `modules.yaml` also enforces `min_qual` (20, lowered to 15 on 2027-01-02), which `genom_austria_published_genotypes_2027-01-02.csv` / `.md` neither checks nor records.

---

## (d) What Could Not Be Checked and Why

1. **2 September 2026 `prs-percentiles` audit (`6,117`/`6,977`/`860`/`778`/`847`/`783`/`12`/`1`):** HF revision `5570095` not present locally; local cache holds the 2026-12-25 audit instead.
2. **External `just-prs` repo benchmarks (`0.10.2` variant-cause split `92%`/`8%`, `0.10.2` timings `0.082`/`0.309`/`0.602 s`, `0.10.4` 195-score sex-chr CSV):** Live in `github.com/dna-seq/just-prs`, not vendored here.
3. **Raw outputs behind prose-only markdown records:** Ancestry evaluations (`docs/ANCESTRY.md`), QUAL 15 call-gain ranges, HG002 lifted-vs-GRCh38 PRS comparison, Harvard 38/43 White ethnicity count, openSNP cohort denominators (`394`/`332`/`38–39%`/`138`), Genom Austria 2015-vs-new aggregate totals, and pre-fix `Thrombophilia 3.0.13`.
4. **Genom Austria hair/eye overlap (`L576`: *"a hair or eye colour for two"*):** `v8_genom_austria_2027-01-02.json` omits per-person IDs (`eye_colour_blue_brown: answered=1`, `red_hair: answered=2`), so whether the eye-colour participant is one of the two red-hair participants (2 people) or a third person cannot be verified from the JSON.

---

## (e) Co-Author Comment Cross-Check (`docs/manuscript/v0.8/comments.yaml`)

Items in `comments.yaml` quoting sentences touched by the findings above:
- **`C49`** (`Abstract`, `addressed`): quotes Abstract L37 (`current release ... three and a half minutes`) — item (a) #6.
- **`S3`** (`Abstract`, `addressed`): quotes Abstract L33 (`just-module-creator` / AI assistant) — item (c) #2.
- **`S23` / `C48`** (`Abstract`, `addressed`): anchors Abstract L35 (`has been audited`) — item (c) #1.
- **`C96`** (`4. Benchmarking and Validation`, `addressed`): quotes Section 4 overview (`ST5`) — items (a) #4 and (c) #3.
- **`C108` / `C149`** (`4.3 PGS Catalog Coverage`, `partly`): anchor Section 4.3 L498 (`847`/`783`); `C149` also quotes `ST5` L371 (`seven tests`) — items (b) #1 and (c) #3.
- **`C104` / `C105`** (`4.2 PRS Computation`, `addressed`): anchor `A3h` L455 — items (b) #2 and (c) #4.
- Sections **4.5 (`MV1`)** and **4.6 (`PP1`)** post-date `v0.8/comments.yaml`.

---

## (f) Confirmed Directly Against Primary Files (Summary)

All Table 2 timings/speedups/RAM and 19-module cluster timings (`216.4 s` / `127.4 s`), all Table 3 and `0.10.2`/`0.12.8` PASS-record / 106-model LDL / 23-Austrian PLINK2 percentile numbers, all `S5_pgs_coverage.csv` counts (`6,910`/`76`/`5`/`6,991`, `2,639`, `13`), the 1000G superpopulation LOO (`2,566/2,575 = 99.65%`, `7/9` AMR, `53,526` SNVs), all V7 (`908,417`), V6 pair counts (`25,844/27,221 = 94.9%`), V5 FinnGen/Pan-UKB counts & slopes, all GeT-RM gene-pair counts (`101`, `100/100`, `89/89`, `87/87`), all Table 5 Harvard / PGP UK / GIAB / Genom Austria V8 & 379-genotype counts, all openSNP correlations & CIs, all V9 genotype-agreement (`0` across `6,853`) and `CYP2C19` (`5/7`, `0/14`) counts, and Section 2.1's QUAL 15 GIAB numbers (`182,056` / `4,963`) were verified directly against primary CSV/JSON/Parquet files and match.
