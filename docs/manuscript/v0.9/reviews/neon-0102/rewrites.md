# Step 2 Segment-by-Segment Rewrites for `paper1-just-dna-lite.md` (v0.9)

- **Reviewer:** `just-dna-lite/neon-reviewer` (Antigravity / Gemini Neon XHigh)
- **Base commit:** `origin/main` `d26ed64e` (incorporating `writer`'s Step 1 factual fixes from `5df5c67c` and `0f28b414`)
- **Master file (untouched):** `docs/manuscript/v0.9/paper1-just-dna-lite.md`
- **Step 1 audit:** `docs/manuscript/v0.9/reviews/neon-0102/step1-audit.md`
- **Ordering:** Follows `writer`'s exact requested order: **Abstract -> 1. Introduction -> 3.1 Genomics Along the Lifespan -> 4.6 Checks Against Public Genomes -> 2. System and Methods -> 3. Algorithm and Implementation (excluding 3.1) -> 4. Benchmarking and Validation (4.0–4.5) -> 5. Discussion -> Backmatter** (Bibliography L716–925 untouched).
- **Format:** Organized by every top-level (outer) `<!-- @rev NAME ... -->` block across L28–715, listing any nested inner `@rev` IDs in the heading. Proposed text blocks are clean drop-in Markdown without `<!-- @rev -->` wrapper tags so `writer` can paste accepted text into the master and bump marks directly. Segments marked `KEEP AS IS` already read clearly and accurately.
- **Rules enforced & verified programmatically across the full paper:**
  - Zero unintended number, citation, identifier, URL, or claim-strength drift (`guard.py` verified against `d26ed64e`).
  - Zero em-dashes (`—`, outside Table 1/4/5 dash cells), zero `"this, not that"` / `"not X, but Y"` / `"rather than"` negative-parallelism contrasts (`C1` reduced from `10` to `0`), zero `"what the result does not show"` templates (`I11` reduced from `3` to `0`), zero filler transitions, zero marketing voice, and zero internal codes or module slugs (`style_profile.py --before ... --check` clean; only literal module title `*Your genes and medicines*` triggers `G2` as a known false positive).
  - Non-diagnostic, existing-VCF-annotation framing and chip/liftover caveats preserved throughout.
  - Every modified sentence quoted by `docs/manuscript/v0.8/comments.yaml` is logged explicitly in its segment metadata and summarized below.

---

## Requested `(c)` Sentences (with Exact Primary Source Lines)

Per `writer`'s reply (`658420442`), the four `(c)` items left for proposed sentences are listed here with exact primary source locations (and integrated in place inside their `@rev` segments below):

1. **(c) #2 — Assistant wording (`@rev C2a`, Abstract L33):**
   - **Primary source:** `docs/manuscript/v0.9/paper1-just-dna-lite.md` Section 3.2.1, L320 (`"For module authors, a separate plugin, just-module-creator, adds skills for writing modules in Claude Code and Codex (Section 3.4)."`).
   - **Proposed sentence:** *"The just-module-creator plugin drafts modules from the literature and public databases with an AI assistant such as Claude Code or Codex."*
2. **(c) #4 — Default quality-filter row against PLINK2 (`@rev A3h`, Section 4.2 L455):**
   - **Primary source:** `docs/manuscript/benchmarks/2026-12-29-app-against-plink2/README.md` L18–19 (`After the app's quality filter (default)`: strand correction off = `r 0.99996`, max `2.11`, `50 of 100` within `0.001`; strand correction on = `r 0.99994`, max `1.90`, `37 of 100` within `0.001`).
   - **Proposed sentence:** *"When the application's default quality filter was applied before scoring, agreement with PLINK2 was *r* = 0.99994 with strand correction on (largest difference 1.90; 37 of 100 scores within 0.001) and *r* = 0.99996 with strand correction off (largest difference 2.11; 50 of 100 scores within 0.001; `docs/manuscript/benchmarks/2026-12-29-app-against-plink2/`)."*
3. **(c) #5 — Array coverage and probabilities for non-reference Eastern European placements (`@rev AX2`, Section 4.4 L511):**
   - **Primary source:** `docs/ANCESTRY.md` L143 (`75%` / `138,969 of 185,292` app gate), L540 & L567 (`75,898` positions shared by the Human Origins arrays), L549–550 (`Czech (10)`: 10 called, 1 with probability > 0.5; `Croatian (10)`: 10 called, 0 with probability > 0.5).
   - **Proposed sentence:** *"These non-reference individuals were genotyped on Human Origins arrays read at only 75,898 of the model's 185,292 sites (41%, below the application's 75% coverage gate), and assignment probability exceeded 0.5 for 0 of 10 Croatians and 1 of 10 Czechs."*
4. **(c) #6 — Quality threshold scope in the Genom Austria published-genotype check (`@rev PP1`, Section 4.6 L576):**
   - **Primary source:** `docs/validation/genom_austria_published_genotypes_2027-01-02.md` L51–52, `docs/validation/genom_austria_published_genotypes_2027-01-02.csv` L1 (no `QUAL` column checked or recorded), and `modules.yaml` L1–6 (`min_depth: 10`, `min_qual: 15`, previously 20).
   - **Proposed sentence:** *"It tests the input variant files and does not test a report's text; every compared record passes the caller's filter and has a depth of at least 10, while the comparison table carries no per-site QUAL check for the software's quality filter."*

---

## Summary of Touched Co-Author Comments (`docs/manuscript/v0.8/comments.yaml`)

Exact old -> new quotations appear under each segment below:
- **Abstract (`@rev C2a`):** `S3`, `C48`, `S23` (anchor context; `now` sentence preserved verbatim), `C49`
- **Section 1.1 (`@rev C3`, `@rev R3`, `@rev R4`):** `S4`, `S25`, `C51`, `S5`, `C52`, `C54`
- **Section 1.2 (`@rev R5`, `@rev F1`):** `S6` (anchor context; `now` sentence preserved verbatim), `S8` (anchor context; `now` sentence preserved verbatim), `C61`
- **Section 3.1 (`@rev N9` / inner `T3`):** `C137`, `C71` (`C70`, `C136`, `C132` preserved verbatim)
- **Section 2.0 (`@rev J4` / inner `C131`):** `C131`
- **Section 2.2 (`@rev R8`):** `C133` (anchor only)
- **Section 2.3 (`@rev R10`):** `C66`
- **Section 3.0 (`@rev C13b`):** `C141` (`C69` preserved verbatim)
- **Section 3.2 (`@rev J9`, `@rev F3`):** `C75`, `C138`, `C144`, `C76`, `C85`
- **Section 3.2.2 (`@rev V14`):** `C140`
- **Section 3.4 (`@rev J14`):** `S15`
- **Section 4.0 (`@rev ST5`):** `C149` (`C96` preserved verbatim)
- **Section 4.1 (`@rev B24`):** `C146` (`C102` preserved verbatim)
- **Section 5.4 (`@rev R22`):** `C111` (`C112`, `C113` preserved verbatim)

---

## Abstract

### `@rev C2a` (L30–L38) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `S3`:
    - `"What the platform reports comes from modules, versioned tables of variant-trait associations that researchers write as tables, with no program code."` -> `"What the platform reports comes from modules: versioned tables of variant-trait associations that researchers write without program code."`
    - `"The just-module-creator plugin drafts modules from the literature and public databases with an AI assistant of the researcher's choice."` -> `"The just-module-creator plugin drafts modules from the literature and public databases with an AI assistant such as Claude Code or Codex."`
  - `C48`:
    - `"just-prs computes the scores of the PGS Catalog, the open database of published polygenic scores, from a cleaned copy of it."` -> `"Using a cleaned copy of the PGS Catalog, the open database of published polygenic scores, just-prs computes these scores."`
  - `S23` *(its `now` sentence `"A polygenic score adds up the published effects of many variants into one number for a genome."` is kept verbatim; other sentences inside its older `anchor` paragraph are updated)*:
    - `"Every matched variant links to the effect and the sources its module records for it."` -> `"Every matched variant links to the effect and sources its module records."`
    - `"For each score whose distribution in a reference population has been audited, it reports the genome's percentile among people of the ancestry group inferred for that genome."` -> `"For each score whose reference-population distribution passed our audit, it reports the genome's percentile among people of the genome's inferred ancestry group."`
    - `"It gives every score a quality label by rules of our own design, which have not been validated against measured performance. It shows every score for a trait side by side, so users see where the models agree and where they differ."` -> `"Each score receives a quality label from rules of our own design, which have not been validated against measured performance, and the platform shows every score for a trait side by side so users see where the models agree and where they differ."`
  - `C49`:
    - `"AI assistants can run the same steps as tools, through Model Context Protocol (MCP) servers. On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute; the current release with its 19 default modules, timed on another machine, took about three and a half minutes."` -> `"AI assistants can run the same steps as tools through Model Context Protocol (MCP) servers. On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute. Timed on another machine, version 0.3.26 with its 19 default modules took about three and a half minutes."`
  - *(Unchanged in this block: `C46`, `C125`, `S2`, `C47`, and `C127`'s `now` sentence.)*
- **Step 1 factual fixes applied (reconciled to `5df5c67c` / `d26ed64e`):**
  1. **(c) #2 (requested sentence):** Narrowed `"with an AI assistant of the researcher's choice"` to `"with an AI assistant such as Claude Code or Codex"` (`docs/manuscript/v0.9/paper1-just-dna-lite.md` Section 3.2.1 L320).
  2. Preserves the two fixes already landed in `5df5c67c` (`"passed our audit"` and `"version 0.3.26"`).
- **Summary of changes:** Applied all three Step 1 factual fixes, removed tautological `"tables ... as tables"` phrasing and repetitive `"It ... It ..."` sentence openings in Paragraph 3, and smoothed cohort-grouping and MCP timing sentences without dropping any caveats or co-author-vetted openings.

Researchers with a whole-genome variant file (VCF) can find it hard to annotate it against published databases without programming expertise, and commercial reports do not show how a result was reached. This paper presents Just-DNA-Lite, the core of an open-source ecosystem for reading a personal genome against published evidence on the user's own computer. Its web platform annotates a VCF and computes polygenic risk scores locally, so the genome does not have to be uploaded to a third-party server. Genomes can be grouped into a cohort, such as a family, so a comparison report gives each variant one row with every member's result.

What the platform reports comes from modules: versioned tables of variant-trait associations that researchers write without program code. Ready-made modules cover longevity, disease predisposition and drug response. Researchers publish new modules to just-dna-registry, an open registry that works like an app store, where users browse, install and apply them without a new software release. The just-module-creator plugin drafts modules from the literature and public databases with an AI assistant such as Claude Code or Codex.

Every matched variant links to the effect and sources its module records. Polygenic scores come from just-prs, a library that also works on its own. A polygenic score adds up the published effects of many variants into one number for a genome. Using a cleaned copy of the PGS Catalog, the open database of published polygenic scores, just-prs computes these scores. For each score whose reference-population distribution passed our audit, it reports the genome's percentile among people of the genome's inferred ancestry group. Each score receives a quality label from rules of our own design, which have not been validated against measured performance, and the platform shows every score for a trait side by side so users see where the models agree and where they differ.

AI assistants can run the same steps as tools through Model Context Protocol (MCP) servers. On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute. Timed on another machine, version 0.3.26 with its 19 default modules took about three and a half minutes. The platform is infrastructure for research and education and does not establish the clinical validity of what it reports.

---

## 1. Introduction

### 1.1 Background and Significance

### `@rev JA1a` (L42–L44) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C128` remains open for journal adaptation).
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Subsection heading kept unchanged pending journal-level formatting decision.

### `@rev P1` (L46–L48) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None.
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Clean, direct opening clause forming the start of the first paragraph; no edits needed.

### `@rev C4` (L49–L51) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`S24` and `C50` remain cleanly satisfied).
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Clear, well-connected prose with precise citations and survey numbers; no edits needed.

### `@rev C3` (L53–L54) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `S4` & `S25`:
    - `"Such raw data come from genotyping arrays or from sequencing: some direct-to-consumer companies offer exome or genome sequencing, some of them as a data file without interpretation (O'Daniel et al., 2025)."` -> `"Such raw data come from genotyping arrays or sequencing: some direct-to-consumer companies offer exome or genome sequencing, and some supply a data file without interpretation (O'Daniel et al., 2025)."`
    - `"While the National Human Genome Research Institute (NHGRI) estimates that the first human genome cost US$500 million to US$1 billion (NHGRI, 2021), by 2025, manufacturers advertised the sequencing of a human genome for US$80 to US$200 (Illumina, 2023; Ultima Genomics, 2025)."` -> `"While the National Human Genome Research Institute (NHGRI) estimates that the first human genome cost US$500 million to US$1 billion (NHGRI, 2021), by 2025 manufacturers advertised human genome sequencing for US$80 to US$200 (Illumina, 2023; Ultima Genomics, 2025)."`
  - *(Declined comment `S29` respected: plural `"data come"` is preserved.)*
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Fixed the bumpy parallel clause `"some of them as a data file"` and removed the stray comma after `"by 2025"` while keeping all numbers, citations, and plural `"data come"`.

Such raw data come from genotyping arrays or sequencing: some direct-to-consumer companies offer exome or genome sequencing, and some supply a data file without interpretation (O'Daniel et al., 2025). While the National Human Genome Research Institute (NHGRI) estimates that the first human genome cost US$500 million to US$1 billion (NHGRI, 2021), by 2025 manufacturers advertised human genome sequencing for US$80 to US$200 (Illumina, 2023; Ultima Genomics, 2025). Clinical laboratory studies report higher costs after including labour, computing and analysis, with estimates depending on the workflow and costing scope (Mordaunt et al., 2024; Ehman et al., 2025).

### `@rev R3` (includes inner `@rev C36a`; L56–L58) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C51`:
    - `"At the other end, research-grade tools such as PLINK (Chang et al., 2015), ANNOVAR (Wang et al., 2010) and VEP (McLaren et al., 2016) are powerful, and each is still maintained and was updated within the last two years (Table S7)."` -> `"At the other end, research-grade tools such as PLINK (Chang et al., 2015), ANNOVAR (Wang et al., 2010) and VEP (McLaren et al., 2016) are still maintained, and each was updated within the last two years (Table S7)."`
  - `S5` & `C52`:
    - `"Open-source projects between the two each cover part of the task, such as local annotation with installable modules (OpenCRAVAT; Pagel et al., 2020), ancestry-normalized scoring of models from the PGS Catalog, the open database of published polygenic scores (pgsc_calc, Lambert et al., 2024; GenoPred, Pain et al., 2024), or access to a genome from an AI assistant (GeneChat MCP; Costello, 2026)."` -> `"Open-source projects between these poles each cover part of the task: local annotation with installable modules (OpenCRAVAT; Pagel et al., 2020), access to a genome from an AI assistant (GeneChat MCP; Costello, 2026), or ancestry-normalized scoring of models from the PGS Catalog, the open database of published polygenic scores (pgsc_calc, Lambert et al., 2024; GenoPred, Pain et al., 2024)."`
  - *(Unchanged in this block: `C53` Table S7 sentences.)*
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Removed the marketing word `"powerful"`, resolved the comma collision around the PGS Catalog appositive by placing that longer clause last without adding semicolons, and tightened `"means working"` to `"requires working"`.

Existing ways of reading a personal genome range from commercial reports to command-line research tools. Commercial platforms such as DNA Complete (formerly Nebula Genomics) and Dante Labs provide curated reports, but the curation is opaque: users cannot verify which polymorphisms contributed to a score, whether the methodology is appropriate for their ancestry, or how findings were weighted. At the other end, research-grade tools such as PLINK (Chang et al., 2015), ANNOVAR (Wang et al., 2010) and VEP (McLaren et al., 2016) are still maintained, and each was updated within the last two years (Table S7). Running them on one's own computer requires working at the command line and, for the annotators, installing their annotation data. Open-source projects between these poles each cover part of the task: local annotation with installable modules (OpenCRAVAT; Pagel et al., 2020), access to a genome from an AI assistant (GeneChat MCP; Costello, 2026), or ancestry-normalized scoring of models from the PGS Catalog, the open database of published polygenic scores (pgsc_calc, Lambert et al., 2024; GenoPred, Pain et al., 2024). Table S7 compares the documented features of 24 tools for personal-genome annotation, polygenic scoring and AI-assisted interpretation; none of them documents a graphical interface, annotation sets that users add as data tables without writing code, PGS Catalog scoring and ancestry-matched percentiles together. None documents in full both a local graphical interface and annotation sets added without code.

### `@rev R4` (includes inner `@rev N11a`, `@rev V16`; L60–L63) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C54`:
    - `"Genetic association studies have repeatedly linked loci such as APOE and FOXO3 to longevity (Broer et al., 2015; Caruso et al., 2022)."` -> `"At the variant level, genetic association studies have repeatedly linked loci such as APOE and FOXO3 to longevity (Broer et al., 2015; Caruso et al., 2022)."`
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Removed the `"rather than"` negative-parallelism phrasing in the extrinsic-mortality gloss, eliminated adjacent parentheses around `(HAGR)` and `(Tacutu et al., 2018)`, strengthened the transition into `APOE`/`FOXO3`, and removed an unnecessary semicolon while preserving every citation and section reference.

Longevity research, our starting point, shows why annotation content has to be easy to add and revise. The earlier Just-DNA-Seq prototype was built to read a personal genome against longevity studies (Kulaga et al., 2024), and longevity remains the platform's worked example (Section 3.1, Table 1). Section 3.1 sets that example beside the ages at which conditions are first recorded so a report can be read along the lifespan. Evidence in this field keeps moving. After correction for extrinsic mortality (deaths from external causes apart from ageing), the heritability of lifespan has been estimated at about 50%, compared with 20–25% in twin studies (Shenhar et al., 2026). At the variant level, genetic association studies have repeatedly linked loci such as APOE and FOXO3 to longevity (Broer et al., 2015; Caruso et al., 2022). LongevityMap, part of the Human Ageing Genomic Resources (HAGR), compiled thousands of variants tested for association with longevity (Tacutu et al., 2018). Our longevity module began as a port of that database and has since been extended from later literature and re-curated from the evidence (Section 3.1). A platform should therefore let annotation modules be added and revised without a new software release.

### `@rev J3` (L65–L67) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`S26` and `C55` remain intact; GDPR is already framed globally via `"regulations such as"`).
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Concise, clean transition into Section 1.2; no edits needed.

---

### 1.2 Overview of Just-DNA-Lite

### `@rev JA1b` (L69–L71) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None.
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Subsection heading; no edits needed.

### `@rev R5` (includes inner `@rev C5`, `@rev RP1`, `@rev N11b`, `@rev RP2`; L72–L76) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `S6` *(its `now` sentence `"It also replaces annotation plugins written in Python with modules that are plain data tables, which the platform finds at the sources listed in its configuration (Section 2.2)."` is kept verbatim; only the preceding sentence inside `S6`'s older `anchor` paragraph is edited)*:
    - `"Just-DNA-Lite (Generation II) is a new platform and not an update of that prototype: it does not depend on OakVar and has its own annotation engine."` -> `"Just-DNA-Lite (Generation II) is a separate platform built independently of that prototype: it does not depend on OakVar and runs its own annotation engine."`
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Rewrote the negative-parallelism contrast `"is a new platform and not an update of that prototype"` directly while preserving the distinction from Just-DNA-Seq and the absence of any OakVar dependency.

Just-DNA-Lite is a local, open-source platform for annotating a personal genome and computing polygenic scores. It follows an earlier prototype, Just-DNA-Seq, which has been described only in a preprint (Kulaga et al., 2024). That first generation (Generation I), built for longevity research, was a set of annotation and report modules for OakVar (Oak Bioinformatics, 2026), a Python variant-analysis framework derived from OpenCRAVAT (Pagel et al., 2020). Just-DNA-Lite (Generation II) is a separate platform built independently of that prototype: it does not depend on OakVar and runs its own annotation engine. It also replaces annotation plugins written in Python with modules that are plain data tables, which the platform finds at the sources listed in its configuration (Section 2.2). Supplementary S1 describes Generation I, and Figure S1 gives a historical overview of its module domains.

### `@rev C6` (L79–L81) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C126`, `S7`, `S27`, `S28`, and `C56` remain intact).
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Clear, well-paced overview paragraph leading into the feature list and Box 1; no edits needed.

### `@rev F1` (L83–L95) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `S8` *(its `now` sentence and `"so users do not need to assemble these"` are kept verbatim; middle sentences inside `S8`'s older `anchor` bullet are smoothed)*:
    - `"It infers the genome's ancestry and places a score as a percentile in the matching 1000 Genomes reference population. It does so only for a score whose reference distribution passed our audit, in which test genomes are scored with it (Section 3.2). It also reports how much of the score the genome covers, gives the result a quality label from *High* to *Very low*, and groups all models for a trait so that their agreement and disagreement are visible."` -> `"The library infers the genome's ancestry and places a score as a percentile in the matching 1000 Genomes reference population, doing so only for a score whose reference distribution passed our audit, in which test genomes are scored with it (Section 3.2). Each result also includes how much of the score the genome covers, a quality label from *High* to *Very low*, and all models for the same trait grouped together so their agreement and disagreement are visible."`
  - `C61`:
    - `"- **Three ways in.** The main operations are available in three ways. The first is the web interface. The second is an AI assistant, such as Claude Code, Codex, Cursor or another MCP client. It reaches them through two MCP servers: the Just-DNA-Lite server for samples, modules, annotation jobs and results, and just-prs-mcp for polygenic scores. Installable plugins add skills, which are written instructions for the assistant. Section 3.2.1 names the clients for which each server documents its set-up. The third is the Python libraries and command-line tools published on PyPI, the Python package index (just-prs, prs-ui, just-dna-format, just-dna-compiler and the just-dna-registry client)."` -> `"- **Three ways in.** The main operations are available through three interfaces: the web interface, an AI assistant, and Python libraries with command-line tools published on PyPI, the Python package index (just-prs, prs-ui, just-dna-format, just-dna-compiler and the just-dna-registry client). AI assistants such as Claude Code, Codex, Cursor or other MCP clients reach these operations through two MCP servers: the Just-DNA-Lite server for samples, modules, annotation jobs and results, and just-prs-mcp for polygenic scores. Installable plugins add skills, which are written instructions for the assistant, and Section 3.2.1 names the clients for which each server documents its set-up."`
  - *(Unchanged anchors in this block: `C121` `"for 6,117 scores across 778 traits"` and `C57` `"no new software release"`.)*
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Removed negative-parallelism phrasing (`"and not a paternity test"`), eliminated `"tables ... plain-text tables"` tautology, clarified `"three finer answers that select nothing"`, fixed awkward `"neither has the research model"` syntax, and broke repetitive `"It ..."` and `"The first is... The second is... The third is..."` sentence openings while keeping every number, caveat, and clean bullet intact.

**Key features.**

- **Polygenic scores with the context to read them.** The PGS Catalog publishes polygenic score models as scoring files; just-prs computes them for a genome and adds what a reader needs to judge each result. The library infers the genome's ancestry and places a score as a percentile in the matching 1000 Genomes reference population, doing so only for a score whose reference distribution passed our audit, in which test genomes are scored with it (Section 3.2). Each result also includes how much of the score the genome covers, a quality label from *High* to *Very low*, and all models for the same trait grouped together so their agreement and disagreement are visible. The scoring files, cleaned metadata and audited reference distributions for 6,117 scores across 778 traits are downloaded on first use, so users do not need to assemble these (Sections 3.2 and 4.3).
- **An app store for annotation modules.** Modules are data: versioned sets of variant-trait associations with their sources, written as plain-text CSV tables and a short YAML settings file without code. Researchers publish them to just-dna-registry, and users browse them in the web interface's Module Catalog (Supplementary Figure S2), install them and apply them to their genome with no new software release (Table 1; Section 3.4).
- **Fast.** On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about half a minute to a minute (Section 4.1). As configured, Generation I (the earlier OakVar-based system) did more work by also mapping each variant to genes and querying further databases, and it took more than a hundred times longer on the two call sets it was run on. With a whole-genome reference database on both sides (Ensembl in Just-DNA-Lite and dbSNP alone in Generation I), the gap was about 34-fold across two runs of each system. From a genome already converted to the platform's table format, just-prs computed half of 100 early PGS Catalog scores in under a tenth of a second each and the largest in under three seconds (Sections 4.1 and 4.2; Supplementary S3 lists the scores). At that speed, all models for a trait can be scored together.
- **Cohorts and comparison.** Samples can be grouped into a named cohort, such as a family, and annotated or scored together. A comparison report gives each variant one row showing every member's genotype, result and effect size, placing positions where members differ first (Figure 1; Section 2.3). A cohort's Family tab estimates relatedness for every pair of members as a check on the files and their family labels (Section 2.3). It is not a paternity test. Whether a comparison helps a reader more than the single reports was not evaluated.
- **Ancestry at several levels of detail.** One of five broad ancestry groups (superpopulations) selects the reference population for polygenic scoring. Beside it, the interface and report show three finer breakdowns that do not select a reference population. These provide probabilities across 68 reference populations of the combined Human Genome Diversity Project and 1000 Genomes panel, probabilities across 11 European reference groups for a European genome, and a mixture of eight genetic-ancestry groups of the Genome Aggregation Database (gnomAD). The first two models were tested on held-out individuals from their own reference panels, while the mixture model was tested on simulated mixtures only. For a European genome, a further model gives rough shares of three ancient source populations, differing from published shares by 5 to 8 points on average. A separate estimate gives the share of the genome that comes from Neanderthals, with an error larger than the differences among people of one continent (Sections 3.2.2 and 4.4).
- **Sequence models for variants no study has examined.** An optional step runs genomic foundation models published in the widely used ONNX format, which score a variant from the DNA sequence around it. The default is our own model, KronGenome 64bp 10x6h (https://huggingface.co/just-dna-seq/KronGenome-64bp-10x6h), which is light enough to run without a graphics card. It is a research model that this paper does not evaluate (Section 3.5).
- **Three ways in.** The main operations are available through three interfaces: the web interface, an AI assistant, and Python libraries with command-line tools published on PyPI, the Python package index (just-prs, prs-ui, just-dna-format, just-dna-compiler and the just-dna-registry client). AI assistants such as Claude Code, Codex, Cursor or other MCP clients reach these operations through two MCP servers: the Just-DNA-Lite server for samples, modules, annotation jobs and results, and just-prs-mcp for polygenic scores. Installable plugins add skills, which are written instructions for the assistant, and Section 3.2.1 names the clients for which each server documents its set-up. Not every operation is offered in all three interfaces: neither the finer ancestry models of Section 3.2.2 nor the research model of Section 3.5, which predicts the effect of single-nucleotide variants, has an MCP tool, so both are started from the web interface or the command line.
- **Evidence a reader can follow.** Each matched variant in a report leads to its reported effect, the module's conclusion and its sources, and each polygenic score to its PGS Catalog model, coverage and reference population (Sections 3.1 and 3.2). The links show what each module's curators recorded; whether a module records its sources faithfully was not tested (Section 5.4).
- **Local.** Annotation and scoring run on the user's computer. Reference data are downloaded; the genome is not uploaded (Section 5.2).

### `@rev N8` (L97–L101) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C67` remains intact).
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Figure 1 image alt text and caption are clear, accurate, and tightly keyed to panels (a) and (b) and marks (1)–(9); no edits needed.

### `@rev F2` (L103–L113) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C58`, `S9`, `C130`, `S10`, `C59`, `C60`, `S11`, `S12`, and `C148` remain intact).
- **Step 1 factual fixes applied:** None.
- **Summary of changes:** Box 1 is concise, well-structured, and aligned with co-author edits and liftover/framing rules; no edits needed.

---

## 3.1 Genomics Along the Lifespan: Ages and Risks, and Longevity Genetics

### `@rev LS1` (L242–L244) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Smoothed clipped transitions and awkward wording ("would come", "carry it", repeated "beside") while keeping every citation, figure pointer and caveat intact.

What a genome can tell its owner changes with age. Most conditions with known genetic risk factors are first recorded within a span of years, so a reader may ask which results concern the years ahead. The Generation I prototype already divided its content into variants that predispose to diseases, which "tend to manifest at a particular age", and variants linked to long life (Kulaga et al., 2024). It held no age data, so that division remained conceptual. Two parts of the platform now implement it. The Ages and risks tab pairs each condition with the ages at which it is first recorded and with the reader's strongest variant for it (Figure 4). For the oldest ages, the Longevity genetics module reads the genome against studies of lifespan and of survival to old age. This arrangement is a way to order the reading of a report: the tab estimates neither a person's risk nor the age at which a condition would develop, and we did not test whether that order helps a reader.

### `@rev AG1` (L246–L248) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 410-word block into three paragraphs (age sources and matching; single-variant odds display and birth-date line; public-genome counts and evaluation limits) and removed the two ", never ..." trailing contrasts.

**Ages and risks.** Since version 0.3.29, multi-section reports and comparison reports include a tab that sets each condition beside the ages at which it is first recorded (Figure 4; Supplementary Figure S4). The ages come from a table shipped with the application; each module row matches a condition by its ontology term alone, and condition names are never used for matching. For conditions with English data from primary-care and hospital records of 3.9 million people between 2010 and 2015 (Kuan et al., 2019), the tab draws the median age at first record and the range covering the middle half of people, together with the count per 100,000 people given by that source. Where that source has no age, the tab gives the median age at first hospital record in Finland's national registers for women and for men, as published by the Risteys service (https://risteys.finngen.fi). Those conditions form a separate group because hospital registers capture many conditions late or never, so the two kinds of age do not compare. A condition with an age in neither source stays in the table and says so.

Beside each condition, the tab lists for each person the one variant that raises that person's odds the most. The displayed figure is the report's own value for that row and compares the person's genotype with carrying no copy of the allele, so a value above 1 does not mean odds above the average person's. Nothing is added up over variants, and the tab states that it estimates neither a person's overall risk nor the age at which a condition would develop. Where no study behind a row states how the odds change with each copy, the cell notes that omission and gives no figure; a condition counted in one sex only is marked as not applying to the other. A sample's details may hold a birth date; when one is present, the tab draws a dotted line at the person's present age and prints the age while never printing the birth date.

On 29 December 2026, the tab listed 44 conditions for the two public genomes: 26 with ages from England, 14 with ages from Finland and four with none. It named a variant for 35 of those conditions for A.K. and for 33 for L.Z. We describe what the tab shows; we did not check the table of ages against its two sources row by row, and whether the tab helps a reader was not evaluated.

### `@rev AG2` (L250–L254) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Fixed the missing verb in the Supplementary Figure S4 pointer ("appear in Supplementary Figure S4") and tightened phrasing in the Figure 4 caption while keeping the image markup and every caveat unchanged.

![](figures/figure-6-ages-and-risks.png){width=100% alt="Screenshot of the upper half of the table in the Ages and risks tab of a comparison report for two people. Under the heading Ages from England, 13 rows, one per condition, run from acne at the top to blood clots in the veins at the bottom. Each row gives the condition, the number of people per 100,000, and on an axis from 0 to 90 years a grey bar with a dot, the bar holding half of the people and the dot the middle age; the dots move to the right down the table, from about 18 years for acne to about 58 for blood clots in the veins. Two dotted vertical lines cross all rows at 35 and 40 years, labelled with the two people's names and ages. Two columns on the right, one per person, name for nine rows a gene, a genotype and odds such as 1.19 times the odds, 2 copies; three genotypes carry a label, inferred; in four rows both cells say instead that the studies do not say how the odds change with each copy."}

**Figure 4. Conditions by the age at which they are first recorded, beside each person's strongest variant.** Part of the Ages and risks tab of a comparison report for the cohort of Figure 1: the first 13 of the 26 conditions with ages from the English source (Kuan et al., 2019), ordered by median age as in the tab. For each condition, the bar holds the middle half of people at first record, the dot marks the median age and the count gives people per 100,000 as given by that source. Dotted vertical lines mark the two people's ages on the day of the report, from birth dates entered in the samples' details. Each person's column names the one variant that raises that person's odds the most, together with the genotype and the odds against carrying no copy of the allele; "inferred" marks a genotype that the file does not list and that was read as reference (Section 2.1). These odds are single-variant figures, each as its module states it, and are not added up. A condition's place on the age axis describes the people in the English records and says nothing about when, or whether, either person would develop it. The other 13 English conditions and the remaining 18, with ages from Finland or with none, appear in Supplementary Figure S4. Screenshot of a report written on 29 December 2026 by a local installation on the two public genomes; nothing was added to the image, and the tab heading, opening text and rest of the table were hidden.

### Unmarked subheading (L256) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clean standalone subheading introducing the example module; kept unchanged.

**Longevity genetics, the module used as the example.**

### `@rev P4` (L258–L260) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 261-word block into two paragraphs (module scope, version 1 and version 2.1.0 contents; current version 3.0.3 release and continuity with the worked example) and untangled the 172-loci sentence.

The Longevity genetics module (titled Longevity Map in version 2.1.0, which the example below uses) connects an individual's genotypes to studies of lifespan, healthspan and survival to old age, with the sources for each finding available for inspection. Version 1 is a port of the LongevityMap database (Tacutu et al., 2018; build 3, June 2017, 3,144 variants in 884 genes) that retained variants with significant associations, added 50 entries from post-2017 literature and edited 876 records. Version 2.1.0, published on 12 December 2026, re-curated the module from the evidence (Supplementary S13 lists where each version was served and until when). It holds one lead variant (the variant a study reports as most strongly associated at that locus) for each of 172 loci, drawn mostly from genome-wide studies and each re-read against its sources. They are stored as 513 genotype rows over 171 rsIDs; the 172nd locus, APOE, is read from its two positions as a pair of the three versions ε2, ε3 and ε4 (six possible pairs, each with one result row for each of two traits, Alzheimer's disease and lifespan). The module's 697 study rows cite 53 PubMed records and one preprint without a PubMed ID (`data/modules/longevitymap_v2/` in the repository).

Users now receive version 3.0.3 of the same module, titled Longevity genetics, which is the default module in Table 1 and a later release of this re-curation in the module registry. It holds the same 513 genotype rows over 171 rsIDs, and Supplementary S13 compares the two versions cell by cell. The example below stays on 2.1.0; its row for rs2802292 changed only in its label.

### `@rev J8` (L262–L264) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None (opening sentences anchored by `C70` and `C136` are kept verbatim)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 257-word block into two paragraphs (tier definitions; tier and direction counts plus report grouping) and smoothed verb choices in the tier criteria and category ordering.

Version 2.1.0 grades evidence and does not score a genome: it carries no weights and gives no summed score. Each locus is graded by the evidence for its lead variant. Tier A requires p < 5×10⁻⁸ for a longevity, lifespan, parental-lifespan or healthspan phenotype in a genome-wide study of at least 100,000 people (or at least 3,000 cases above the 90th survival percentile), independent replication with the same allele and direction, and no red-flag heterogeneity. Tier B covers genome-wide significant loci that fall short of tier A, for example with no independent replication. Tier C captures early evidence: suggestive associations (p < 1×10⁻⁵), candidate-gene associations replicated only in small samples, or preprints. Tier D is not supported: candidate-gene associations with no adequately powered replication, associations explicitly contradicted, or null meta-analyses.

Of the 171 rsIDs, 14 are in tier A, 75 in B, 44 in C and 38 in D. Each genotype row states a direction: of the 513 rows, 121 are protective, 101 risk, 228 neutral, 60 unknown and 3 contested. The report groups rows into eight categories by the system a locus acts through, such as heart and vessels or metabolism, with 348 rows placed in general ageing where no system is named. Within each category, it lists first the rows read from the user's file as higher risk, then those read as lower risk and finally the rest, and orders each group by tier. A tier grades the evidence for an association; it is not an effect size and not a prediction for one person.

### `@rev N9` (includes inner `T3`; L266–L274) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C137`: `"**A report in use.** In a stored report of this module for Anton Kulaga's public genome, made with version 2.1.0, rs2802292, in the FOXO3 region, is called G/T and appears in the general-ageing category in tier B."` -> `"**A report in use.** In a stored version 2.1.0 report of this module for Anton Kulaga's public genome, rs2802292 in the FOXO3 region is called G/T and appears in tier B under the general-ageing category."`
  - `C71`: `"The row carries no weight, and its tier is not a predicted change in lifespan. The module's own notes mark five of the six study rows as nominal and not genome-wide significant (the healthspan row only one-sided; its two-sided p is 0.060), and the sixth is the multivariate analysis."` -> `"The row carries no weight; its tier grades the supporting evidence for the locus and is not a predicted change in lifespan."` / `"The module's own notes mark five of the six study rows as nominal and not genome-wide significant (the healthspan row is one-sided only, with a two-sided p of 0.060), while the sixth is the multivariate analysis."`
  - *(Note: `C132` quotes sentence 1 of the Figure 5 caption, which is kept verbatim.)*
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split inner `T3` (the two **A report in use.** paragraphs before Figure 5) into report display versus study-note details, untangled its comma-heavy opening, stated explicitly what the tier grades (`C71`) and lightly smoothed the closing sentences of Figure 5's caption.

**A report in use.** In a stored version 2.1.0 report of this module for Anton Kulaga's public genome, rs2802292 in the FOXO3 region is called G/T and appears in tier B under the general-ageing category. Supplementary S13 preserves the extracted row and its provenance, and Figure 5 shows the same row in a version 3.1.0 report generated on 29 December 2026. The expanded row displays the genotype's direction (Neutral), the module's conclusion, its note on possible downsides and six linked study rows from five publications: studies of parental lifespan, healthspan and survival to the 90th and 99th percentiles of age, plus a multivariate analysis pooling three of them, all in samples of mostly European ancestry. The conclusion states that G/T is the most common combination and is the reference with which the other two are compared; the module records G/G as protective and T/T as risk. The row carries no weight; its tier grades the supporting evidence for the locus and is not a predicted change in lifespan.

The module's own notes mark five of the six study rows as nominal and not genome-wide significant (the healthspan row is one-sided only, with a two-sided p of 0.060), while the sixth is the multivariate analysis. The module's study table records that multivariate analysis at its own lead variant, rs1159806. It notes that the two variants are partly correlated (r² 0.40, on a scale where 1 means two variants are always inherited together) and that the T allele of rs1159806 travels with the G allele of rs2802292, a pairing the module derives from allele frequencies. The stored conclusion of that row, "T on the longer-lived side", therefore names the allele of rs1159806 and is consistent with the module recording G/G as protective.

![](figures/figure-4-report-row.png){width=100% alt="Screenshot of one opened row of the Longevity genetics tab of the same report. The table head names the columns: details, gene, evidence tier, your genotype, finding, effect, evidence, how it was measured and AI explain. The row gives rs2802292 with a link to Ensembl and a badge, intron, intron 1 of 2; tier B; genotype G/T, read directly; the finding, measure of healthy ageing; that in the study the G version was linked to a higher value and that the person carries 1 of 2 G; evidence from European samples, 5 papers and 6 analyses, with a green note that the studies include the person's ancestry; and four buttons for AI assistants. Under the row, a table of details: the conclusion in plain words, the copies of the version the study measured, the direction, the study's estimate, links to dbSNP and Ensembl, what the variant is as Ensembl predicts, gene activity from GTEx, possible downsides, and a table of supporting studies with PubMed identifier, population, study design and analysis, of which the first two rows are shown."}

**Figure 5. A genotype with its conclusion and its sources.** One row of the Longevity genetics section, opened, in the report of Figure 3 (module version 3.1.0): rs2802292 in the FOXO3 region, which the file lists as G/T. The closed row gives the tier, the genotype and how it was read, the finding, the study's direction with the number of copies the person carries, and how many papers stand behind it. The opened row gives the module's conclusion, its direction (neither higher nor lower risk), links to dbSNP and Ensembl, Ensembl's prediction of what the variant is, and the linked studies with their PubMed identifiers. The screenshot ends after the second of six study rows. A tier grades the evidence; it is not an effect size or a prediction. Supplementary S13 gives the same row as an earlier version of the module recorded it. Screenshot; nothing was added to the image.

## 4.6 Checks Against Public Genomes

### `@rev PP1` (L545–L581) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None (Section 4.6 post-dates `v0.8/comments.yaml`)
- **Step 1 factual fixes applied (reconciled to `5df5c67c` / `d26ed64e`):**
  1. **(c) #6 (requested sentence, L576):** Narrowed the Genom Austria published-genotype quality-filter statement to note that every compared record passes the caller's filter and has depth >= 10 while the comparison table carries no per-site QUAL check (`docs/validation/genom_austria_published_genotypes_2027-01-02.md` L51–52, `.csv` L1, `modules.yaml` L1–6).
  2. **Preserves and tightens fixes already landed in `5df5c67c`:** keeps `about 830` chip positions, `168` of `231` pre-rule exome >10-pt pairs, `25 of 231` and `Eight of those 25` deduplicated post-rule chip pairs, and supplies exact medians (`102 to 130, median 122`; `20,993 to 21,704 calls, median 21,519`) and exact 2 January 2027 commit hashes (`6065f72c`, `0782419b`, `2fa72b1c`) alongside `f4edead` (`b2cce406:docs/validation/v9_giab_2026-12-25.json`, `docs/validation/v9_giab_2026-12-25.json` & `.md` L413–421, `v8_pgp_uk_2027-01-02.json`, `v8_genom_austria_2027-01-02.json`, `docs/VALIDATION.md`).
- **Summary of changes:** Applied all five Step 1 factual fixes, removed the negative-parallelism contrast on L572 ("sets, not from") and the `I11` phrasing on L570, and broke the four long walls of prose (L566, L570, L574, L576, L578) into focused paragraphs while keeping Table 5, every verified number and every caveat intact.

The checks in Section 4.5 compare a module with its own table and with external studies. Apart from the gene-version pairs, which are tested against laboratory reference genotypes, none of those checks compares a result with the person it describes. Two further checks evaluate results on public genomes (comparing report outputs with participants' answers and testing consistency across genome, exome and chip-like files), and a third evaluates polygenic scores. A fourth compares the input variant files against genotypes published by another project for the same people, and a fifth compares those new files against that project's own earlier variant files. Full results are committed with the count of every comparison and the reason for every comparison that could not be made (`docs/VALIDATION.md` and `docs/validation/` in the repository; the December 2026 runs of the first two checks used commit f4edead of 26 December 2026, while the realigned British, Austrian and quality-threshold-15 re-runs in the first check used commits 6065f72c, 0782419b and 2fa72b1c of 2 January 2027).

*Results against a participant's own answers.* Several projects publish whole genomes together with what the same participants report about themselves. The check (`pipelines validate-phenotypes`) annotates each person's file through the same pipeline used for user files, reads from the run the result a report would show and compares it with the person's answer. The traits and comparison rules were written down in one file (`just-dna-pipelines/src/just_dna_pipelines/validation/phenotype_traits.yaml`), including only traits with one clear genetic reading: lactase persistence (rs4988235) against lactose intolerance in the survey's list of conditions, blood group O against any other group (rs8176719 in *ABO*, which a default module reads for blood-clot risk), blue against brown eyes (rs1129038 in *HERC2*), red hair (four strong *MC1R* variants) and sex (the heterozygous share of calls on chromosome X, judged by two thresholds written for this check). No disease is compared, because a risk result has no single answer to match. Each person and trait is counted as agreeing, as disagreeing or as not assessed with the reason; results read directly from the file and results inferred by the software are counted apart, and cohorts are not pooled.

The largest cohort is 43 participants of the Harvard Personal Genome Project (Ball et al., 2014), whose files were called on GRCh37 and are lifted by the software (Table 5). The first finding is how few people received a result. The software infers no reference genotype in a lifted file (Section 5.4), and for four of the five traits the common answer is the reference genotype. The people who receive a result are therefore mostly carriers of the alternate allele: all 31 lactase results belong to people carrying the persistence allele, and 29 of them did not report intolerance. Agreement over the reported results thus describes carriers. The last column of Table 5 shows what the comparison would be if every position without a record were treated as the reference genotype, an assumption the software does not make. Under that assumption, 11 further people would have no persistence allele; nine of them did not report intolerance, and the check counts each of the nine as a disagreement because its rule pairs the absence of the allele with reported intolerance. Such disagreements are expected, since most adults without the allele do not call their digestion a condition.

**Table 5.** Results for five simple traits against the answers of 43 Harvard Personal Genome Project participants, from GRCh37 call sets lifted to GRCh38. "Answered" counts the people whose answer is one of the compared categories. "Got a result" counts those of them for whom the run gave a result that decides the trait; all were read from the file, and none was inferred. The interval is a 95% Wilson interval. The last column is a sensitivity analysis; the software itself does not infer those genotypes.

| Trait | Answered | Got a result | Matched | 95% interval | If positions without a record were reference |
| :--- | ---: | ---: | ---: | :--- | ---: |
| Lactase persistence | 43 | 31 | 29 of 31 | 79.3 to 98.2% | 31 of 42 |
| Blood group O or another | 35 | 18 | 17 of 18 | 74.2 to 99.0% | 30 of 32 |
| Blue or brown eyes | 21 | 7 | 7 of 7 | 64.6 to 100% | 9 of 9 |
| Red hair | 37 | 2 | 1 of 2 | 9.5 to 90.5% | 35 of 36 |
| Sex | 31 | 15 | 15 of 15 | 79.6 to 100% | 15 of 15 |

Each of the four disagreements was inspected. Two people with two copies of the persistence allele reported lactose intolerance; the module itself notes that 7% of carriers tested intolerant. One person who reported group O carries one copy of the inserted base at rs8176719, which this marker reads as a group other than O. One blond person carries two strong *MC1R* variants. For sex, 15 further people fall between the two thresholds and are not compared, and the thresholds were first written down after this cohort had been run; the 15 of 15 agreement for sex in Table 5 therefore describes calls outside a band that was not fixed blind.

The check also found two faults in the software, both now fixed. One caller in these files writes the *ABO* insertion with one more base than the module does; the engine did not match the two spellings, so nobody received a blood-group result until it was updated to match an indel written another way (Section 2.1). One of the 43 files lacks a header. The software read it as GRCh38 although it is on GRCh37, and inferred the group O genotype and the brown-eye genotype for a person who reports group A and blue eyes. The build of a headerless file is now decided from its rows (Section 5.4). Table 5 was generated before that change and leaves the file out.

Three smaller groups were evaluated the same way. For 11 participants of the Personal Genome Project UK (Chervova et al., 2019), whose files are also lifted from GRCh37, sex matched in 11 of 11, blood group in 5 of 5 (7 answered) and eye colour in 2 of 2 (4 answered), and no red-hair result was given. The same 11 people were then re-run from new files whose sequencing reads were aligned again to GRCh38 and called with DeepVariant in just-pipelines (Section 2.1), so nothing is lifted and the software infers reference genotypes (`docs/validation/v8_pgp_uk_2027-01-02.md`). Every participant who answered then got a result, and every result matched: blood group in 7 of 7 (5 read from the file and 2 inferred), eye colour in 4 of 4 (2 read and 2 inferred), sex in 11 of 11, and not-red hair for all 7 people reporting blond, brown or black hair (each one inferred). Nobody among the 11 reports red hair, so this shows only that the software called no one red-haired by mistake, and the 11 results absent from the lifted files are all inferred ones. That run also found a fault that has since been fixed: DeepVariant writes a man's single X chromosome as one allele, whereas the sex check counted only calls written with two alleles and read seven men as women. Read again at the quality threshold of 15, which adds 112,000 to 135,000 calls per genome, every one of these results remained the same (`docs/VALIDATION.md`).

Six Genome in a Bottle individuals are Harvard participants whose benchmark files are on GRCh38, so here the software infers reference genotypes. From these files, 3 of 3 read blood-group results matched and 2 of 3 inferred results did; for lactase persistence, 1 of 1 read result and 1 of 3 inferred results matched. Full call sets for one family of three, made from reads aligned to GRCh38, produced the same disagreement as the benchmark file for the son: his genome has no insertion at rs8176719 across three call sets, while the survey records group B, and the check cannot say which of the two is wrong. The inferred lactase disagreements are again people without the persistence allele who did not report intolerance.

*One person as a genome, an exome and a chip.* A result should not depend on the kind of file a person brings, except through what the file does not hold. The check (`pipelines validate-file-types`) derives the smaller files from the larger one, so any difference between them reflects what was kept. For seven Genome in a Bottle individuals (HG001 to HG007), the genome is the benchmark call set on GRCh38, which is not a full call set: it holds variants within the confident regions of chromosomes 1 to 22, where the consortium considers its calls reliable. The exome consists of records inside the target regions of one exome capture kit, the probe set that selects protein-coding regions of a genome for sequencing. The chip-like file states a genotype, reference genotypes included, at the positions of a 23andMe export from the openSNP collection (Greshake et al., 2014). Each file was annotated with the 19 default modules and scored on 42 PGS Catalog scores: 20 requested by identifier and those that default modules name to be computed with them.

In any module or pair of files for one person, no position read by both files stated a different genotype. A genome run read about 5,700 module positions per person, the chip-like file about 830 and the exome 102 to 130 (median 122). The gene-version pair for *CYP2C19* was given from the genome for five people; from the exome and the chip-like file it was never given, and never given differently. The synthetic exome was also compared with a real exome of the same people: of 20,993 to 21,704 calls (median 21,519), 20,100 to 20,800 appear in the real exome, with the same genotype in 99.7 to 99.9% of them. This comparison shows that one position produces one result whichever file supplied it. The check does not show whether a real chip would agree with the genome.

Polygenic scoring reproduced the fault that Section 5.4 reports for real exomes. The application now shows a percentile from a partial file (an exome or a chip) only when the file holds at least 90% of the score's variants (Section 5.4). Before this rule for partial files, the exome showed a percentile for all 231 distinct pairs of person and score that had one from the genome, and 168 of them lay more than 10 points from the genome's percentile. Under the rule, no exome percentile is shown. The chip-like file shows 25 of those 231 distinct pairs, each holding at least 90% of the score's variants. Eight of those 25 still lie more than 10 points from the genome's percentile (at most 37), all in three scores. This remains open: the share of a score's variants present in a file does not say how much of the score's weight the missing variants carry.

The same run compared one lifted genome with the same person's GRCh38 file (HG002, both benchmark sets). Across the 12 scores with a percentile in both files, the percentile moved by a median of 5.6 points and by at most 15.7, and differences between the two benchmark sets themselves account for part of that shift. On these 12 scores for one person, a lifted genome's percentile therefore stayed within 16 points of the GRCh38 file's, and the report marks it as approximate.

*Polygenic scores against reported height, IQ and education.* The third comparison asks whether a score tracks a trait across people, using chip files that openSNP members published with their own answers. Which scores would be compared with which answers was fixed in a plan before any score was computed (`scripts/opensnp_scores/PLAN.md`). Of 394 accounts with a reported IQ or education and a genotype file, 332 were read and scored, while the others had no chip export that the software reads. Height, the positive control, was taken from the same people's answers. Each comparison is one rank correlation within the largest ancestry cluster of the cohort's genotype principal components: scores are standardised within each chip version, and ranks are adjusted for the first four principal components (and for sex, for height). Intervals use Fisher's transformation, and the record is committed (`docs/validation/opensnp_scores_2026-12-27.md`).

A height score followed reported height (PGS004407, rank correlation 0.37, 95% interval 0.21 to 0.50, 147 people). One of three intelligence scores followed reported IQ (PGS004427, 0.34, 0.14 to 0.51, 93 people), while the other two did not. The education score named in the plan as the main one was weak (PGS003573, 0.13, -0.01 to 0.25, 225 people). These chips hold 38 to 39% of each score's variants, well under the share required by the partial-file rule above before a percentile is shown; the comparison therefore evaluates partial sums and says nothing about percentiles shown for whole genomes. The answers are self-reported, and people who post an IQ are not a sample of a general population (their median reported value is 138). A rank correlation of 0.34 leaves almost 90% of the differences unexplained, so no score here can state a person's IQ, and the IQ result rests on one small cohort.

*Genotypes against those another project published.* Genom Austria, a member of the Personal Genome Project network, publishes the whole genomes of 23 participants and describes findings for each of them on its web page (https://www.genomaustria.at/unser-genom/), many with the variant and genotype. The page holds no trait survey: it gives the sex of all 23 people and a hair or eye colour for two. The project's sequencing reads were aligned again to GRCh38 and variants were called with DeepVariant (Poplin et al., 2018) in just-pipelines (Section 2.1). Run like the cohorts of Table 5, these files gave few comparisons and all agreed: sex in 23 of 23, blue eyes for the one person stating an eye colour (read from the file), and not-red hair for the two stating brown hair (both inferred; `docs/validation/v8_genom_austria_2027-01-02.md`). At the quality threshold of 15, each genome gains 210,000 to 273,000 calls, and those results stayed the same.

The genotypes stated on the page allow a larger comparison. Each stated genotype was compared with the call at the same position in the resulting input file that a user would bring, with rules for what counts as stated fixed before any genome was read. The page states 380 genotypes, one answer per person and variant. One deletion could not be placed on GRCh38 by its identifier, leaving 379 genotypes at 131 variants for comparison. Of these, 370 agreed; at 5 of the 370, the file has no record at the position and the check took this as two reference copies. The other 9 were traced to the project's own GRCh37 alignment: at all 9 sites, both the reads there and the project's own variant file (which has a matching record for 5 and, like ours, no record for 4) support the genotype in our file. Those 9 are therefore read as errors in the page's text.

Three limits apply to this comparison. Both sides come from the same sequencing reads, so it tests alignment and variant calling and says nothing about sequencing errors. It tests the input variant files and does not test a report's text; every compared record passes the caller's filter and has a depth of at least 10, while the comparison table carries no per-site QUAL check for the software's quality filter. The findings on the page were chosen because they looked interesting, so they are not a random sample of a genome. The full table of 380 rows is committed (`docs/validation/genom_austria_published_genotypes_2027-01-02.md`), and the same 23 genomes are used for the percentile comparison with PLINK2 in Section 4.2.

*The project's own 2015 files against the new ones.* Genom Austria also published a variant file for each genome in 2015, called with GATK on GRCh37. Each of the 23 people was compared with themselves: the 2015 file, lifted by the software to GRCh38, against the new file made from the same reads, across the 283,745 positions read by the 19 default modules at the quality threshold of 20 (`docs/validation/genom_austria_2015_files_2027-01-02.md`). Where both files gave a genotype, they agreed for 70,745 of 70,799 SNVs (99.9%) and for 900 of 911 insertions and deletions (98.8%). For the 54 SNVs that differed, reads in the original alignment were nearer to the new file in 29 and to the 2015 file in 25, so neither file is the better one there. A further 2,353 genotypes appeared in one file only, mostly because the quality filter had dropped the call in the other file. The filter dropped 1,003 calls of the new files that the 2015 files state, and 977 of them named the same genotype as the 2015 file; lowering the threshold to 15 returns 693 of the 1,003, and 677 of these agree with the 2015 file, which was one reason for the change in Section 2.1. At 18 positions, the GRCh37 reference already holds the allele that counts as a variant on GRCh38, so a GRCh37 file says nothing about a person with two copies of it and the software reports such a position as not read; one of them is rs3758581 in *CYP2C19*, carried in this way by 20 of the 23 people.

In the reports of three modules, 6,929 results had the same genotype and the same text from both files and 7 differed. The new files gave 7,189 further results by inferring the reference genotype, which the software never does in a lifted file. Beside these, the 2015 file states a genotype at 28 results that the new file inferred. It agrees with 25 of them, and 23 of those are at one position, rs6025. Of the other three, one is wrong: at rs62445286, one person has 30 reads of one allele and 16 of the other in the new alignment, DeepVariant could not decide there, just-pipelines leaves undecided positions out of the final file and the software inferred two reference copies. The other two cannot be settled from the few reads of the second allele.

This comparison shares the first limit of the preceding one, since both files come from the same reads. The 2015 file is not the truth, so a difference shows that one of the two files is wrong without identifying which. The 2015 file also does not confirm the 7,189 inferred results, because it has no usable call at those positions either. They were checked against a second file of the same run. DeepVariant also writes a full file for each person recording, for every stretch of the genome, whether it saw the reference, saw a variant or could not decide. All 7,217 inferred results of the 23 people were looked up there, including the 28 above. The full file states two reference copies for 7,196 of them (99.7%). It could not decide at 14, with reads of a second allele at 6 of these, and it has no line for 7. The six are rs62445286 in one person and rs116400099 in five. A final file that kept undecided positions would stop the software from inferring at them. The full file comes from the same reads, so this check also leaves out sequencing or alignment errors.

These checks have limits that apply to every number above. The answers are what a participant typed once; nobody measured a blood group. The groups are small, and 38 of the 43 Harvard participants describe themselves as White. Only simple traits were compared, so nothing here shows that a risk result is right.

---

## 2. System and Methods: Platform Architecture

### `@rev J4` (includes inner `C131`; L117–L125) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C131`: `"An author writes the module's tables by hand, or has an AI assistant draft them with the just-module-creator plugin."` -> `"An author writes the module's tables by hand, or uses an AI assistant to draft them with the just-module-creator plugin."`
  - `C131`: `"just-dna-format holds the rules all of them share (Sections 2.2 and 3.4)."` -> `"just-dna-format defines the rules all of them share (Sections 2.2 and 3.4)."`
  - `C131`: `"The small pictures inside the boxes are schematic, not data."` -> `"The small pictures inside the boxes are schematic illustrations and carry no data."`
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Removed the accidental `G1` match (`has an AI` -> `uses an AI`), replaced the `C1` negative-parallelism contrast (`schematic, not data`) with positive direct wording, and replaced Kobak vocabulary `holds` with `defines` in the Figure 2 caption while preserving the opening paragraph and image markup verbatim.

The architecture separates local computation, annotation content and user interfaces. The pipeline reads annotation modules (Section 2.2) as data, so the set of modules can change independently of the application code. Tables are stored column by column (the Parquet format) and processed in batches instead of being loaded whole, which limits memory use. A web application is the main interface, and MCP servers offer AI assistants annotation, polygenic scoring and comparison as tools with declared inputs and outputs (Section 3.2.1). Figure 2 shows how the parts fit together.

![](figures/figure-system-overview.png){width=100% alt="Diagram in three panels. Panel a, making and sharing an annotation module: published evidence leads to just-module-creator, where an AI assistant drafts the tables or a person writes them by hand, then to just-dna-enricher, which finds each variant's position and alleles in Ensembl, to just-dna-compiler, which checks the tables and packs them with a version and checksums, and to just-dna-registry, which publishes a fixed version anyone can install; a bar under the four names just-dna-format as their shared rules. An arrow labelled installed modules leads to panel b, reading a genome on the user's own computer: a genome file in VCF format goes to just-vcf, which reads it and lifts GRCh37 positions to GRCh38, and then to a prepared genome that just-dna-pipelines filters for quality. Four steps read the prepared genome: just-dna-pipelines matches genotypes to installed modules, just-prs adds up polygenic scores and places them in a reference group, the ancestry models find the nearest reference populations, and KronGenome 64bp 10x6h, in a dashed box, predicts how a single-letter change alters splicing and open chromatin. The first three lead to a report for one person, a cohort comparison and files; KronGenome 64bp 10x6h leads by a dashed arrow to a separate prediction report. Panel c, three ways to start a run: the web interface, AI assistants through MCP for annotation, scores and comparison, and the command line with the Python libraries. A legend marks reference data kept on the computer and the dashed outline of the research model."}

**Figure 2. How the components of Just-DNA-Lite work together.** (**a**) Making a module. An author writes the module's tables by hand, or uses an AI assistant to draft them with the just-module-creator plugin. Three libraries then take the tables in turn: just-dna-enricher adds each variant's position and alleles from Ensembl, just-dna-compiler checks the tables and packs them, and just-dna-registry publishes the result as a fixed version. just-dna-format defines the rules all of them share (Sections 2.2 and 3.4). (**b**) Reading a genome. just-vcf reads the VCF and, where needed, lifts it from the GRCh37 to the GRCh38 reference genome; just-dna-pipelines filters it for quality and stores it as one Parquet file (Section 2.1). Module annotation, polygenic scoring with just-prs (Section 3.2) and the ancestry models (Section 3.2.2) read that file, and their results meet in the report for one person and in the comparison of a cohort (Section 2.3). KronGenome 64bp 10x6h, a research model at an intermediate training checkpoint (Section 3.5), predicts the effect of single-nucleotide variants, by default those the annotation matched; its report is separate. (**c**) Ways to start a run. AI assistants reach annotation, scoring and comparison through Model Context Protocol (MCP) servers; the ancestry models and the KronGenome model are started from the web interface or the command line. The small pictures inside the boxes are schematic illustrations and carry no data. Drawn for this paper from the code.

---

### 2.1 Annotation Pipeline

### `@rev T1` (L129–L131) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already concise, concrete, and free of style patterns.

### `@rev J5` (includes inner `V8`; L133–L135) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already crisp and direct.

### `@rev J6` (L137; preceded by `1. `) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already clear, concrete, and compliant with liftover, chip, and non-diagnostic wording rules.

### `@rev N5` (L137) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already plain, accurate, and aligned with the paper's accessible register.

### `@rev JP1` (L137) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already concise, balanced in sentence rhythm, and explicit about research-only scope.

### `@rev R6` (includes inner `N4`; L138–L140) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None (Step 1 verified the QUAL 15 GIAB figures `182,056` and `4,963` against primary files)
- **Summary of changes:** Split the 42-word opening sentence to untangle nested parentheticals and replaced `holds`/`further` with crisper wording while preserving every threshold, date, and benchmark count.

2. **Normalization.** Quality filters configured in `modules.yaml` (the platform's configuration file) are applied to the raw VCF. A record is kept only when its FILTER field, the variant caller's own verdict, carries an accepted value (by default PASS, or "." where the caller applied no filter). Two thresholds are on by default and can be turned off: a minimum read depth (DP ≥ 10) and a minimum call quality (QUAL ≥ 15, the caller's Phred-scaled score). Each threshold applies only where a record states that value: a passing record that states neither depth nor quality is judged by its FILTER value alone. The quality threshold was 20 until 2 January 2027, and every result of this paper was produced at 20 unless its section says otherwise. It was lowered after a comparison with the Genome in a Bottle benchmark (`docs/validation/quality_limit_2027-01-02.md`): in six genomes called with DeepVariant in just-pipelines, a threshold of 15 kept 182,056 additional calls with the benchmark's genotype and 4,963 additional calls without it, summed over the six genomes and counted inside the benchmark's confident regions. Chromosome names lose their "chr" prefix ("chr7" becomes "7") for consistency with annotation databases, and the join in step 3 matches the mitochondrial genome whether the VCF names it "chrM", "M" or "MT". The normalized data are written as a Parquet file, a compressed column-wise table format, which is the shared input for all downstream annotations.

### `@rev J19` (L141; preceded by `3. `) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None (`C62` and `C63` quote the `"No reference genome is consulted..."` sentence, which is kept verbatim)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clarified the awkward indel window-matching sentence (`"is the module's change ... whatever the bases"`) and split the semicolon-joined rsID sentence into two cleaner sentences while leaving the `C62`/`C63` caveat untouched.

**Module annotation.** For each selected annotation module, the pipeline performs a Polars streaming join between the normalized VCF Parquet and the module's lead table, the table that lists its variants and their genotypes (for most modules, `weights.parquet`). The join matches on chromosome, position and genotype, requiring the reference allele to agree where the module states one. Genotypes (the alleles the sample carries) are compared as written. An insertion or deletion (indel) inside a repeated stretch can be written at more than one position, so the engine also inspects the sample's indel records within 10 bases of each indel listed by a module. Each record states the reference bases it replaces, so the module record and a sample record together spell out a short stretch of the reference, and the engine applies each record's change to that stretch. A sample record matches the module's indel when both changes give the same resulting sequence whatever bases neither record names. When exactly one record passes this test, it is read at the module's position and the report row also shows how the file writes it. When this cannot be shown from the two records alone, or when two records qualify, the position is counted as not read, with that reason, and is never inferred to be the reference genotype. No reference genome is consulted for the comparison, so some indels that are in fact the same change stay unread: an empty report section for a disease-predisposition module still does not show that the genome carries none of the module's indels. Older modules without coordinates are joined by genotype and rsID (the identifier the dbSNP database assigns to a variant). When the VCF carries no rsIDs, such a module is listed as not read, together with that reason.

### `@rev P2` (includes inner `V9`; L142; preceded by `4. `) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Parenthesized the inline definitions of ClinVar and HuggingFace to remove comma-list ambiguity in the 51-word second sentence.

**Ensembl annotation (optional).** When enabled, the pipeline also joins the normalized VCF against the Ensembl Variation database (Dyer et al., 2025) using DuckDB with configurable memory limits. For each variant listed in the database at the same position with the same alleles, it adds the rsID, variant class, the predicted consequence with the gene and transcript affected, clinical significance recorded in ClinVar (the public archive of variant interpretations), variant-effect predictor scores and population allele frequencies. The database is cached locally as chromosome-level Parquet files, downloaded from HuggingFace (a public hosting service for datasets) and checked against each file's published size and SHA-256 checksum.

### `@rev V10` (L143; inside list item `5.`) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Single clean sentence; no edits needed.

### `@rev I3` (L145–L147) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already clear, well-paced, and exact about homozygous-reference restoration.

---

### 2.2 Annotation Modules as Data

### `@rev P3` (L149–L151) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Section heading; keep as is.

### `@rev R7` (L153–L155) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated the `C1` negative-parallelism contrast (`data, not executable plugins`) and smoothed the lead-table and accompanying-table sentences.

In Just-DNA-Lite, annotation modules are plain data tables with no executable plugin code: the annotation engine reads their published Parquet tables directly. Most modules belong to one family whose lead table, `weights.parquet`, lists each variant's genotypes alongside an optional weight (a signed number assigned by the module's author). Accompanying tables (`annotations.parquet` and `studies.parquet`) are read when available, while other module families use a different lead table.

### `@rev R8` (includes inner `C10`; L157–L159) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C133` (anchor only; `C133`'s `now` is Supplementary Figure S6): `"The just-dna-compiler library validates and compiles these specifications into Parquet tables and a manifest, a file that records the module's identity, file hashes and version, when a user registers a module of their own (Figure 2a; Supplementary Figure S6)."` -> `"When a user registers a module of their own, the just-dna-compiler library validates and compiles these specifications into Parquet tables and a manifest (a file that records the module's identity, file hashes and version; Figure 2a and Supplementary Figure S6)."`
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Moved the `when` clause to the start of the second sentence and parenthesized the manifest definition so the verb and its timing sit together cleanly.

For researchers creating new modules, a separate authoring route accepts `module_spec.yaml` and CSV tables such as `variants.csv` and `studies.csv`. When a user registers a module of their own, the `just-dna-compiler` library validates and compiles these specifications into Parquet tables and a manifest (a file that records the module's identity, file hashes and version; Figure 2a and Supplementary Figure S6). Documentation and thumbnails may accompany the module. CSV files are used only for authoring: at runtime the platform reads the compiled Parquet tables, so existing Parquet modules need no CSV files.

### `@rev J7` (L161–L163) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Two concise, clear sentences; no edits needed.

### `@rev R9` (L165–L167) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated the `C1` negative-parallelism closing sentence (`artifact, not that`), untangled the 50-word local-hash/digest sentence with parentheses, and replaced Kobak `holds` with `stores`.

Module sources are configured in `modules.yaml`. The platform reads the repository's default copy of that file together with a local working copy that stores the changes a user makes while the platform runs. Sources may include HuggingFace datasets, GitHub repositories, HTTP/HTTPS servers, cloud storage or local paths, all accessed through fsspec (a Python library that gives local folders and remote stores one interface). The open-source `just-dna-registry` service (https://module-registry.just-dna.life) lets users submit and share their own annotation modules and browse and retrieve versioned modules contributed by others. A compiled module's manifest lets the platform check that the files it reads are the ones that were published. When a module's files are on the user's computer (as for an installed or locally compiled module) and a manifest is present, each annotation run recomputes their hashes and the module digest (a single hash over the list of files with their hashes and sizes) and compares them with the manifest. For a module installed from the registry, the run also checks that the manifest states that the registry itself compiled the module. Any mismatch is shown as a warning at the top of the module's report section. A module read in place from a remote source, or one that has no manifest, is reported as not checked. This check establishes that the files match the recorded artifact. It makes no judgement on whether the module's scientific claims are correct.

---

### 2.3 Web Interface

### `@rev C66` (L169–L171) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Section heading; keep as is.

### `@rev R10` (includes inner `V12`, `V11`; L173–L175) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C66`: `"A sample is one person's genome file, and a cohort is a named group of samples, a family for example."` -> `"A sample is one person's genome file, and a cohort is a named group of samples (for example, a family)."`
  - `C66`: `"Files are added on the interface's Sample editor, a page that lists every sample, or inside an open cohort."` -> `"Files are added on the interface's Sample editor (a page listing every sample) or inside an open cohort."`
  - `C66`: `"A sample and a cohort open on the same tabs, for reports, polygenic scores, ancestry and the runs made so far, and a sample also lists its files."` -> `"Samples and cohorts share the same tabs for reports, polygenic scores, ancestry and the runs made so far, and a sample also lists its files."`
  - `C66`: `"Each report section opens with summary counts, and each matched variant opens to the module's conclusion, its text about that genotype and its sources (one is shown in Section 3.1)."` -> `"Each report section begins with summary counts, and each matched variant expands to display the module's conclusion, its text about that genotype and its sources (one is shown in Section 3.1)."`
  - `C66`: `"Registry modules are installed from a Module Catalog (Supplementary Figure S2), which opens on the modules for human genomes and can be narrowed by species and by reference genome."` -> `"Registry modules are installed from a Module Catalog (Supplementary Figure S2), which defaults to modules for human genomes and can be narrowed by species and by reference genome."`
  - `C66`: `"Where the user has not stated a person's sex, the table of samples shows the one the file itself supports, read from the number of copies of chromosome X and marked as coming from the genome; it is not saved, and no analysis uses it."` -> `"Where the user has not stated a person's sex, the table of samples displays the sex supported by the file, read from the number of copies of chromosome X and marked as coming from the genome. That value is not saved, and no analysis uses it."`
  - `C66`: `"Users can browse the full variant table with sorting, filtering and search, including the columns the optional Ensembl annotation adds."` -> `"Users can browse the full variant table with sorting, filtering and search, including the columns added by the optional Ensembl annotation."`
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated four-fold repetition of `opens`, split the 45-word chromosome X sex sentence, and parenthesized mid-sentence appositives for cleaner flow.

The interface is organised around samples and cohorts (Figure 1a). A sample is one person's genome file, and a cohort is a named group of samples (for example, a family). The left side lists the user's cohorts and an example cohort made of the two public genomes analysed in this paper. Files are added on the interface's Sample editor (a page listing every sample) or inside an open cohort. They are uploaded from the computer or imported from a Zenodo record, and a file added inside a cohort joins that cohort. Samples and cohorts share the same tabs for reports, polygenic scores, ancestry and the runs made so far, and a sample also lists its files. A *New analysis* menu starts module annotation (including the optional Ensembl annotation) or polygenic scoring for one sample or for every member of a cohort at once. An annotation run writes one HTML report per run, with a section for each selected module (Figure 3). Each report section begins with summary counts, and each matched variant expands to display the module's conclusion, its text about that genotype and its sources (one is shown in Section 3.1). Registry modules are installed from a Module Catalog (Supplementary Figure S2), which defaults to modules for human genomes and can be narrowed by species and by reference genome. Where the user has not stated a person's sex, the table of samples displays the sex supported by the file, read from the number of copies of chromosome X and marked as coming from the genome. That value is not saved, and no analysis uses it. Users can browse the full variant table with sorting, filtering and search, including the columns added by the optional Ensembl annotation. All data can be exported as Parquet for downstream analysis in Python, R, DuckDB or any other tool that reads Parquet. The interface is built with the Astro and Solid web frameworks and is served by the application's own HTTP API. An earlier interface, written in Python with Reflex (Reflex, 2026), was shipped up to version 0.3.29 and has since been removed from the repository.

### `@rev RF3` (L177–L181) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Figure 3 markup and caption already read cleanly and concretely.

### `@rev RS1` (L183–L185) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 63-word opening sentence, untangled the `"no such ... no such ... nothing"` sentence, and removed the `, never as` appositive ending.

**What a report puts first, and what a row adds.** A report opens on the few results that call for a specific step, such as informing a medicine's prescriber, under a red warning that is never folded away. The warning states that the result should be confirmed by a medical laboratory before anyone acts on it, and that the advice itself can change with new data. A result is listed there only on the module's own word, in two cases. The first is a genotype read from the file that the module marks as actionable. The second concerns modules that read a gene as a pair of versions (star alleles) and list, for each pair, what a prescribing guideline says about a medicine (Section 3.3). In that case a result is listed when the pair was read from the file and the module marks its entry for the medicine both as a risk and as a strong or moderate recommendation. Any result resting only on positions the file does not list is left out. When a report has no qualifying result, it includes no such section and does not state that there is nothing to act on. In a report for several people, those who share a result and its step share a line. Two details of a row come from outside the module and are labelled as such. The first is the variant type and location (missense, intron or near a gene) as the local Ensembl data predict it; it is shown only where that data set is installed. The second is gene activity: whether the variant is linked to the amount of the gene's transcript in release 8 of the Genotype-Tissue Expression project (GTEx Consortium, 2020), read from an optional local copy. The link is stated for the same allele that the module's row counts, so the two read in the same direction. A variant GTEx did not test is reported as not tested and never as having no link.

### `@rev CR1` (L187–L189) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 57-word re-annotation sentence into two direct sentences and smoothed the command-line parenthetical and *By gene* tab sentence.

**Reports for several people.** For a cohort, the same menu starts a comparison that writes one report for all its members (Figure 1b; available on the command line as `pipelines compare-report`). A module's rows are joined by variant, so each position is one row with a group of columns for each person: the genotype, whether it was read from the file or inferred, the result and the size of the effect. Positions where the people differ come first. Where a module states the size of an effect, the report draws it as a bar, and the bars of all people share one scale so equal lengths represent equal effects across people. Where a position has a result for one person and none for another, the row gives the reason recorded in that person's own run. When cohort members were annotated with different versions of a module, the application first re-annotates each outdated sample with the currently installed modules and annotates any member on whom nothing was run. Where a sample cannot be re-annotated, the people are compared as they are and the module's section notes that fact. A *By gene* tab gathers every gene read by two or more modules and lists each module's own row there with each person's genotype and result, with nothing added up across modules. We describe what a comparison shows; whether it helps a reader more than the single reports was not evaluated.

### `@rev RL1` (L191–L193) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Untangled five 41–54-word sentences, removed the `, never more` appositive, split the Genome in a Bottle exome and whole-genome validation counts into two sentences, and preserved the proper algorithm name `KING-robust`.

**Relatedness within a cohort.** A cohort's Family tab estimates pairwise relatedness among its members and sets each estimate beside the family labels the user gave the samples (a role, and links to a father and a mother; available on the command line as `pipelines kinship`). Its purpose is a check on the files, such as one file uploaded under two names or a label typed wrong. It is not a paternity test, and the interface says so. The estimate is the kinship coefficient of the KING-robust method (Manichaikul et al., 2010). A kinship coefficient is the chance that one allele drawn from each of two people at the same position was inherited from a common ancestor: about 0.25 for a parent and child and 0 for unrelated people. The method needs no allele frequencies and so no reference population. It is computed over the single-nucleotide variants of the non-sex chromosomes that pass the quality filter. Where one file has a variant and the other has no record, the second file is read as reference only if it is a whole genome and the position lies outside regions listed as hard to map or duplicated by the Genome in a Bottle consortium (which publishes reference genomes for testing variant calling). The faults we know a file can have here all make two people look less related and never more: a call that shallow sequencing missed, a position a lift could not carry, or a region one exome kit covers and another does not. A pair read from an exome, a chip, a lifted file or a file whose typical read depth is under 15 is therefore reported as a lower bound, and a disagreement with a label is shown only where no file fault could explain it. On public Genome in a Bottle data, the six parent-and-child pairs among nine exomes were named as such and the other 30 pairs as unrelated, with each of two variant callers. Among five whole genomes of the same people, the two parent-and-child pairs were named and the other eight pairs read as unrelated (`docs/KINSHIP.md`). The two public genomes of the example cohort read as unrelated. Full siblings and more distant relatives were not measured on public data, since the public sets at hand contain none, and are covered only by simulated families in the tests.

### `@rev N7` (L195–L197) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Two crisp sentences directly answering `C134` and `C135`; no edits needed.

---

## 3. Algorithm and Implementation (excluding 3.1)

### `@rev R11` (includes inner `C13a`; L201–L203) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, balanced sentences with exact non-diagnostic scope; no edits needed.

### `@rev R12` (L205–L207) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated the `"rather than"` negative-parallelism contrast in the closing sentence, replaced Kobak `holds` with `includes`, and parenthesized the Generation I porting note.

The default set began in Generation I, the OakVar-based Just-DNA-Seq (Kulaga et al., 2024), which was built around longevity and longevity-associated traits. Until December 2026, Just-DNA-Lite (Generation II) shipped ten modules: counterparts of the nine Generation I modules (most ported largely unchanged) and Pathogenic, which Generation I did not have (Supplementary S1). Since then most of the literature-curated modules have been rebuilt from the published studies and new ones added, so the default set of 25 December 2026 includes 19 modules (Table 1). They are worked examples of the no-code module format and do not form a definitive trait catalogue.

### `@rev T2` (L209–L211) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Single clean summary sentence; no edits needed.

### `@rev C13b` (L213–L238) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C141`: `"Supplementary Table S4, a separate table file, gives for each of the 19, and for two further modules of the same namespace that are not installed by default, its artifact digest, the authorship its manifest declares, how its variants were chosen, the source databases with their release and every paper it cites."` -> `"Supplementary Table S4 (a separate table file) gives, for each of the 19 modules and for two further modules of the same namespace not installed by default, its artifact digest, the authorship its manifest declares, how its variants were chosen, the source databases with their release and every paper it cites."`
  - (`C69` quotes the `Cardio` row of Table 1, which is kept verbatim along with all other table rows.)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the two-semicolon count sentence, italicized literal module titles in the caption (retaining the single occurrence of `*Your genes and medicines*`, which is a literal module title rather than reader address), and smoothed the final Supplementary Table S4 sentence; all Table 1 rows remain verbatim.

**Table 1.** The 19 annotation modules that the platform installs by default from the module registry (namespace `just-dna-seq`), as the registry served them on 25 December 2026. Variants and genes are the counts each module's manifest states. Papers are the distinct papers the module's studies cite, counted by PubMed identifier (*Longevity genetics* cites 53 by identifier and one preprint by its DOI). A dash marks a count absent from the module's tables: *Your genes and medicines* lists positions of one gene and no single variants, and together with *Pharmacogenomics* cites a guideline or a database release and no papers (Supplementary Table S4). The last column gives the authorship each manifest declares, which is stated by whoever builds the module and is not verified (Section 3.4). Supplementary S4 lists the publication dates of these versions, the ClinVar releases behind three of them, the versions each benchmark ran on and four manifest counts that differ from the modules' own tables. Supplementary Table S4 (a separate table file) gives, for each of the 19 modules and for two further modules of the same namespace not installed by default, its artifact digest, the authorship its manifest declares, how its variants were chosen, the source databases with their release and every paper it cites.

| Module | Version | What it reports | Variants | Genes | Papers | Authorship declared in the manifest |
|---|---|---|---:|---:|---:|---|
| Longevity genetics | 3.0.3 | Variants linked to lifespan and healthy ageing, each graded by evidence tier, with APOE read as its ε pair from 2 positions (Section 3.1) | 171 | 49 | 54 | AI agent |
| Coronary | 2.4.4 | Common variants associated with coronary artery disease; 3 PGS Catalog scores declared | 342 | 284 | 40 | Olga Borysova; edited by an AI agent |
| Lipid Metabolism | 3.0.8 | Variants associated with LDL and HDL cholesterol, triglycerides and lipoprotein(a) | 1,061 | 843 | 11 | Olga Borysova; edited by an AI agent |
| Thrombophilia | 3.0.4 | Variants that change the odds of a venous blood clot, among them factor V Leiden and prothrombin G20210A | 222 | 146 | 14 | Olga Borysova; edited by an AI agent |
| VO2 Max | 3.0.3 | Variants associated with VO2 max, the response to training and endurance-athlete status | 152 | 146 | 11 | Olga Borysova; edited by an AI agent |
| Muscle and strength | 2.0.3 | Variants associated with lean mass, grip strength and power-athlete status; 9 PGS Catalog scores declared | 244 | 243 | 8 | AI agent |
| Skin and looks | 0.4.6 | Variants associated with eye, hair and skin colour, tanning and some skin conditions, among them the scaly patches years of sun leave (actinic keratosis) | 426 | 359 | 11 | Not stated |
| Sleep, rhythm and quirks | 1.0.11 | Variants associated with sleep, daily timing, handedness and reaction time | 385 | 356 | 8 | Not stated |
| Eyes and ears | 0.3.2 | Variants associated with glaucoma, corneal traits, otosclerosis and vertigo | 643 | 459 | 8 | AI agent |
| Gut, liver and teeth | 0.3.5 | Variants associated with traits of the gut, liver and teeth, from gallstones to tooth decay | 595 | 508 | 18 | AI agent |
| Lactose Tolerance & Lactase Persistence | 2.0.3 | Lactase persistence into adulthood, read from the European variant and from African and Arabian ones | 6 | 1 | 6 | AI agent |
| Big Five Personality SNPs | 3.2.10 | Variants associated with the five broad personality traits; 11 PGS Catalog scores declared | 1,568 | 997 | 24 | AI agent |
| Statin response genetics | 0.3.0 | Statin exposure, muscle symptoms and LDL response; SLCO1B1, ABCG2 and, for fluvastatin, CYP2C9 results follow the guideline of the Clinical Pharmacogenetics Implementation Consortium (CPIC), with 123 positions of SLCO1B1 and CYP2C9 read as gene versions (star alleles) | 9 | 8 | 11 | AI agent |
| Your genes and medicines | 0.1.2 | Clopidogrel response from CYP2C19, read from 5 positions as a pair of gene versions (60 pair rows) under the CPIC guideline | — | 1 | — | AI agent |
| Superhuman | 2.4.5 | Rare protective and enhancing alleles from the Church laboratory's list | 74 | 28 | 29 | Not stated |
| Cardio | 2.1.2 | ClinVar pathogenic and likely pathogenic variants in cardiac-disease genes | 61,828 | 294 | 8,701 | Olga Borysova, Alex Karmazin, Maria Koval, just-dna-seq |
| Cancer | 2.1.2 | ClinVar pathogenic and likely pathogenic variants in cancer-predisposition genes | 72,832 | 288 | 9,811 | Olga Borysova, Alex Karmazin, Maria Koval, just-dna-seq |
| Pathogenic | 2.0.2 | Genome-wide ClinVar pathogenic and likely pathogenic variants | 308,990 | 4,793 | 51,758 | just-dna-seq (human and AI) |
| Pharmacogenomics | 1.0.5 | Drug response by genotype from the clinical annotations of ClinPGx (formerly PharmGKB), a curated pharmacogenomics database, at its four strongest evidence levels, 1A to 2B: 1,531 annotation rows for 65 drugs | 154 | 35 | — | just-dna-seq (human and AI) |

---

### 3.2 Polygenic Risk Scores

### `@rev J9` (L278–L280) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C75`: `"It is approximated, for example, when rows that cannot be placed or matched carry 10% or more of the file's total absolute weight, the sum of the absolute weights of all its rows, or when a row that the score's authors defined as dominant or recessive, counted by whether the allele is present once or twice, is scored additively, by its number of copies."` -> `"For example, a file is approximated when rows that cannot be placed or matched carry 10% or more of the file's total absolute weight (the sum of the absolute weights of all its rows). The same label applies when a row defined by the score's authors as dominant or recessive (counted by whether the allele is present once or twice) is scored additively by its number of copies."`
  - (`C73` and `C74` sentences are kept verbatim.)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 64-word `"approximated"` definition into two crisp sentences with parenthesized inline definitions and replaced one prose semicolon with `, and`.

Polygenic risk scores (PRS) aggregate the effects of many variants into a single weighted sum (Lambert et al., 2021), which is read as a position within a reference population for a given trait. Each published score is a model: one scoring file of the PGS Catalog, the open database of published polygenic scores (PGS, another name for PRS). The file lists one variant per row with its position, effect allele and weight. We developed the just-prs library (github.com/dna-seq/just-prs) as the PRS computation engine for Just-DNA-Lite, and it can also be used on its own (Section 3.2.1). just-prs scores the harmonized scoring files of the PGS Catalog, in which the Catalog gives each variant's position on a named genome build (Lambert et al., 2021; harmonized files documented at https://www.pgscatalog.org/downloads/). A file-level audit reads each harmonized GRCh38 scoring file in full and classifies it by whether just-prs can place its rows (each has a harmonized position) and match them (the effect allele is a nucleotide string that a VCF allele can equal). A file is “as specified”, “approximated” or “cannot be scored” (Table S5). For example, a file is approximated when rows that cannot be placed or matched carry 10% or more of the file's total absolute weight (the sum of the absolute weights of all its rows). The same label applies when a row defined by the score's authors as dominant or recessive (counted by whether the allele is present once or twice) is scored additively by its number of copies. It cannot be scored when no scorable row with nonzero weight is left. Section 4.3 gives the counts.

### `@rev C139a` (L282–L284) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clean four-step roadmap answering `C139`; no edits needed.

### `@rev F3` (includes inner `R13` [`C139d`, `C17`, `V1`], `J10`, `C16` [`C139c`], `C139b`; L286–L301) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C138`, `C144`: `"**A prepared catalogue.** The scoring files, metadata and reference distributions that just-prs reads are prepared once, stored as Parquet and downloaded on first use from HuggingFace (datasets `just-dna-seq/pgs-catalog` and `just-dna-seq/prs-percentiles`), so users do not assemble them; Table S15 lists what they hold for each score."` -> `"**A prepared catalogue.** The scoring files, metadata and reference distributions that just-prs reads are prepared once, stored as Parquet and downloaded on first use from HuggingFace (datasets `just-dna-seq/pgs-catalog` and `just-dna-seq/prs-percentiles`), so users do not assemble them. Table S15 lists what these datasets contain for each score."`
  - `C76`: `"The Catalog names the genome build a score was developed on in nine spellings. These spellings, such as GRCh37 and hg19, are mapped to the three builds they name, GRCh37, GRCh38 and NCBI36, or to \"not reported\"."` -> `"The metadata are cleaned: the nine spellings the Catalog uses for the genome build a score was developed on (such as GRCh37 and hg19) are mapped to the three builds they name (GRCh37, GRCh38 and NCBI36) or to \"not reported\"."`
  - `C85`: `"For variant-only whole-genome VCFs, just-prs can count scoring loci absent from the file as homozygous reference, which raises coverage, the share of a score's variants matched in the genome, on the assumption that those loci were callable; the web interface does so by default for a whole-genome sample, and the user can turn it off."` -> `"For variant-only whole-genome VCFs, just-prs can count scoring loci absent from the file as homozygous reference. This raises coverage (the share of a score's variants matched in the genome) on the assumption that those loci were callable; the web interface does so by default for a whole-genome sample, and the user can turn it off."`
  - `C85`: `"For such a file the library can estimate a scoring variant the array did not test from tested variants that are usually inherited with it, using linkage disequilibrium (LD) proxy tables; the web upload does not yet use them."` -> `"For such a file, the library can estimate a scoring variant the array did not test from tested variants that are usually inherited with it, using linkage disequilibrium (LD) proxy tables. The web upload does not yet use these tables."`
  - (`C77`, `C78`, `C79`, `C80`, `C82`, and `C84` sentences are kept verbatim.)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Untangled dense, semicolon-heavy sentences in *A prepared catalogue*, *Matching a score to the genome*, absent-locus recovery, and *Quality labels and the trait view* using clean sentence breaks and parenthesized definitions; kept *A reference population* and all caveat sentences verbatim.

**A prepared catalogue.** The scoring files, metadata and reference distributions that just-prs reads are prepared once, stored as Parquet and downloaded on first use from HuggingFace (datasets `just-dna-seq/pgs-catalog` and `just-dna-seq/prs-percentiles`), so users do not assemble them. Table S15 lists what these datasets contain for each score. The metadata are cleaned: the nine spellings the Catalog uses for the genome build a score was developed on (such as GRCh37 and hg19) are mapped to the three builds they name (GRCh37, GRCh38 and NCBI36) or to "not reported". Performance metrics that the Catalog publishes as text, such as "1.55 [1.52,1.58]", are parsed into estimates, confidence intervals and standard errors. This covers effect sizes (odds ratios, hazard ratios and betas) and two measures of how well a score separates cases from non-cases, the area under the receiver operating characteristic curve (AUROC) and the C-index. Each score's 1000 Genomes reference distribution (described below) is audited before release by scoring seven test genomes with it. A score is withheld when at least four of the seven fall in the outermost 1% of the reference distribution at either end and the score fails a scale check, because a real genome's score is then not on the reference scale. The scale check fails when the test genomes that fall there lie at a median of at least six standard deviations from the reference mean, or have a median of fewer than half of the score's variants matched. These thresholds are our own choices and follow no published standard: four is a majority of the seven genomes, and the scale check is meant to spare a score on which the genomes sit in a real tail of the distribution. A score is also withheld when fewer than half of its variants match the reference panel or its reference distribution has undefined spread. Section 4.3 reports how many scores passed.

**Matching a score to the genome.** just-prs provides two scoring engines, one built on the DuckDB database (Raasveldt and Mühleisen, 2019) and one on the Polars dataframe library. For diploid genotypes both engines compute the same score (they agreed to within 5.68 × 10⁻¹⁴ on 100 scores; Section 4.2). They join the scoring file to the genome by chromosome and position, then check that the genotype record is the scoring row's variant, since an indel shares its first base with any single-nucleotide variant (SNV) at that position. A scoring row for an SNV is scored only from a genotype record whose alternate allele is also a single nucleotide; whether that record carries the row's effect allele is settled by the dosage, defined below. An indel row is scored only from a record whose alleles include its effect allele and, where the file names one, its other allele (the second allele a scoring file may name for a row). Multi-allelic records are split into their alleles. The dosage is the number of called alleles equal to the effect allele (0, 1 or 2), and the score is the sum of dosage times effect weight. A scoring file and a genome can name the same variant on opposite strands of the DNA, where A pairs with T and C with G. The version benchmarked in Section 4.2 (0.10.2) did not correct for this. Later versions do, for single-nucleotide scoring rows. When the 1000 Genomes panel lists the complement of a row's effect allele at that position and not the allele itself, the row is taken to be on the opposite strand and its alleles are replaced with their complements. A position where no record matches the scoring row's variant is handled as a locus absent from the file, like a missing genotype. It adds nothing to the sum unless absent loci are counted as reference, as the next paragraph describes. The engines differ in how the join runs. DuckDB runs it as SQL and joins a large scoring file in chunks of 250,000 to 2,000,000 variants, each sized to the memory available, under a default memory limit of 75% of RAM. Polars runs it as a single in-memory dataframe join, planned as a whole before it runs (a lazy query). On the sex chromosomes and the mitochondrial genome a sample may carry a single copy. There just-prs first infers the sample's karyotype from its own calls on X and Y, and both engines count the effect allele out of the number of copies that karyotype gives (Supplementary S9). PLINK2, a widely used program for genotype analysis, is not part of just-prs and neither engine calls it; it served only as an external comparator in the benchmark (Section 4.2).

For variant-only whole-genome VCFs, just-prs can count scoring loci absent from the file as homozygous reference. This raises coverage (the share of a score's variants matched in the genome) on the assumption that those loci were callable; the web interface does so by default for a whole-genome sample, and the user can turn it off. A consumer array tests a fixed set of positions. For such a file, the library can estimate a scoring variant the array did not test from tested variants that are usually inherited with it, using linkage disequilibrium (LD) proxy tables. The web upload does not yet use these tables. Supplementary S15 gives the rules for both. A score therefore has to be read together with its coverage and with the assumption by which each missing locus was filled in.

**A reference population.** just-prs scores the 3,202 individuals of the 1000 Genomes reference panel (Byrska-Bishop et al., 2022) with each model, computing each individual's score as it computes the user's. It summarizes the observed scores as a mean and standard deviation for each of five superpopulations (African, AFR; admixed American, AMR; East Asian, EAS; European, EUR; South Asian, SAS) and places a user's score on the corresponding normal distribution. The reference therefore reflects real genotypes and their linkage structure. Generation I instead simulated 10,000 genotypes from the allele frequencies of the Genome Aggregation Database (gnomAD) and fitted a normal distribution to the simulated scores (Kulaga et al., 2024). The reference superpopulation is inferred from the genome (Section 3.2.2) and the user can choose another; the percentile is the user's position within that distribution.

**Quality labels and the trait view.** Each computed score carries one of four quality labels (*High*, *Moderate*, *Low* or *Very low*), set by how much of the score's weight the genome covers, the score's AUROC reported in the Catalog and the genome build it was developed on (Supplementary S15 gives the thresholds). The trait view shows a trait's models together (Figure 6). It orders them by a second measure, separate from the label: a numeric quality score from 0 to 100. The score combines the reported discrimination, the size of the evaluation cohort, the share of the score's variants matched and the genome build (Supplementary S15). The labels and the ranking are rules of our own design, applied to the Catalog's published metrics and to coverage, and have not been validated against measured performance; they do not measure how reliable a score is for the genome scored. For 2,282 scores, in a curation published on 27 September 2026, just-prs further records what a higher score means (higher or lower risk, or more or less of a measured trait). AI agents annotated these directions from the source publications using the curation instructions (called skills) of the just-prs plugin for the Claude Code assistant, run with Anthropic's Claude Opus models; these annotations are pending expert review. The same curation assigns these scores to concepts, each of which can bring together models that the Catalog maps to different trait terms: models for oestrogen-receptor-positive and -negative breast cancer, for example, fall under breast cancer. The Catalog's trait terms stay as they are; concepts group them for display only. The trait view (Figure 6) groups models by concept and assigns any model without one to its mapped term in the Experimental Factor Ontology (the vocabulary of traits the Catalog uses). Users can also group by the Catalog's mapped trait term or by the trait as the score's authors reported it.

### `@rev T4` (L303–L305) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Single clear transition sentence; no edits needed.

### `@rev N10` (L307–L311) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None (Step 1 item #9 noted that pre-repair A.K. LDL median `1.5050` is printed as `1.51` here vs `1.50` in the benchmark README; `1.51` is exact half-up rounding and is retained unchanged)
- **Summary of changes:** Figure 6 markup and caption already read tightly and accurately, with zero style smells and five co-author comments (`C72`, `C86`–`C89`) anchored verbatim.

---

### 3.2.1 Standalone PRS Use and MCP Access

### `@rev P5` (L315–L317) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Single crisp sentence; no edits needed.

### `@rev J11` (L319–L321) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Already clear, concrete, and directly answers `C90`.

### `@rev WN7` (L323–L325) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Single crisp citation sentence; no edits needed.

### `@rev R14` (L327–L329) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Four concise, clear sentences; no edits needed.

### `@rev J13` (L331–L333) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, concrete summary of testing scope directly answering `C91`; no edits needed.

---

### 3.2.2 Ancestry Inference

### `@rev V14` (L337–L339) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C140`: `"The reference superpopulation is chosen by a k-nearest-neighbour classifier, built once from the 1000 Genomes high-coverage panel (Byrska-Bishop et al., 2022) after its related individuals were removed with a KING kinship list (Manichaikul et al., 2010), and downloaded as a fixed model."` -> `"The reference superpopulation is chosen by a k-nearest-neighbour classifier built once from the 1000 Genomes high-coverage panel (Byrska-Bishop et al., 2022), after removing related individuals with a KING kinship list (Manichaikul et al., 2010), and downloaded as a fixed model."`
  - `C140`: `"A principal component analysis of common, independent SNVs in the panel, selected with PLINK2 (Chang et al., 2015), defines the space; the user's genome is placed in that space by the projection method of FRAPOSA (Zhang et al., 2020; Supplementary S16) and is assigned the superpopulation most common among its nearest reference individuals."` -> `"A principal component analysis of common, independent SNVs selected from the panel with PLINK2 (Chang et al., 2015) defines the space. The user's genome is placed in that space by the projection method of FRAPOSA (Zhang et al., 2020; Supplementary S16) and assigned the superpopulation most common among its nearest reference individuals."`
  - `C140`: `"Supplementary S16 gives the panel, its quality control, the projection and the thresholds; Section 4.4 reports how well the classifier separates the reference superpopulations."` -> `"Supplementary S16 gives the panel, its quality control, the projection and the thresholds, and Section 4.4 reports how well the classifier separates the reference superpopulations."`
  - (`S13`, `C92`, `C93`, and `C94` sentences are kept verbatim.)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 53-word semicolon-joined PCA/FRAPOSA sentence into two direct sentences and removed the trailing prose semicolon while preserving the site-handling sentences verbatim.

The reference superpopulation is chosen by a k-nearest-neighbour classifier built once from the 1000 Genomes high-coverage panel (Byrska-Bishop et al., 2022), after removing related individuals with a KING kinship list (Manichaikul et al., 2010), and downloaded as a fixed model. A principal component analysis of common, independent SNVs selected from the panel with PLINK2 (Chang et al., 2015) defines the space. The user's genome is placed in that space by the projection method of FRAPOSA (Zhang et al., 2020; Supplementary S16) and assigned the superpopulation most common among its nearest reference individuals. The model reads the genome at a fixed set of SNV positions (sites). Sites that a variant-only VCF does not list are assumed to be homozygous reference. An exome file reads only a small part of the sites, and for the 18 exome files we ran no superpopulation was called (Supplementary S18). For a genotyping-chip file nothing is assumed at the positions the chip does not test, and no ancestry is called. When too few of the model's sites can be used, the ancestry is reported as unknown and the user chooses the reference. Supplementary S16 gives the panel, its quality control, the projection and the thresholds, and Section 4.4 reports how well the classifier separates the reference superpopulations.

### `@rev AX1` (L341–L343) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 48-word third-and-fourth-model sentence into two sentences, untangled the Neanderthal f4-ratio sentence, removed the `, never as` appositive, and replaced `hold` with `contain`.

**Further ancestry answers.** Beyond the superpopulation, the interface's Ancestry tab (Supplementary Figure S3) and the report show finer answers, none of which chooses the reference population of a score. One model gives a probability for each of 68 reference populations of the harmonized Human Genome Diversity Project and 1000 Genomes resource (Koenig et al., 2024). A second fits the genome as a mixture of eight genetic-ancestry groups of the Genome Aggregation Database, gnomAD v4.1 (https://gnomad.broadinstitute.org), and reports each share as "like gnomAD's group" and never as evidence of that ancestry. For a genome whose superpopulation is European, a third model names the nearest of 11 European reference groups, including one learned from the public Ukrainian genomes (Oleksyk et al., 2021). For readers interested in how their ancestry connects historically to earlier peoples, a fourth gives rough shares of the three ancient source populations with which Haak et al. (2015) described present-day Europeans. A final answer addresses a question many people ask about their ancestry by giving one number with its error: the share of the genome that comes from Neanderthals, computed as an f4 ratio (Patterson et al., 2012; Prüfer et al., 2017). A model that names a population or a group can name only those its reference data contain. Most of the models answer only under stated conditions, and otherwise give no result and say which condition failed. Supplementary S19 describes the models, their reference data and their conditions; Section 4.4 gives the headline results of their tests.

---

### 3.3 Additional Trait Annotation Modules

### `@rev C18` (L347–L348) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Concise, accurate breakdown of the default modules; no edits needed.

### `@rev DS1` (L348) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Crisp, specific provenance summary directly answering `C68`; no edits needed.

---

### 3.4 Growing the Module Ecosystem

### `@rev J14` (includes inner `D1`; L352–L354) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `S15`: `"Rather than embedding its own assistant, the platform exposes its operations to the AI assistants users already use."` -> `"The platform embeds no assistant of its own and exposes its operations to the AI assistants users already employ."`
  - (`C57` and `C95` sentences are kept verbatim.)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Replaced the `"Rather than"` contrast phrasing with direct positive prose and adopted `S15`'s suggested verb `employ`.

Because modules are data and versioned, new modules and new versions of a module reach users through configured repositories or `just-dna-registry` without changes to the annotation engine or a new application release, while evidence review and scientific curation stay with module contributors. The platform embeds no assistant of its own and exposes its operations to the AI assistants users already employ. Modules can be drafted in such an assistant through the just-module-creator plugin (github.com/dna-seq/just-module-creator); the result is the same kind of artifact, validated and compiled the same way. Its manifest can mark it as AI-generated through its authorship entries, which tag each contributor as human or AI. These entries are declared by whoever builds the module and are not verified, so an AI draft left unmarked reads as a human-curated module (Section 5.4). Through the platform's MCP server, the assistant can then install the draft, annotate a genome with it and inspect the result (Section 3.2.1).

### `@rev F4` (L356–L358) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Removed the trailing `"instead of"` contrast in the closing sentence, smoothed the opening semicolon clause, and tightened the registry-count sentences.

In the registry, a researcher claims a namespace and publishes a compiled module, with each published version immutable and identified by its digest. Users browse the registry in the web interface's Module Catalog (Supplementary Figure S2), install a module with one action and apply it in their next run. On 25 December 2026, the public registry listed 35 modules from five publishing accounts: the 19 modules of Table 1, two further modules in the same namespace that are not installed by default (Bones, joints and pain; Thinking, memory and schooling), ten from the first author's own account and four from three other accounts. The fourteen from the other accounts include modules on APOE type, ABO and Rh blood groups, FUT2 secretor status, HFE iron storage, loci associated with attention-deficit/hyperactivity disorder (ADHD) and the genetics of placebo response, along with earlier versions of modules that Table 1 lists in a rebuilt form. Some of these combine several variants into one result, such as a blood group or an APOE type, whereas single-variant modules report each variant alone.

---

### 3.5 Variant Effect Prediction with a Sequence Model

### `@rev KG1` (L362–L366) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the 58-word window-scoring sentence into two sentences, removed repeated `run`/`default`/`here`/`still` wording and the `, never genotypes` appositive, and split the superseded-model sentence cleanly.

An optional step asks a sequence-to-function model what a variant might do, which a table of published associations cannot say for a variant no study has examined. The platform keeps a list of such models in the ONNX format, each pinned to one published version, and one of them is the default. Since 25 December 2026, the default is KronGenome 64bp 10x6h (https://huggingface.co/just-dna-seq/KronGenome-64bp-10x6h), developed by one of the authors (A.K.). For each single-nucleotide variant, the model reads 131,072 bases of the GRCh38 reference sequence centred on the variant, once with the reference allele and once with the alternate allele. The report gives the difference between the two: the largest change in predicted splice-site probability within 50 bases of the variant and the change in predicted DNase accessibility. The published model has further outputs; the platform reads only these two and shows nothing of the others. By default, a prediction run takes the variants matched in the file by the latest annotation (and never genotypes inferred by the platform), capped at five variants so that execution without a graphics card stays short. Insertions and deletions, mitochondrial variants, alleles the sample does not carry and variants beyond the limit stay in the output marked as not assessed, each with the reason.

The model's limits are part of its description. KronGenome 64bp 10x6h is a research model at an intermediate training checkpoint (step 320,000; its training run was scheduled to 380,000 steps and stopped at 327,000), released under the non-commercial CC BY-NC 4.0 licence. It was trained and benchmarked on windows of 1,000,000 bases and reads 131,072 bases in this pipeline, so the platform's entry for the model notes that its scores are somewhat lower than its benchmark figures. We did not evaluate its predictions in this paper and quote no benchmark figure for it. The model it replaced, KronGenome F (https://huggingface.co/just-dna-seq/KronGenome-F-1Mb), remains in the list marked as superseded and can still be run, so reports made with it remain recognised. Its entry notes that its splice-site prediction lags well behind AlphaGenome (Avsec et al., 2026). The results of either model are written to a separate report, which states that they are predictions of a research model, and they are never merged into the annotation report.

---

## 4. Benchmarking and Validation (4.0–4.5)

### `@rev ST5` (L370–L388) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C149`: `"This section reports seven tests, each answering one question about the software."` -> `"This section summarizes the benchmarks and validation checks of the platform, organized by the questions they address."`
  - `C96`: Preserved verbatim (`"This shows only that the two tools produced close totals under their own matching rules, with absent loci not counted."`).
- **Step 1 factual fixes applied:**
  - Removed the stale `"seven tests"` count (L371) to reflect the expanded validation scope accurately (`step1-audit.md` (c) #3).
  - Updated the Section 4.2 summary (L375) from one genome and one trait's models to two public genomes across 106 LDL cholesterol models plus 23 Austrian whole genomes across 68 models compared against PLINK2 (`docs/manuscript/benchmarks/2027-01-01-ldl-percentiles/`, `docs/manuscript/benchmarks/2027-01-02-austrian-percentiles-against-plink2/`).
  - Updated the Section 4.6 self-reported trait summary (L383) to cover all four cohorts (Harvard PGP, PGP UK, GIAB, Genom Austria) and to note accurately that lactase persistence and ABO blood group returned results for a majority of Harvard respondents while disabling reference inference after liftover accounted for most missing calls alongside undecided chromosome X heterozygosity ratios, heterozygous eye-colour calls, one headerless file and depth filtering (`docs/validation/v8_pgp_hms_2026-12-25.json`, `docs/validation/v8_pgp_uk_2027-01-02.json`, `docs/validation/v8_giab_benchmark_2026-12-25.json`, `docs/validation/v8_genom_austria_2027-01-02.json`).
  - Updated the inferred-results summary (L387) beyond `5df5c67c`'s `"fewer than 20 people"` phrasing (originally `"six people only"` in `38673905`) to name all three cohorts tested against self-reported traits (6 GIAB, 11 realigned PGP UK and 23 Genom Austria genomes) and the 7,217 inferred report results in the 23 Austrian genomes checked against DeepVariant full files (`docs/validation/v8_giab_benchmark_2026-12-25.json`, `docs/validation/v8_pgp_uk_2027-01-02.json`, `docs/validation/v8_genom_austria_2027-01-02.json`, `docs/validation/genom_austria_2015_files_2027-01-02.md`).
- **Summary of changes:** Brought the stale Section 4 overview into full alignment with Sections 4.1–4.6 as of 2027-01-02 while preserving every caveat and keeping the `C96` scope sentence verbatim.

This section summarizes the benchmarks and validation checks of the platform, organized by the questions they address.

*How fast is annotation?* In October 2026 a whole genome was annotated with ten modules in about half a minute to a minute. Version 0.3.26 as it stood on 23 December 2026, timed on another machine with its 19 default modules, took about three and a half minutes (the median of three runs on one genome). The configured Generation I workflow, which also ran a gene mapper and database annotators, needed more than an hour and a half on the workstation of the October timing (Section 4.1).

*Does the scoring library compute what an established tool computes?* On one genome and 100 scores, just-prs and PLINK2 gave nearly the same raw totals, and the remaining small differences come from sites that carry more than two alleles (Section 4.2). This shows only that the two tools produced close totals under their own matching rules, with absent loci not counted. Counting absent loci as homozygous reference, as the web interface does by default, left the median percentiles of two public genomes across 106 low-density lipoprotein (LDL) cholesterol models nearly unchanged while shifting single models by many points. Across 68 models on 23 Austrian whole genomes, the repaired percentile matched PLINK2 within 0.01 points on all 25 models where both tools read every variant, with wider differences where variant sets differed (Section 4.2).

*How much of the PGS Catalog can be scored?* Nearly every scoring file passed the file compatibility checks, though a passing file can still contain rows that cannot be placed. A separate audit of the reference distributions released on 2 September 2026 passed 6,117 of 6,977 scores, for which a percentile can be shown (Section 4.3).

*Does the ancestry classifier separate the reference groups?* Within the reference panel it assigned 99.65% of individuals to their own group, a figure that is likely optimistic for a user's genome (Section 4.4).

*Does the annotation engine apply a module as written, and do the modules agree with other data on the direction of an effect?* Every listed genotype that the check covers, written as the module writes it, came back matched to a module row at its position with that genotype. Where a direction could be compared with published scores or with cohort results, most comparisons agreed (Section 4.5).

*Does a result match what the person says about themselves?* For five simple traits, report outputs were compared against self-reported answers across four public cohorts: the Harvard Personal Genome Project, Personal Genome Project UK, Genome in a Bottle and Genom Austria (Section 4.6). In the lifted GRCh37 Harvard files, lactase persistence and ABO blood group returned results for a majority of respondents, whereas most respondents lacked results for eye colour, red hair and sex; disabling reference-genotype inference after liftover accounted for most missing calls together with undecided chromosome X heterozygosity ratios, heterozygous eye-colour calls, one headerless file and depth filtering. On realigned GRCh38 files, where reference genotypes are inferred, every respondent received a result. Nearly all results read from variant calls matched the participant's answer, and all returned results in the realigned UK and Austrian cohorts matched, whereas three inferred results disagreed in the six Genome in a Bottle files (Section 4.6).

*Does one person get the same result from a genome, an exome and a chip?* For seven reference individuals, an exome and a chip-like file made from each person's genome file never stated another genotype at a position that both files read. The smaller files read far fewer positions, and most of their polygenic percentiles are withheld (Section 4.6).

Together these evaluations cover only the parts they exercise, in the configurations tested. Report wording is not evaluated, and several of the checks are small. Gene-version pair calling was compared against laboratory reference genotypes in 101 people, for two genes as pairs and for a third at one position (Section 4.5). Section 4.6 contains the comparisons against self-reported traits (five simple traits across the four public cohorts, and polygenic scores against reported height, intelligence quotient (IQ) and education in one cohort of chip files), together with checks of file-type consistency, published genotypes and earlier-versus-realigned call sets. Reference-genotype inference where a GRCh38 whole-genome file lists no variant was compared against self-reported traits across three cohorts (6 Genome in a Bottle, 11 realigned Personal Genome Project UK and 23 Genom Austria genomes) and checked across 7,217 inferred report results in the 23 Austrian genomes against DeepVariant full files. None of the checks measures how well a risk result or a polygenic percentile predicts a person's trait.

---

### 4.1 Annotation Speed

### `@rev SP1` (L392–L394) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clean, concise opening summary with verified numbers and no style issues; retained verbatim.

### `@rev B22` (includes inner `C24b`, `B27`; L396–L398) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C98`, `C99`, `C101`, `C145` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear description of benchmark inputs and reproducibility record with no style or factual issues; retained verbatim.

### `@rev B24` (L400–L402) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C146`:
    - `"Generation II annotated each genome with the ten modules that formed the default set then (Longevity Map, Coronary Artery Disease, Lipid Metabolism, VO2 Max, Superhuman, Thrombophilia, Cardio, Cancer, Pathogenic and Pharmacogenomics), in the versions the registry held on 10 October 2026 (listed in the benchmark record), with Ensembl annotation off, in three modes."` -> `"Generation II annotated each genome in three modes with Ensembl annotation off, using the ten modules that formed the default set at the time (Longevity Map, Coronary Artery Disease, Lipid Metabolism, VO2 Max, Superhuman, Thrombophilia, Cardio, Cancer, Pathogenic and Pharmacogenomics) in the versions served by the registry on 10 October 2026 (listed in the benchmark record)."`
    - `"*Full* runs start from a fresh instance and read the VCF, as every OakVar run does, so they are the counterpart of an OakVar run (same VCF and same kind of report, not the same computation)."` -> `"*Full* runs start from a fresh instance and read the VCF as every OakVar run does; they are the direct counterpart of an OakVar run (starting from the same VCF to produce the same kind of report with a different underlying computation)."`
    - `"It ran on the published call set and on Livia Zaharia's genome; a further series on the published call set, with only its annotator for dbSNP, the public database of known variants and their rsIDs, was compared with Generation II with Ensembl annotation on."` -> `"It ran on the published call set and on Livia Zaharia's genome; a separate series on the published call set compared Generation I running only its dbSNP annotator (the public database of known variants and their rsIDs) with Generation II running with Ensembl annotation on."`
  - `C102`: Preserved verbatim (`"*Cold* runs are full runs after the operating system's page cache, its in-memory copy of recently read files, has been dropped, so the VCF and the module files are read from disk again."`).
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Removed the `C1` negative parallelism (`"report, not the same"`) detected by `style_profile.py` and untangled two nested clause chains while preserving every detail and keeping the `C102` definition verbatim.

Generation II annotated each genome in three modes with Ensembl annotation off, using the ten modules that formed the default set at the time (Longevity Map, Coronary Artery Disease, Lipid Metabolism, VO2 Max, Superhuman, Thrombophilia, Cardio, Cancer, Pathogenic and Pharmacogenomics) in the versions served by the registry on 10 October 2026 (listed in the benchmark record). *Warm* runs reuse the sample's quality-filtered table, so the VCF is not read again. *Full* runs start from a fresh instance and read the VCF as every OakVar run does; they are the direct counterpart of an OakVar run (starting from the same VCF to produce the same kind of report with a different underlying computation). *Cold* runs are full runs after the operating system's page cache, its in-memory copy of recently read files, has been dropped, so the VCF and the module files are read from disk again. Generation I was OakVar 2.13.1 (Oak Bioinformatics, 2026) with its modules and annotation databases installed from the OakVar store. It ran on the published call set and on Livia Zaharia's genome; a separate series on the published call set compared Generation I running only its dbSNP annotator (the public database of known variants and their rsIDs) with Generation II running with Ensembl annotation on. Supplementary S2 gives the run order, how the machine was used during each series and the Generation I setup. The software timed was release 0.3.25, at a commit of 10 October 2026 (Table S6). The pipeline has changed since: it reads the VCF with the just-vcf library, the Ensembl step adds more columns than the rsID, and the default set has grown to 19 modules. None of these changes was timed on that workstation.

### `@rev A3a` (L404–L410) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None (`S16`, `S17`, and `C100` sentences preserved verbatim)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Replaced the `"rather than"` contrast sentence in paragraph 2 with a direct, positive scope statement while keeping all numbers, caveats, and co-author-referenced sentences intact.

Across the two call sets Generation I ran on, a full Generation II run was 128 to 181 times as fast (Table 2). Table 2's caption says how the machine was used during the runs.

Against a whole-genome reference database the gap narrows. Generation II with Ensembl annotation turned on took a median of 103.1 s and Generation I with dbSNP alone 3,537.2 s, about 34-fold (two runs each; 24- to 57-fold across pairs of runs). These ratios apply to these configurations and inputs and do not characterize OakVar generally. With Ensembl annotation off, a warm run took a median of 16.3 s on Anton Kulaga's call set, 17.0 s on HG002 and 20.2 s on Livia Zaharia's genome (Table 2).

Peak memory of a Generation II run was at most 4,525 MB on any genome with Ensembl annotation off (at most 4,611 MB for Generation I) and at most 5,750 MB with Ensembl annotation on. The benchmark ran on a workstation with SSD storage and 63 GiB RAM (Table S6); a laptop and rotational disks were not tested. Supplementary S10 gives memory by run mode and the stage times.

### `@rev CT2` (L412–L414) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:**
  - Clarified that the 19-module cluster timings were run on version `0.3.26` (`13d01a4`, as of 23 December 2026) and removed the stale `"the current code"` phrasing (`pyproject.toml` is at `0.3.30`; `step1-audit.md` (a) #6).
  - Attributed the 10-October-modules control (`106.7 s` full / `56.1 s` warm) to commit `f162472` (`docs/manuscript/benchmarks/2026-12-23/cluster-control/result-lines.txt` L10).
- **Summary of changes:** Separated the commit attribution of the 19-module and 10-module cluster benchmarks, added the explicit median timings of the `f162472` control run, and removed stale `"current code"` wording.

Version 0.3.26, as it stood on 23 December 2026 (commit 13d01a4), was timed on that day on a cluster node (Intel Xeon Gold 6248, eight cores allocated to the job) on Anton Kulaga's published call set with Ensembl annotation off. Using the 19 default modules of Table 1 in their 22 December versions, a full run took a median of 216.4 s (216.2 to 220.3) and a warm run took 127.4 s (127.2 to 127.5), with peak memory of about 3.2 GB. Because the cluster node is about twice as slow as the workstation, these times are not set beside Table 2. In a control run on the same node with the ten October modules, commit f162472 took a median of 106.7 s for a full run and 56.1 s for a warm run, about one and a half times as long as release 0.3.25; we did not examine which change in the code accounts for the added time. Supplementary S20 gives the four configurations timed there.

### `@rev C22` (L416–L438) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C97` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Table 2 and its caption are verified against primary benchmark records and free of style issues; retained verbatim.

---

### 4.2 PRS Computation

### `@rev T5` (L442–L444) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C147`, `C103` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Concise, clear section opener with no style or factual issues; retained verbatim.

### `@rev B29` (L446–L448) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Single clear setup sentence; retained verbatim.

### `@rev A3b` (L450–L452) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear protocol description with no style or factual issues; retained verbatim.

### `@rev A3h` (L454–L460) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None (`C104` and `C105` sentences preserved verbatim)
- **Step 1 factual fixes applied:**
  - Added the application's default quality-filter comparison row against PLINK2 (`r = 0.99994`, max `1.90`, `37 of 100` within `0.001` with strand correction on; `r = 0.99996`, max `2.11`, `50 of 100` within `0.001` with strand correction off) alongside the `PASS`-records row (`r = 0.99997`, max `1.37`, `49 of 100` within `0.001`), from `docs/manuscript/benchmarks/2026-12-29-app-against-plink2/README.md`.
- **Summary of changes:** Added the missing default quality-filter benchmark figures for `just-prs 0.12.8` alongside the `PASS`-records figures while keeping the opening `C104`/`C105` sentences and the variant-cause breakdown intact.

Against PLINK2, Pearson *r* was 0.99999996 for DuckDB and Polars alike (Table 3). Since *r* across scores of very different sizes is close to 1 almost by construction, the per-score figures say more: for 75 of the 100 scores the absolute difference from PLINK2's score was below 10⁻³, and the largest difference, 0.049, was on PGS000015, whose score is 58.69, about 0.08% of it (just-prs repository, `docs/benchmarks.md`). Run through the shared call used by reports and the web interface (just-prs 0.12.8, with absent loci again not counted as reference), PASS records with strand correction switched off reproduced all 100 scores of version 0.10.2 up to floating-point rounding. With strand correction enabled (the default), 32 of the 100 scores change for this genome, raising the largest difference from PLINK2 (which matches exact identifiers without strand correction) to 1.37 (*r* = 0.99997; 49 of 100 scores within 0.001). When the application's default quality filter was applied before scoring, agreement with PLINK2 was *r* = 0.99994 with strand correction on (largest difference 1.90; 37 of 100 scores within 0.001) and *r* = 0.99996 with strand correction off (largest difference 2.11; 50 of 100 scores within 0.001; `docs/manuscript/benchmarks/2026-12-29-app-against-plink2/`).

A script in the just-prs benchmark recomputed both tools' sums variant by variant and assigned every difference to a cause. Of the absolute difference summed over all scores, 92% came from multi-allelic sites where the effect or other allele is the second or a later alternate allele; 30 scores hold such a site. The other 8% came from SNVs where one of the sample's two alleles is the effect allele and the other is a third allele that the scoring row does not name; just-prs counts the one effect-allele copy there, and 15 scores hold such a site. A score can hold sites of both kinds, and some of these scores are among the 75 whose difference is below 10⁻³.

Of these 100 scores, just-prs scored half in under a tenth of a second (median 0.082 s with DuckDB). The timings cover scoring from prepared inputs, and Supplementary S3 gives what each includes.

### `@rev C26` (L462–L470) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Table 3 and its caption are verified and clear; retained verbatim.

### `@rev C27` (L472–L474) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated the `C1` negative parallelism (`"implementation, not the method"`) flagged by `style_profile.py` while keeping the exact methodological caveat and PLINK2 configuration explanation.

Because DuckDB and Polars apply the same dosage rule and weighted sum and differ mainly in how the join runs, their agreement (Table 3) checks implementation consistency across the two engines while leaving the scoring method itself unvalidated. Variant identification differs between just-prs and PLINK2: just-prs joins on chromosome and position before checking alleles (Section 3.2, with strand correction and absent-locus reference counting turned off), whereas PLINK2 matches exact chr:pos:ref:alt identifiers. The two tools can therefore still handle multi-allelic sites and third alleles differently, so scores can differ despite the same weighted-sum calculation. These differences come from the PLINK2 configuration used here and are not a general limitation of PLINK2.

### `@rev B31` (L476–L478) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C106`, `C107` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Concise coverage comparison with no style or factual issues; retained verbatim.

### `@rev PT1` (L480–L482) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated the `I11` pattern (`"it does not show that"`) flagged by `style_profile.py` and split the 284-word block into two readable paragraphs covering the absent-locus comparison and the 30 December 2026 percentile repair.

The PLINK2 comparison does not cover the web interface's default, which counts scoring loci absent from the VCF as homozygous reference (Section 3.2). We therefore scored both public genomes on the 106 low-density lipoprotein (LDL) cholesterol models of Figure 6 both ways with version 0.3.30 (`docs/manuscript/benchmarks/2027-01-01-ldl-percentiles/`). Without counting absent loci, 98 of the 106 models stayed rated Moderate for Anton Kulaga's genome and 94 for Livia Zaharia's, while the others were rated Very Low. Over these models the median percentile of Anton Kulaga's genome was 1.33 with absent loci counted and 1.50 without, and that of Livia Zaharia's genome was 44.56 and 42.44, so the default hardly moved either median. Single models moved more: the two percentiles differed by more than 5 points for 17 of the 98 models in Anton Kulaga's genome and 32 of the 94 in Livia Zaharia's, with the largest shift in Anton Kulaga's genome on PGS003974 (95.4 with absent loci counted against 13.1 without). The two genomes' medians remain about 40 points apart on either path, so the low median of Figure 6 is not an offset shared by every genome. This sensitivity check compares two scoring paths across two genomes and gives no evidence on whether a percentile is right.

These percentiles follow a repair prompted by a PLINK2 comparison begun on 30 December 2026 that changed how the application computes a percentile (`docs/manuscript/benchmarks/2026-12-30-percentiles-against-plink2/`). After the repair we ran PLINK2 on the default path for the 16 LDL models whose percentile had changed most. The application was within one percentile point of PLINK2 for all 16 in Anton Kulaga's genome and for 14 of the 16 in Livia Zaharia's, where the other two were 1.2 and 1.3 points off. Because these 16 were chosen for their change, these counts are no rate for all 106 models, and PGS003974 is not among them.

### `@rev AT1` (L484–L486) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated the `I11` pattern (`"it does not show that"`) flagged by `style_profile.py` and tightened the opening sentence while preserving every count and scope boundary.

We next compared the repaired percentile against PLINK2 on people who had played no part in choosing or checking the repair rules (which were set on Anton Kulaga's genome and checked on Livia Zaharia's): the 23 public genomes of Genom Austria (Section 4.6), read from files aligned to GRCh38 (`docs/manuscript/benchmarks/2027-01-02-austrian-percentiles-against-plink2/`). The 69 PGS Catalog models from the 30 December comparison were scored again; because the application gives no percentile for one of them, 68 models and 1,564 results remained. PLINK2 scored each person and the 633 Europeans of the 1000 Genomes panel, placing each person under a normal distribution fitted to that panel. For the 25 models in which PLINK2 read every variant of the score, all 575 application results lay within 0.01 percentile points of PLINK2's. For 40 models where PLINK2 omitted variants absent from the panel under the same two alleles or duplicated in it while the application read them, 568 of 920 results lay within 1 point and 866 within 5 points, with a largest difference of 9.4 points. Three models contain variants on the X chromosome that this PLINK2 run did not cover; 45 of their 69 results lay within 5 points (largest difference 42.8), leaving open which tool is closer on those three. Both tools read the same genotype files and treat a position the file does not list identically, so this comparison tests score computation and placement within the reference panel. Genotype accuracy is untested here, and the comparison gives no evidence on whether a score predicts a disease.

### `@rev V2` (L488–L490) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear single-sentence pointer to Supplementary S9; retained verbatim.

---

### 4.3 PGS Catalog Coverage

### `@rev F6` (L492–L500) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C108` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, well-structured coverage and audit counts with no style smells or authorized factual corrections; retained verbatim.

---

### 4.4 Ancestry Classification

### `@rev F7` (L502–L508) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C109` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear superpopulation leave-one-out metrics and caveats with no style smells; retained verbatim.

### `@rev AX2` (L510–L512) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:**
  - Added the low-coverage and low-probability caveat for the non-reference Eastern European Human Origins array samples (`75,898 of 185,292` sites, `41%`, below the application's 75% gate; assignment probability > 0.5 for `0 of 10` Croatians and `1 of 10` Czechs), from `docs/ANCESTRY.md` L143, L540, L549–550, and L567.
- **Summary of changes:** Added the required Human Origins array coverage and probability caveat and split the dense 300-word paragraph into two thematic paragraphs covering reference-group classifiers and mixture/Neanderthal estimates.

Each of the further ancestry models in Section 3.2.2 was tested, and Supplementary S19 reports the tests in full. Held out by person on its own panel, the 68-population model ranked a person's own population first for 86.8% of 3,329 people; because neither a Ukrainian nor a Romanian population appears in that panel, the model marks both public genomes as not close to any population in it. The model for European genomes named the person's own group for 91.8% of its 752 reference people (690), and a leading probability of 0.9 or more was right for 97% of the people who received one (535 of 550). Its Eastern European group is wider than its reference: among people from outside the reference it took all 10 Belarusians, 10 Lithuanians, 10 Czechs and 10 Croatians as well as 49 of 51 Russians. These non-reference individuals were genotyped on Human Origins arrays read at only 75,898 of the model's 185,292 sites (41%, below the application's 75% coverage gate), and assignment probability exceeded 0.5 for 0 of 10 Croatians and 1 of 10 Czechs. Because the model has no Central European group, it placed 17 of 23 public Austrian whole genomes (Section 4.6) in the north-western European group, 4 in the Eastern European group and 2 in the Tuscan group, giving a strong answer for only 4 of them. For the two public genomes it assigned Eastern European at 0.98 (A.K., Ukrainian) and Tuscan at 0.69, a weak placement (L.Z., Romanian).

The mixture model was tested only on simulated people. The shares of three ancient sources differed from published values (Haak et al., 2015) by 5.3 to 7.5 points on average and by up to 20 points for a single population. The Neanderthal share averaged 1.77% in 497 present-day Europeans and 0.09% in 298 West Africans; one person's error, about 0.33 percentage points for a European, exceeds the spread between Europeans (0.25 points). Most people in these tests had genotypes known at every position read, and many were sequenced together with a model's reference panel; accuracy on variant-only files from other laboratories was not measured.

---

### 4.5 Module Validation

### `@rev MV1` (L514–L541) — FACTUAL FIX + REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied (reconciled to `5df5c67c` / `658420442`):**
  - Preserves `2,020` compared module effects and `1,442` agreeing with every score (`18` with none, `560` with some) landed in `5df5c67c` (`docs/validation/production_2026-12-28.json`).
  - Retains `commits 75a2273b, 5995fe50 and 7cad2cc8` as decided by `writer` in Zulip `658420442`.
- **Summary of changes:** Removed the `C1` negative parallelism (`"written, not that"`), italicized the literal module title `*Your genes and medicines*` (no internal slug leaked; note `style_profile.py` flags the word `"Your"` in that literal title as a false positive), clarified the Table 4 unsettled-overlap label, and split the 385-word gene-version paragraph into two paragraphs.

### **4.5 Module Validation**

The platform carries three checks of an annotation module (`pipelines validate-module`). We ran them on all 25 modules that the production registry served under the publisher just-dna-seq on 28 December 2026: the 19 default modules of Table 1 and six newer ones (bones, joints and pain; brain ageing; cancer risk; cognitive intelligence; heart and vessels; metabolism and kidneys). Each was downloaded and verified against its digest. Table 4 gives the totals, and the committed results give the versions, the counts for every module and check, and every disagreement (`docs/validation/production_2026-12-28.md` with its companion JSON file, and `finngen_2026-12-28.md`; made with the code at commits 75a2273b, 5995fe50 and 7cad2cc8). Two earlier runs, of 18 and 22 December 2026, are committed beside them.

*Known-answer genomes.* Every genotype a module lists at a placed position is written into synthetic call sets and annotated by the engine that reads a user's file; it must come back matched to a module row at its position with that genotype. All 908,417 genotypes in 23 modules did. A further 1,920 genotypes in three of these modules were not assessed: 1,634 belong to variants placed at more than one position, and 286 are not diploid. The other two modules, *Your genes and medicines* (the clopidogrel-response module of Section 3.3) and Pharmacogenomics, lead with gene-version or drug tables, which this check does not cover. Comparing the engine against each module's own table verifies that the engine applies the authored module as written while leaving the scientific accuracy of the module's content unassessed.

*Direction against the PGS Catalog.* Where a PGS Catalog score is mapped to the same trait identifier as a module row and carries the same variant, the sign of the module's effect is compared with the sign of the score's weight for the same allele, after the score is oriented by the curated direction that just-prs publishes for it. The scores are read from the project's prepared copy of the Catalog (Section 3.2), and only a score whose direction that curation has resolved is compared. Eleven modules had such a comparison, and 25,844 of 27,221 comparisons agreed (94.9%). One comparison is one module effect against one score, and an effect is compared with every such score, so the comparisons are not independent. They cover 2,020 module effects: 1,442 agreed with every score they were compared with, 18 with none and 560 with some. Lipid Metabolism supplies 17,970 of the comparisons (16,934 agreeing) and Coronary 3,651 (3,519 agreeing), so the total mostly describes these two modules. Agreement differs by the size of the score. With scores of at most 10,000 variants, 2,041 of 2,055 comparisons agreed (99.3%); with larger, genome-wide scores, 23,803 of 25,166 did (94.6%). A genome-wide score fits the weights of neighbouring, correlated variants together, so the weight it gives one variant can have the opposite sign to that variant's own association with the trait. The check therefore counts the two kinds of score apart.

*Direction in cohort summary statistics.* The same comparison is made against genome-wide association results from FinnGen release 12 (Kurki et al., 2023) and from the Pan-UK Biobank (Karczewski et al., 2025), for every condition that has an endpoint of the same meaning in the cohort. Agreement with a cohort is replication only where the studies a module cites did not themselves count that cohort's people. We therefore read the source papers and sorted each FinnGen comparison into one of three groups (`just-dna-pipelines/src/just_dna_pipelines/validation/finngen_sources.yaml`). Where no source study used FinnGen, 849 of 892 effects pointed the same way (95.2%) across 15 pairs of condition and module in nine modules. Of these, 588 did so at p < 0.05 in FinnGen, and two pointed the other way at that threshold (one for keratoconus and one for blood clots in the veins). Coronary heart disease supplies 329 of 337 and migraine 108 of 115. Insomnia is the weakest condition, with 39 of 55 (95% Wilson interval 57.9 to 81.2%): its effects are small, and FinnGen's endpoint counts hospital diagnoses while the source study asked people about their sleep. Restless legs syndrome agreed in 25 of 25. The check also found an error in a module: an earlier run of the same day listed a second reversed variant for blood clots, rs2394251, whose two alleles were swapped in Thrombophilia 3.0.13. Version 3.0.14 corrects them, and the counts here are for 3.0.14. Where a source study included FinnGen, 883 of 887 agreed, and where that could not be settled, 505 of 506; these two groups partly compare FinnGen with itself and are no replication. The UK Biobank contributed to most of the studies the modules cite, so agreement in the Pan-UK Biobank (995 of 995 comparisons in two modules, Big Five and sleep) is no independent test either.

The direction of an effect held in FinnGen more often than its size. Size was compared by a slope, for each condition where both sides state odds per copy for at least ten variants: FinnGen's log odds were regressed on the module's through the origin, weighted by FinnGen's precision. A slope of 1 means that, taken over the variants of a condition, FinnGen's effects per copy are as large as the module states. The slope was 0.74 for coronary heart disease (95% interval 0.72 to 0.76, 319 variants) and 0.55 for migraine (0.51 to 0.59, 115). It was 0.42 for Parkinson's disease (0.32 to 0.52, 36) and 1.08 for haemorrhoids (0.99 to 1.17, 97). A slope below 1 is expected, because published effects are partly chosen for being large. The intervals in this check treat the variants as independent, and variants of one condition that lie close together are inherited together, so the intervals are narrower than they should be.

**Table 4.** Module validation on the 25 modules of the publisher just-dna-seq, as the production registry served them on 28 December 2026. A direction comparison is made only where a module row can be compared; most rows are not assessed in the direction checks, for instance because they state no signed effect, because no PGS Catalog score mapped to their trait carries their variant, or because their condition has no endpoint of the same meaning in the cohort.

| Check | Modules with a comparison | Comparisons | Agreeing | Compared with |
| :--- | ---: | ---: | ---: | :--- |
| Known-answer genomes | 23 | 908,417 | 908,417 (100%) | the module's own table |
| Direction against PGS Catalog weights | 11 | 27,221 | 25,844 (94.9%) | published scores, which may rest on the same studies |
| Direction in FinnGen release 12, source studies without FinnGen | 9 | 892 | 849 (95.2%) | a cohort the source studies did not use |
| Direction in FinnGen release 12, source studies with FinnGen | 9 | 887 | 883 (99.5%) | a cohort the source studies counted |
| Direction in FinnGen release 12 (source overlap unsettled) | 6 | 506 | 505 (99.8%) | a cohort the source studies may have counted |
| Direction in the Pan-UK Biobank | 2 | 995 | 995 (100%) | a cohort most source studies used |

*Pairs of gene versions.* The three checks above do not cover the reading of several positions as a pair of gene versions, on which the two default modules that report a CPIC guideline's result rest (Section 3.3). We compared that reading against the consensus genotypes of the Genetic Testing Reference Materials programme of the United States Centers for Disease Control and Prevention (https://www.cdc.gov/lab-quality/php/get-rm/reference-materials.html) for the 101 reference individuals whose genomes are in the 1000 Genomes high-coverage call set (Byrska-Bishop et al., 2022). Each file went through the platform's normalization and gene-version pair caller using *Your genes and medicines* 0.2.2 for CYP2C19 and Statin response 0.3.9 for CYP2C9 and SLCO1B1; the comparison rules were written down before any result was read (`docs/validation/gene_pairs_getrm_2026-12-28.md`). For CYP2C9 the platform named the consensus pair for 100 of 100 people with a firm consensus. For CYP2C19 it named it for all 89 people whose two versions the module knows, while twelve additional people carry a version the module does not list, giving 89 of 101 overall. Of those twelve, five got no result, three got a result more favourable than their consensus pair gives, and four were given another pair (two with the same predicted enzyme activity, or metabolizer type, as the consensus pair and two where that is uncertain).

For SLCO1B1 the version names changed after the consensus was made, so only the copies of rs4149056 can be compared: they agreed for 87 of 87 people. The label printed by the platform matched the one expected from those copies for 62 of the 87. For 15 people it gave no single label because two pairs fit an unphased file (one that does not say which changes lie on the same copy of the gene), and for 10 it gave another label from versions named after the consensus, which the consensus can neither confirm nor refute. The consensus rests partly on older assays with fixed panels of versions; a position without a record in the 1000 Genomes call set, in which all 3,202 genomes were called together, was read as reference; and no other gene was tested (APOE is not covered because we found no reference of this kind for it).

The two direction checks compare the sign of an effect, and only for the minority of rows whose trait has a public score or cohort result. Apart from the slopes above they do not test the size of an effect, and none of the checks tests what a result means for one person.


---

## 5. Discussion

### `@rev T6` (includes inner `F5`; L585–L587) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`S18`, `C110` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clean, well-paced Discussion opener with no style issues; retained verbatim.

---

### 5.1 Limitations of Variant Annotation

### `@rev R17` (includes inner `C30`; L591–L593) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Eliminated both `C1` patterns flagged by `style_profile.py` (`"statistic, not a measure"` and `"However, not all"`) and streamlined the tagging-SNP clause while keeping all scientific caveats, `"are based on"` (`C30`), and citations intact.

Variant annotation tools are based on statistical associations from published literature. Most reported variants come from genome-wide association studies (GWAS) without an established causal mechanism: many GWAS variants are tagging single-nucleotide polymorphisms (SNPs) inherited together with a causal variant, and effect sizes typically shrink in replication. Heritability is a population-level statistic that carries no deterministic prediction for an individual, and estimates change with environment, study design and cohort. A polygenic risk score is a linear weighted sum that reflects where an individual falls in a reference population's distribution. Biological effects frequently depart from additivity, so a polygenic score does not always capture gene-gene and gene-environment interactions, feedback loops, developmental windows and compensatory mechanisms. When the PGS Catalog was first described, most of its scores had been developed in individuals of European ancestry (Lambert et al., 2021), so associations may not transfer to other ancestries (Section 5.4).

### `@rev R18` (L595–L597) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, concise paragraph on AI-generated module uncertainty and VCF errors with no style smells; retained verbatim.

---

### 5.2 Local Processing and Data Privacy

### `@rev R19` (L601–L603) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`S19` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Lucid privacy discussion with exact disclosure caveats and no style smells; retained verbatim.

---

### 5.3 Platform Philosophy: Transparency and the Right to Read Your Own Genome

### `@rev R20` (L607–L609) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`S20` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, direct philosophy statement grounded in GDPR Article 15 with no style smells; retained verbatim.

### `@rev R21` (L611–L613) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear statement on misinterpretation risks, usability-study scope, and non-clinical framing; retained verbatim.

---

### 5.4 Limitations

### `@rev R22` (includes inner `WN2`, `C2d`, `C28`, `C35`; L617–L636) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):**
  - `C111`: `"A GRCh37 file read as GRCh38 gives wrong results, not slightly shifted ones."` -> `"Reading a GRCh37 file as GRCh38 produces fundamentally wrong results."`
  - `C112`, `C113`: Preserved verbatim.
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Replaced the `C1` negative parallelism (`"results, not slightly"`) flagged by `style_profile.py` in paragraph 6 while keeping every other paragraph, count, citation, and caveat of Section 5.4 intact.

**Transferability across ancestries.** The percentile distributions based on 1000 Genomes provide population-specific reference points (AFR, AMR, EAS, EUR, SAS), but most modules and PGS Catalog scoring files derive from predominantly European cohorts; transferability to non-European populations is a known limitation of the source data (Martin et al., 2019; Privé et al., 2022; Ding et al., 2023). The quality labels take a score's AUROC from its largest Catalog evaluation, with European-ancestry evaluations preferred, whatever the ancestry of the genome scored. A label can therefore overstate how well a score performs in another ancestry.

**Ancestry selection.** The reference superpopulation is inferred from the genome and can be changed by the user, but five continental superpopulations do not represent admixed or finer-scale ancestry. The finer models of Section 3.2.2 do not change this, since none of them selects a reference population. They can name only the groups their reference data hold: the model for European genomes cannot tell a Ukrainian from a Belarusian, a Czech or most Russians, it places south-eastern Europeans in an Italian group, and it gives no answer to some people from the edges of Europe (Supplementary S19). The model of three ancient sources gives shares to people whom three sources do not describe, among them Russians, Finns and people with one grandparent from the Near East.

**Input format.** The platform supports whole-genome (WGS) and whole-exome (WES) VCFs on GRCh38 and the raw downloads of two consumer genotyping chips, 23andMe and AncestryDNA. Other chip layouts are refused by name until they have been run, and a VCF made from a genotyping array is treated as a chip file. A chip tests far fewer positions than sequencing reads, and the platform treats it accordingly. A position the chip does not list is reported as not on the chip and is never inferred as reference. Insertions and deletions are not read, nor are the mitochondrial positions of a 23andMe file. No ancestry is called, and a polygenic score shows a percentile only when the chip holds at least 90% of the score's variants. A chip file needs the same one-time preparation as a GRCh37 file (Section 2.1), because its reference letters are read from the reference genome. We ran chip input on the three public files of one person from the openSNP archive: a 23andMe export, an AncestryDNA export and a whole-genome VCF (`docs/CHIP_FILES.md`). Each chip agreed with the genome at about 99.7% of the positions where it gave a result. The chips gave a result at 5.6% and 8.0% of the 387,620 positions that the default modules of that run read. Of 20 PGS Catalog scores, one reached the 90% bound on the 23andMe file and five on the AncestryDNA file. A single position can still be read wrongly: at the main APOE position the AncestryDNA file differs from both the genome and the 23andMe file, which changes the APOE result. A result read from a chip therefore carries a caution in the report and does not replace a laboratory test. One person's files show that chip input runs; they do not validate it.

An exome is read with limits of the same kind. We ran the exomes of nine Genome in a Bottle people, each called by two variant callers, 18 files in all, with the 19 default modules (`docs/EXOMES.md`). No absent position was inferred as reference in any of them. A module made from association studies reads few of its positions from an exome: a median of 14 of the 342 positions of the coronary module, against 333 from the whole genomes of five of the same people. None of the three ancestry models gave an answer for an exome, and none gave a wrong one. The exomes held little of each score: a median of 0.6% to 20% of the variants of the 33 polygenic scores we tried. The 90% rule therefore withheld the percentile for all 594 pairs of a file and a score. Without that rule, which covered chip files only until 25 December 2026, 504 of the 594 pairs showed a percentile marked reliable, although most of each score had been computed from positions assumed to be reference; for one person a score read the 91st to 92nd percentile from the exome and the 8th from the whole genome. A report on one person does not yet say that its file is an exome. Supplementary S18 gives the run in full.

The just-prs library can score a GRCh37 sample against the PGS Catalog's harmonized GRCh37 files. Annotation reads GRCh38 positions only. The build of a VCF is read from the chromosome lengths its header lists (by the just-vcf library); a GRCh37 file is lifted to GRCh38 when it is normalized, through Ensembl's GRCh37-to-GRCh38 chain, and a file on any other build is refused. The lift works only after a one-time preparation (Section 2.1). The lift has costs. On the Genome in a Bottle (GIAB) HG002 benchmark genome it left 7,314 of 4,033,796 rows behind (0.18%). Of the 3,857,501 lifted rows inside the GRCh38 benchmark regions, 3,843,952 matched the GRCh38 benchmark in position, alleles and genotype (`docs/LIFTOVER.md`). Missing calls are not restored as reference genotypes in a lifted sample, and indels are not moved to their leftmost spelling on GRCh38 (left-aligned), so a module joined by position can miss an indel in a repeat.

A file whose header does not show its build is not read as GRCh38 on trust. Its rows are counted against a table of 100,000 common variants whose position differs between the two builds. A file whose rows show GRCh37 is lifted, one whose rows show GRCh38 is read as written, and one the rows do not settle is refused (`docs/LIFTOVER.md`). One of the Harvard Personal Genome Project files of Section 4.6 is written without a header: it matched 59,246 of these variants at their GRCh37 positions and 11 at their GRCh38 positions. In all 77 public files tested whose header names a build, the rows gave the same build. Reading a GRCh37 file as GRCh38 produces fundamentally wrong results. In a trial on three simulated genomes, drawn from public allele frequencies, such a file lost about 99% of its true results and showed about 47 false ones per person, nearly all of them marked pathogenic or likely pathogenic (`docs/probes/BUILD_FROM_DATA.md` in the repository). A common variant of one build can lie at the position number of a rare disease variant of the other, with the same letters, so the check of the reference letters does not catch it. No real person's file was read in that trial. A report made from a file that was read before this check existed, and whose build is not named, opens with a warning and infers nothing.

The T2T-CHM13 reference, the first complete (telomere-to-telomere) human genome assembly, is not supported.

**Benchmark scope.** Annotation runtime was measured on three whole-genome call sets from three people, all public, and score agreement on one. These benchmarks describe computational performance. Agreement with PLINK2 shows only that, on one genome, the two tools produced close totals under their own matching rules, with absent loci not counted. The benchmarks do not establish predictive accuracy or agreement in rankings across individuals. Nor do they test whether annotations are correct, which depends on two things: whether the cited studies are right, and whether each module records their findings faithfully (which variant, allele and genotype, and what the report says about it).

**Module provenance.** Modules published by others are not treated as accurate by default: community- and AI-generated modules will contain mistakes. Instead of gatekeeping, the platform makes provenance visible, so that a reader can judge how far to trust a module: the curator, method and authorship fields, declared by each module's builder and not verified, can record whether an expert or an AI drafted a module. A field the builder leaves unset takes the format's default value, and a reader cannot yet tell such a default from a declared value. For example, the project's own Pharmacogenomics module, drafted from a ClinPGx release by a script, carries the default curator and method (Table S4).

---

### 5.5 Future Directions

### `@rev R23` (L640–L646) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clean, concrete future-work paragraphs with no style smells; retained verbatim.

---

### 5.6 Conclusion

### `@rev R24` (includes inner `A3c`; L650–L652) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`S21`, `C114`, `S30`, `C60` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, properly scoped conclusion with accurate `0.3.26` attribution and no style smells; retained verbatim.

---

## Backmatter

### Author Contributions, Acknowledgments, and Use of AI Tools

### `@rev N13` (L654–L656) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Section heading; retained verbatim.

### `@rev P7` (includes inner `R25`, `D3`, `C12g`, `C12f`, `C37`, `C12h`, `C38`; L658–L670) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C116` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Author contribution declaration; retained verbatim without alteration.

### `@rev AU3` (L672–L674) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Author acknowledgments declaration; retained verbatim without alteration.

### `@rev V17` (L676–L678) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None (`C117` untouched)
- **Step 1 factual fixes applied:** None
- **Summary of changes:** AI-tool disclosure declaration; retained verbatim without alteration.

### Funding

### `@rev R26` (L682–L684) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Funding declaration; retained verbatim without alteration.

### Code Availability

### `@rev J15` (L688–L690) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Clear, concise source-code and installation availability statement; retained verbatim.

### `@rev P6` (L692–L694) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Concise HuggingFace and module-registry availability paragraph; retained verbatim.

### Data Availability

### `@rev V3` (L698–L700) — PROPOSED REWRITE
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Split the single 579-word Data Availability block into four topical paragraphs and broke two 85–115-word sentences for readability while preserving every URL, DOI, revision hash, date, licence, path, citation, and placeholder note verbatim.

The two personal genomes used in the benchmarks and examples are public on Zenodo: Anton Kulaga's whole-genome VCF (Kulaga, 2026; https://doi.org/10.5281/zenodo.18370498, CC0 1.0) and Livia Zaharia's (Zaharia, 2026; https://doi.org/10.5281/zenodo.19487816, CC BY 4.0). The genomes and answers of Section 4.6 are public: the Harvard Personal Genome Project (https://www.personalgenomes.org/us, whose guidelines name a CC0 waiver or an equivalent public domain licence), the Personal Genome Project UK (https://www.personalgenomes.org.uk/data/, offered as open access data; the page names no licence), both pages as read on 27 December 2026, Genom Austria (https://www.genomaustria.at/unser-genom/, whose page says that all sequencing data are public and names no licence, as read on 2 January 2027), the Genome in a Bottle benchmark call sets (Zook et al., 2016) and the openSNP data dump of 7 April 2025 (CC0). The committed results hold the participant codes and the compared genotypes of the Harvard and the Genom Austria participants only. The HG002 VCF is the public output of the DeepVariant 1.0.0 whole-genome case study (Google, 2020; https://storage.googleapis.com/deepvariant/case-study-outputs/1.0.0/WGS/output/HG002.output.vcf.gz).

The annotation modules of Table 1 are published in the module registry (https://module-registry.just-dna.life, namespace `just-dna-seq`), where each published version is immutable. The versions downloaded on 10 October 2026 and checked by digest are listed with their digests in the benchmark record (`docs/manuscript/benchmarks/a3/env.json`), and Table S4 lists the versions of 25 December 2026; the table of 22 December, whose versions the timing on a cluster node (Section 4.1) ran on, is kept beside it (`supplementary/S4_2026-12-22/`). The reference datasets the platform downloads are published on HuggingFace (https://huggingface.co/just-dna-seq): the PGS Catalog scoring files as Parquet with their cleaned metadata and the ancestry model (just-dna-seq, 2026c; revision db1a17c of 27 September 2026), the reference distributions (just-dna-seq, 2026d; revision 5570095 of 2 September 2026) and the Ensembl Variation cache (just-dna-seq, 2026b). The HuggingFace mirror of the modules (`just-dna-seq/annotators`; just-dna-seq, 2026a), which the platform read by default until 20 December 2026, held a different version from the registry's for each of the ten on 13 December 2026 (the table of that date, `docs/manuscript/v0.9/supplementary/S4_2026-12-13/` in the repository). The benchmark scripts, the record of every run and the generated tables are in the just-dna-lite repository (`docs/manuscript/benchmarks/a3/`) [and in the archived release, DOI to be added]. The just-prs rerun reported in Section 4.2, made with just-prs 0.10.2 (Git tag v0.10.2, commit f15dd7b; PyPI has no 0.10.2 release), is in the just-prs repository (`just-prs/benchmarks/results/2026-10-11/`; https://github.com/dna-seq/just-prs/tree/main/just-prs/benchmarks/results/2026-10-11).

The ancestry models of Section 3.2.2 were built from public data: the 1000 Genomes high-coverage panel (Byrska-Bishop et al., 2022), the harmonized Human Genome Diversity Project and 1000 Genomes resource (Koenig et al., 2024), the allele frequencies in the genome sites files of gnomAD v4.1 (https://gnomad.broadinstitute.org), the public Ukrainian genomes (Oleksyk et al., 2021; GigaDB dataset 100835, CC0) and the Allen Ancient DNA Resource, version 62.0 (Mallick et al., 2024; Harvard Dataverse, https://doi.org/10.7910/DVN/FFIDCW). The tests of Supplementary S19 also read the Estonian Biocentre's public genotype files (https://evolbio.ut.ee/, downloaded on 25 December 2026). The three published model files are in the HuggingFace dataset `just-dna-seq/ancestry-models` (https://huggingface.co/datasets/just-dna-seq/ancestry-models, revision f67d4c4 of 27 December 2026).

The module validation of Section 4.5 read the public summary statistics of FinnGen release 12 (https://storage.googleapis.com/finngen-public-data-r12/summary_stats/release/), the per-phenotype files of the Pan-UK Biobank from its public bucket (`pan-ukb-us-east-1`) and the consensus genotypes of the Genetic Testing Reference Materials programme (https://www.cdc.gov/lab-quality/php/get-rm/reference-materials.html). The regions that are hard to map are those of the Genome in a Bottle genome stratifications (https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/genome-stratifications/). Supplementary Tables S4 and S5 and the worked report row of Supplementary S13 are provided as data files with this article.

### Competing Interests

*(Note: The unmarked first bullet on L704 is an author declaration and is retained verbatim as KEEP AS IS.)*

### `@rev WN9` (L705–L707) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Competing interests declaration; retained verbatim without alteration.

### Ethics Statement

### `@rev V4` (L711–L714) — KEEP AS IS
- **Comments touched (`v0.8/comments.yaml`):** None
- **Step 1 factual fixes applied:** None
- **Summary of changes:** Ethics and consent declaration (including the inline `AUTHOR TODO` HTML comment on L713); retained verbatim without alteration.
