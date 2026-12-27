# **Just-DNA-Lite: a Local-First, Open-Source Platform for Personal Genome Annotation and Polygenic Risk Scoring**

<!-- @rev N12 rounds=1 by=claude:2026-11-23 -->
> **Draft v0.8 (Paper 1 of 2).** This is the platform paper: the local platform and the engines it runs, namely the annotation pipeline, the just-prs scoring library and its `just-prs-mcp` access layer, the no-code module format, the web UI, `just-dna-format` and the module registry. This paper shows how a published module or score is applied to a genome and reported, from the web interface or from an AI assistant. The companion paper shows how new modules are written, checked and published. It is *Creating and Sharing Genomic Annotation Modules with AI: The Just-DNA Ecosystem* (<!-- @rev N6 rounds=2 by=claude:2026-10-15,claude:2026-10-19 -->entered at EASRP 2026 and not selected for the final, so its journal is still to be chosen; draft mirror: `paper2-just-module-creator.md`). See `docs/manuscript/v0.3/manuscript-strategy-v0.3.md` and, for venues, `docs/manuscript/manuscript_journal_strategy.md` (section "Venues, October 2026").<!-- @/rev N6 -->
<!-- @/rev N12 -->

<!-- @rev AU1 rounds=2 by=claude:2026-10-26,co-authors:2026-11-19 -->
**Authors:** Kulaga Anton^1,2,†^, Usanov Nikolay^3,4,†^, Borysova Olga^4^, Karmazin Alexey^3,4^, Koval Maria^4^, Pushkareva Malvina^4^, Zaharia Livia^4^, Fuellen Georg^1^, Tacutu Robi^2,\*^
<!-- @/rev AU1 -->

**Affiliations:**

<!-- @rev AU2 rounds=1 by=claude:2026-10-26 -->
1. Institute for Biostatistics and Informatics in Medicine and Ageing Research, Rostock University Medical Center, Rostock, Germany
<!-- @rev R1 rounds=1 by=robi:2026-09-25 -->
2. Institute of Biochemistry of the Romanian Academy, Bucharest, Romania
<!-- @/rev R1 -->
3. HEALES (Healthy Life Extension Society)
4. SecvADN SRL
<!-- @/rev AU2 -->

<!-- @rev V7 rounds=3 by=claude:2026-10-19,claude:2026-12-13,claude:2026-12-22 -->
† These authors contributed equally. \* Corresponding author: Robi Tacutu.
<!-- @/rev V7 -->

---

## **Abstract**

<!-- @rev C2a rounds=29 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-13,codex:2026-10-19,codex:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,co-authors:2026-11-19,claude:2026-11-20,claude:2026-11-20,claude:2026-11-23,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23,claude:2026-12-25 -->
Researchers with a whole-genome variant file (VCF) can find it hard to annotate it against published databases without programming expertise, and commercial reports do not show how a result was reached. This paper presents Just-DNA-Lite, the core of an open-source ecosystem for reading a personal genome against published evidence on the user's own computer. Its web platform annotates a VCF and computes polygenic risk scores locally, so the genome does not have to be uploaded to a third-party server. Genomes can be grouped into a cohort, a family for example, and a comparison report then gives each variant one row with the result for every member.

What the platform reports comes from modules, versioned tables of variant-trait associations that researchers write with no coding involved. Ready-made modules cover longevity, disease predisposition and drug response. Researchers publish new modules to just-dna-registry, an open registry that works like an app store, where users browse, install and apply them without a new software release. The just-module-creator plugin drafts modules from the literature and public databases with an AI assistant of the researcher's choice.

Every matched variant links to its reported effect and to the sources its module records. Polygenic scores come from just-prs, a library that also works on its own. A polygenic score adds up the published effects of many variants into one number for a genome. just-prs computes the scores of the PGS Catalog, the open database of published polygenic scores, from a cleaned copy of it. It places each score that has an audited reference distribution among a reference population matched to the genome's inferred ancestry. It gives every score a quality label by rules of our own design, which have not been validated against measured performance. It shows every score for a trait side by side, so users see where the models agree and where they differ.

AI assistants can run the same steps through Model Context Protocol servers. On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute; the current release with its 19 default modules, timed on another machine, took about three and a half minutes. The platform is infrastructure for research and education and does not establish the clinical validity of what it reports.
<!-- @/rev C2a -->

## **1. Introduction**

<!-- @rev JA1a rounds=1 by=claude:2026-10-27 -->
### **1.1 Background and Significance**
<!-- @/rev JA1a -->

<!-- @rev P1 rounds=3 by=claude:2026-10-19,codex:2026-10-19,claude:2026-10-28 -->
Researchers who receive raw variant files (VCFs) containing millions of variants
<!-- @/rev P1 -->
<!-- @rev C4 rounds=11 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-19,claude:2026-10-27,claude:2026-10-27,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22 -->
can find it hard to annotate them against published databases without bioinformatics and programming expertise (Chen et al., 2023), and acquiring that expertise takes time away from the questions they set out to answer. Consumers face the same barrier (O'Daniel et al., 2025). Many of those surveyed turned to outside tools: in a survey of 1,137 customers recruited through social media, 89% had downloaded their raw data and 94% of those had used at least one third-party interpretation tool (Nelson et al., 2019).
<!-- @/rev C4 -->

<!-- @rev C3 rounds=11 by=robi:2026-09-25,claude:2026-10-10,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,co-authors:2026-11-19,claude:2026-11-19,claude:2026-12-22 -->
Raw variant data come from genotyping arrays or from sequencing: some direct-to-consumer companies offer exome or genome sequencing, some of them as a data file without interpretation (O'Daniel et al., 2025). While the National Human Genome Research Institute (NHGRI) estimates that the first human genome cost US$500 million to US$1 billion (NHGRI, 2021), by 2025, manufacturers advertised the sequencing of a human genome for US$80 to US$200 (Illumina, 2023; Ultima Genomics, 2025). Clinical laboratory studies report higher costs after including labour, computing and analysis, with estimates depending on the workflow and costing scope (Mordaunt et al., 2024; Ehman et al., 2025).<!-- @/rev C3 -->

<!-- @rev R3 rounds=11 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22 -->
Existing ways of reading a personal genome range from commercial reports to command-line research tools. Commercial platforms such as DNA Complete (formerly Nebula Genomics) and Dante Labs provide curated reports, but the curation is opaque: users cannot verify which polymorphisms contributed to a score, whether the methodology is appropriate for their ancestry, or how findings were weighted. At the other end, research-grade tools such as PLINK (Chang et al., 2015), ANNOVAR (Wang et al., 2010) and VEP (McLaren et al., 2016) are powerful, and each is still maintained and was updated within the last two years (Table S7). Running them on one's own computer means working at the command line and, for the annotators, installing their annotation data. <!-- @rev C36a rounds=13 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->Open-source projects between the two each cover part of the task, such as local annotation with installable modules (OpenCRAVAT; Pagel et al., 2020), ancestry-normalized scoring of models from the PGS Catalog, the open database of published polygenic scores (pgsc_calc, Lambert et al., 2024; GenoPred, Pain et al., 2024), or access to a genome from an AI assistant (GeneChat MCP; Costello, 2026). Table S7 compares the documented features of 24 tools for personal-genome annotation, polygenic scoring and AI-assisted interpretation; none of them documents a graphical interface, annotation sets that users add as data tables without writing code, PGS Catalog scoring and ancestry-matched percentiles together. None documents in full both a local graphical interface and annotation sets added without code.<!-- @/rev C36a -->
<!-- @/rev R3 -->

<!-- @rev R4 rounds=15 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13 -->
<!-- @rev N11a rounds=2 by=claude:2026-10-28,claude:2026-12-22 -->
Our own starting point was longevity research: the first generation of this platform was built to read a personal genome against studies of longevity (Kulaga et al., 2024), and longevity remains the subject of its worked example (Section 3.1, Table 1).<!-- @/rev N11a --> The genetics of longevity also shows why annotation content has to be easy to add and revise: its evidence keeps moving. After correction for extrinsic mortality, the intrinsic heritability of lifespan has been estimated at about 50%, against 20–25% in twin studies (Shenhar et al., <!-- @rev V16 rounds=1 by=claude:2026-10-19 -->2026<!-- @/rev V16 -->). Genetic association studies have repeatedly linked loci such as APOE and FOXO3 to longevity (Broer et al., 2015; Caruso et al., 2022). LongevityMap within the Human Ageing Genomic Resources (HAGR) (Tacutu et al., 2018) compiled thousands of variants tested for association with longevity. Our longevity module began as a port of that database; it has since been extended from later literature and then re-curated from the evidence (Section 3.1). A platform should therefore let annotation modules be added and revised without a new software release.
<!-- @/rev R4 -->

<!-- @rev J3 rounds=6 by=claude:2026-10-13,claude:2026-10-26,claude:2026-10-26,claude:2026-11-19,claude:2026-12-13,claude:2026-12-22 -->
Such a platform has to be usable without programming expertise, transparent in its methods and extensible without code. It also has to protect privacy. Genomic data are among the most sensitive personal information, and uploading them to third-party servers carries risks (Gerke et al., 2025; Ram et al., 2025; LoTempio et al., 2025) that both individuals and regulations such as the General Data Protection Regulation (GDPR) seek to avoid.
<!-- @/rev J3 -->

<!-- @rev JA1b rounds=1 by=claude:2026-10-27 -->
### **1.2 Overview of Just-DNA-Lite**
<!-- @/rev JA1b -->

<!-- @rev R5 rounds=2 by=robi:2026-09-25,codex:2026-10-19 -->
<!-- @rev C5 rounds=9 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,co-authors:2026-11-19,claude:2026-12-13 -->
Just-DNA-Lite is a local, open-source platform for annotating a personal genome and computing polygenic scores. We developed it as a ground-up rewrite of Just-DNA-Seq (Kulaga et al., 2024), whose first generation (Generation I)<!-- @rev N11b rounds=1 by=claude:2026-10-28 -->, built for longevity research,<!-- @/rev N11b --> was a set of annotation and report modules for OakVar, a Python variant-analysis framework derived from OpenCRAVAT (Pagel et al., 2020). Just-DNA-Lite (Generation II) removes the OakVar dependency and uses a standalone annotation engine. It also replaces Python-based annotation plugins with declarative modules discoverable from configured sources (Section 2.2). Supplementary S1 describes Generation I, and Figure S1 gives a historical overview of its module domains.
<!-- @/rev C5 -->
<!-- @/rev R5 -->

<!-- @rev C6 rounds=10 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-19,codex:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,co-authors:2026-11-19 -->
The resulting workflow lets users choose published annotation content, apply it to their own genome and inspect the evidence behind the report. The reusable just-prs scoring library adds polygenic scores and reference-population comparisons to the same web interface. Researchers can contribute new annotation modules through the open-source registry, and Model Context Protocol (MCP) servers let AI assistants call the annotation and scoring operations as tools instead of writing their own analysis code. Researchers, including citizen scientists, with different needs enter this workflow at different points; Box 1 names the user groups and where each starts.
<!-- @/rev C6 -->

<!-- @rev F1 rounds=22 by=claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,co-authors:2026-11-19,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25,claude:2026-12-25,claude:2026-12-25,claude:2026-12-25 -->
**Key features.**

- **Polygenic scores with the context to read them.** The PGS Catalog publishes polygenic score models as scoring files; just-prs computes them for a genome and adds what a reader needs to judge each result. It infers the genome's ancestry, places each score that has an audited reference distribution as a percentile in the matching 1000 Genomes reference population, reports how much of the score the genome covers, labels the result's quality and groups all models for a trait so that their agreement and disagreement are visible. The scoring files, cleaned metadata and audited reference distributions, for 6,117 scores across 778 traits, are downloaded on first use, so users do not need to assemble these (Sections 3.2 and 4.3).
- **An app store for annotation modules.** Modules are data: versioned tables of variant-trait associations with their sources, written as CSV and YAML without code. Researchers publish them to just-dna-registry, and users browse them in the web interface's Module Catalog (Supplementary Figure S2), install them and apply them to their genome, with no new software release (Table 1; Section 3.4).
- **Fast.** On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute (Section 4.1). The configured Generation I workflow, which also ran a gene mapper and database annotators, took more than a hundred times longer on the same call sets; against a whole-genome reference database the gap was about 34-fold (two runs of each system). From a prepared genome, just-prs computed half of 100 early PGS Catalog scores in under a tenth of a second each and the largest in under three seconds, so all models for a trait can be scored together (Sections 4.1 and 4.2; Supplementary S3).
- **Cohorts and comparison.** Samples can be grouped into a named cohort, a family for example, and annotated or scored together. A comparison report then gives each variant one row with every member's genotype, result and effect size, the positions where the members differ first (Figure 1; Section 2.3). A cohort's Family tab estimates how every two members are related, as a check on the files and their family labels and not a paternity test (Section 2.3). Whether a comparison helps a reader more than the single reports was not evaluated.
- **Ancestry at three levels of detail.** The superpopulation that selects a score's reference population has five groups. Beside it, the interface and the report show two finer answers that select nothing: a probability for each of 68 reference populations, and a mixture of eight gnomAD genetic-ancestry groups. The first was tested on held-out people of its own panel and the second on simulated mixtures only (Sections 3.2.2 and 4.4).
- **Three ways in.** The main operations are available in three ways. The first is the web interface. The second is an AI assistant, such as Claude Code, Codex, Cursor or another MCP client. It reaches them through installable plugin skills and two MCP servers: the Just-DNA-Lite server for samples, modules, annotation jobs and results, and just-prs-mcp for polygenic scores. Section 3.2.1 says for which clients each documents its set-up. The third is the Python libraries and command-line tools published on PyPI (just-prs, prs-ui, just-dna-format, just-dna-compiler and the just-dna-registry client). Not every operation is offered in all three: the two further ancestry models of Section 3.2.2 and the variant-effect model of Section 3.5 are started from the web interface or the command line and have no MCP tool.
- **Evidence a reader can follow.** Each matched variant in a report leads to its reported effect, the module's conclusion and its sources, and each polygenic score to its PGS Catalog model, coverage and reference population (Figure 4; Sections 3.1 and 3.2). The links show what each module's curators recorded; whether a module records its sources faithfully was not tested (Section 5.4).
- **Local.** Annotation and scoring run on the user's computer. Reference data are downloaded; the genome is not uploaded (Section 5.2).
<!-- @/rev F1 -->

<!-- @rev N8 rounds=14 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,co-authors:2026-11-19,claude:2026-11-23,claude:2026-12-02,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->
![](figures/figure-1-cohort-interface.png){width=100% alt="Two screenshots with numbered marks. Top: the web interface with the cohort Anton & Livia open on its About cohort tab. A left panel lists the user's cohorts and an example cohort; a banner carries a New analysis menu; tabs name About cohort, Reports, Polygenic scores, Ancestry, Annotated tables and Analysis runs; a table lists the two members with file, genome build, sex, licence and number of modules. Bottom: two rows of the Coronary Artery Disease table of a comparison report, with columns for gene, evidence tier, evidence, how the effect was measured and one column for each person. In the LPA row one person's genotype is marked inferred and the other's is marked higher risk; in the CDKN2B-AS1 row both people have the same genotype, marked higher risk, with effect bars of equal length."}

**Figure 1. The cohort interface and a comparison report.** (**a**) A cohort of the two public genomes analysed in this paper, those of A.K. and L.Z., open in the web interface (Section 2.3): (1) the user's cohorts and the built-in example cohort; (2) the menu that starts an analysis for every member; (3) the results by kind, as tabs; (4) the members, each with its genome build, licence and number of modules run. (**b**) The first two rows of the Coronary Artery Disease table in the report that compares the two genomes: (5) one row per position, with a badge that says whether the genotypes differ; (6) the module's evidence tier; (7) the studies, their populations and whether these include each person's inferred ancestry; (8) one column per person, where "inferred" marks a genotype that the file does not list and the software takes as the reference genotype (Section 2.1, Supplementary S12); (9) the effect, drawn as the study's per-copy estimate times the person's copies of the allele studied. In the first row one genotype was read from the file and the other was inferred; in the second both people carry the same genotype. The screenshots were taken on 25 December 2026 from a local installation, with the 19 default modules in the versions published between 23 and 25 December 2026 (the capture record beside the figure file lists them); the numbered marks and the legends under each panel were added by the capture script. The results shown are those of two public genomes and illustrate the interface; they are not evaluated here.
<!-- @/rev N8 -->

<!-- @rev F2 rounds=11 by=claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-19,claude:2026-11-20,claude:2026-11-20,claude:2026-11-21,claude:2026-11-22,claude:2026-12-13,claude:2026-12-15 -->
**Box 1.** Who Just-DNA-Lite is for, and where each user starts.

| User | What they can do | Where to start |
|---|---|---|
| Researchers, including citizen scientists, with a genome from a sequencing provider | Read their own VCF (on the GRCh38 human reference genome, or on GRCh37, lifted to GRCh38) against longevity, disease-predisposition, drug-response and other modules, and see where they fall for thousands of polygenic scores, with the studies and models behind each result, without uploading the genome to the Internet | The web interface installed on their own computer from a terminal (installation steps under Code Availability), after trying the public demonstration (https://lite.just-dna.life/) |
| Researchers in ageing, genetics or a trait domain | Turn a curated variant list or a literature review into a versioned module that others can install; apply published modules to study genomes; compare all available models for a trait side by side | The module format (CSV and YAML) or the just-module-creator plugin in their AI assistant; the registry |
| Bioinformaticians and software developers | Use scoring, percentiles, ancestry inference and the module format inside their own pipelines; read every result as Parquet in Python, R or DuckDB | The PyPI libraries and command-line tools; the MCP servers |
| Users of AI assistants | Ask in plain language while the assistant runs annotation and scoring through typed tools and reads the results, instead of the assistant writing its own analysis code | The two MCP servers and the plugin skills |
| Educators and students | Show how variant annotation and polygenic scores work, and where models disagree, on real public genomes | The public demonstration (https://lite.just-dna.life/), which offers public genomes |
<!-- @/rev F2 -->

## **2. System and Methods: Platform Architecture**

<!-- @rev J4 rounds=3 by=claude:2026-10-13,claude:2026-12-22,claude:2026-12-25 -->
The architecture separates local computation, annotation content and user interfaces. The pipeline reads annotation modules (Section 2.2) as data, so the set of modules can change independently of the application code. Columnar storage with streaming operations limits memory use. A web application is the main interface, and MCP servers offer AI assistants annotation, polygenic scoring and comparison as tools with declared inputs and outputs (Section 3.2.1). Figure 2 shows how the parts fit together.

<!-- @rev C131 rounds=5 by=claude:2026-11-20,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->
![](figures/figure-system-overview.png){width=100% alt="Diagram in three panels. Panel a, making and sharing an annotation module: published evidence leads to just-module-creator, where an AI assistant drafts the tables or a person writes them by hand, then to just-dna-enricher, which finds each variant's position and alleles in Ensembl, to just-dna-compiler, which checks the tables and packs them with a version and checksums, and to just-dna-registry, which publishes a fixed version anyone can install; a bar under the four names just-dna-format as their shared rules. An arrow labelled installed modules leads to panel b, reading a genome on the user's own computer: a genome file in VCF format goes to just-vcf, which reads it and lifts GRCh37 positions to GRCh38, and then to a prepared genome that just-dna-pipelines filters for quality. Four steps read the prepared genome: just-dna-pipelines matches genotypes to installed modules, just-prs adds up polygenic scores and places them in a reference group, the ancestry models find the nearest reference populations, and KronGenome F, in a dashed box, predicts how a single-letter change alters splicing and open chromatin. The first three lead to a report for one person, a cohort comparison and files; KronGenome F leads by a dashed arrow to a separate prediction report. Panel c, three ways to start a run: the web interface, AI assistants through MCP for annotation, scores and comparison, and the command line with the Python libraries. A legend marks reference data kept on the computer and the dashed outline of the research model."}

**Figure 2. How the components of Just-DNA-Lite work together.** (**a**) Making a module. Tables written by hand, or drafted by an AI assistant with the just-module-creator plugin, are completed with positions and alleles from Ensembl (just-dna-enricher), checked and compiled (just-dna-compiler) and published as a fixed version (just-dna-registry); just-dna-format holds the rules all of them share (Sections 2.2 and 3.4). (**b**) Reading a genome. just-vcf reads the VCF and, where needed, lifts it from the GRCh37 to the GRCh38 reference genome; just-dna-pipelines filters it for quality and stores it as one Parquet file (Section 2.1). Module annotation, polygenic scoring with just-prs (Section 3.2) and the ancestry models (Section 3.2.2) read that file, and their results meet in the report for one person and in the comparison of a cohort (Section 2.3). A KronGenome model, a research model at an intermediate training checkpoint (the panel names KronGenome F, the default until 25 December 2026; Section 3.5), predicts the effect of single-nucleotide variants, by default those the annotation matched; its report is separate (Section 3.5). (**c**) Ways to start a run. AI assistants reach annotation, scoring and comparison through MCP servers; the ancestry models and KronGenome F are started from the web interface or the command line. The small pictures inside the boxes are schematic, not data. Drawn for this paper from the code.
<!-- @/rev C131 -->
<!-- @/rev J4 -->

### **2.1 Annotation Pipeline**

<!-- @rev T1 rounds=6 by=codex:2026-10-19,claude:2026-10-22,claude:2026-10-27,claude:2026-10-28,claude:2026-12-15,claude:2026-12-22 -->
The standalone annotation engine reads VCFs with the just-vcf library, which is built on polars-bio (a genomics library with a Polars interface; Wiewiórka et al., 2025), and uses Polars (Vink et al., 2026) for columnar processing and DuckDB for joins too large for memory (out-of-core joins).
<!-- @/rev T1 -->

<!-- @rev J5 rounds=4 by=claude:2026-10-13,claude:2026-10-26,claude:2026-12-13,claude:2026-12-22 -->
The pipeline runs on Dagster<!-- @rev V8 rounds=1 by=claude:2026-10-19 --> (Dagster Labs, 2026)<!-- @/rev V8 -->, a workflow orchestrator that records where each result came from (its data lineage) and, for every step, its duration, CPU use and peak resident memory. An annotation run proceeds as follows:
<!-- @/rev J5 -->

1. <!-- @rev J6 rounds=7 by=claude:2026-10-13,claude:2026-10-27,claude:2026-12-15,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->**VCF ingestion.** The user supplies a VCF or VCF.gz file as delivered by a sequencing provider, downloaded from a public genome repository or produced by their own pipeline; Just-DNA-Lite does not perform sequencing, alignment or variant calling. A raw download from the 23andMe or AncestryDNA genotyping chips is accepted as well and is read as a chip, with the limits Section 5.4 gives. The file is on the GRCh38 reference, or on GRCh37, in which case it is lifted, its positions converted to GRCh38, in step 2 (Section 5.4). The lift needs Ensembl's chain file and both reference assemblies, about 2.2 GB fetched once with `pipelines prepare-liftover`; until they are in place a GRCh37 file is refused.<!-- @/rev J6 --> <!-- @rev N5 rounds=5 by=claude:2026-10-10,claude:2026-10-13,claude:2026-10-28,claude:2026-10-28,claude:2026-12-15 -->The file is read with the just-vcf library, built on polars-bio (Wiewiórka et al., 2025).<!-- @/rev N5 --> <!-- @rev JP1 rounds=1 by=claude:2026-12-25 -->A VCF can also be made from whole-genome sequencing reads with just-pipelines (https://github.com/dna-seq/just-pipelines), a separate project of the same organisation, whose `dna` pipeline writes the variant file that Just-DNA-Lite opens. Its documentation says that it is for research and not for diagnosis, and that the pipeline has run on simulated data with its accuracy measured on the HG002 reference sample; this paper does not evaluate it, and no result reported here comes from a file it made.<!-- @/rev JP1 -->
<!-- @rev R6 rounds=8 by=robi:2026-09-25,claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22 -->
2. **Normalization.** The raw VCF is quality-filtered (configurable in `modules.yaml`, the platform's configuration file): only variants passing specified FILTER values (by default, PASS and ".") are retained, with minimum depth (DP ≥ 10) and quality (QUAL ≥ 20) thresholds that are on by default and can be turned off. Each threshold applies only where a record states that value: a passing record that states neither depth nor quality is judged by its FILTER value alone. <!-- @rev N4 rounds=3 by=claude:2026-10-10,claude:2026-10-27,claude:2026-12-22 -->Chromosome names lose their "chr" prefix ("chr7" becomes "7") for consistency with annotation databases, and the join of step 3 matches the mitochondrial genome whether the VCF names it "chrM", "M" or "MT".<!-- @/rev N4 --> The normalized data are written as a Parquet file, which is the shared input for all downstream annotations.
<!-- @/rev R6 -->
3. <!-- @rev J19 rounds=10 by=claude:2026-10-13,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-12-22,claude:2026-12-25 -->**Module annotation.** For each selected annotation module, the pipeline performs a Polars streaming join between the normalized VCF Parquet and the module's lead table, the table that lists its variants and their genotypes (for most modules, `weights.parquet`). The join is by chromosome, position and genotype, with the reference allele required to agree where the module states one. Genotypes, the alleles the sample carries, are compared as written. An insertion or deletion (indel) inside a repeated stretch can be written at more than one position, so the engine also looks at the sample's indel records within 10 bases of each indel that a module lists. When exactly one such record is shown to be the module's change, which means that both ways of writing it turn the reference bases they name into the same sequence, it is read at the module's position, and the report row also shows how the file writes it. When this cannot be shown from the two records alone, or when two records qualify, the position is counted as not read, with that reason, and is never inferred to be the reference genotype. No reference genome is consulted for the comparison, so some indels that are in fact the same change stay unread: an empty report section for a disease-predisposition module still does not show that the genome carries none of the module's indels. Older modules without coordinates are joined by rsID and genotype; such a module is listed as not read, with the reason, when the VCF carries no rsIDs.<!-- @/rev J19 -->
4. <!-- @rev P2 rounds=6 by=claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-11-29,claude:2026-11-29 -->**Ensembl annotation (optional).** When enabled, the pipeline also joins the normalized VCF against the Ensembl Variation database<!-- @rev V9 rounds=3 by=claude:2026-10-19,claude:2026-10-26,claude:2026-12-13 --> (Dyer et al., 2025), using DuckDB with configurable memory limits.<!-- @/rev V9 --> For each variant that the database lists at the same position with the same alleles, it adds the rsID, the variant class, the predicted consequence with the gene and transcript affected, the ClinVar clinical significance, scores from variant-effect predictors and population allele frequencies. The database is cached locally as chromosome-level Parquet files, downloaded from HuggingFace and checked against each file's published size and SHA-256.<!-- @/rev P2 -->
5. **Report generation.** Annotated results are written as Parquet files and rendered as downloadable<!-- @rev V10 rounds=1 by=claude:2026-10-19 --> HTML reports, which a browser can print to PDF<!-- @/rev V10 -->.

<!-- @rev I3 rounds=10 by=codex:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22 -->
Step 3 matches only the genotypes that a VCF lists. The annotation engine also handles one kind of genotype that a VCF does not list, and reports mark it as inferred, separately from the called genotypes. A variant-only call set has no record where the genome carries the reference allele on both copies, so a module row for that homozygous-reference genotype finds nothing to match. For whole-genome call sets of this kind, the engine can restore such rows at positions within 10 kb of a called variant (the default), and reports label them as inferred; Supplementary S12 gives the rules. This is distinct from the optional restoration in polygenic risk score (PRS) computation described in Section 3.2.
<!-- @/rev I3 -->

<!-- @rev P3 rounds=1 by=claude:2026-10-19 -->
### **2.2 Annotation Modules as Data**
<!-- @/rev P3 -->

<!-- @rev R7 rounds=4 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,claude:2026-12-22 -->
In Just-DNA-Lite, annotation modules are data, not executable plugins: the annotation engine reads their published Parquet tables directly. Most modules belong to one family, whose lead table `weights.parquet` lists each variant's genotypes with an optional weight, a signed number the module's author assigns to a genotype. `annotations.parquet` and `studies.parquet` accompany it when available; other module families have a different lead table.
<!-- @/rev R7 -->

<!-- @rev R8 rounds=5 by=robi:2026-09-25,claude:2026-10-26,claude:2026-10-28,claude:2026-12-13,claude:2026-12-22 -->
For researchers creating new modules, a separate authoring route accepts `module_spec.yaml` and CSV tables such as `variants.csv` and `studies.csv`. The `just-dna-compiler` library validates and compiles these specifications into Parquet tables and a manifest, a file that records the module's identity, file hashes and version, when a user registers a module of their own (Figure 3). Documentation and thumbnails may accompany the module. <!-- @rev C10 rounds=3 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-28 -->CSV files are used only for authoring: at runtime the platform reads the compiled Parquet tables, so existing Parquet modules need no CSV files.<!-- @/rev C10 -->

<!-- @rev C133 rounds=1 by=claude:2026-11-20 -->
![](figures/figure-module-lifecycle.png){width=100% alt="Diagram of a module's life. An author writes module_spec.yaml, variants.csv and studies.csv, optionally drafted with the just-module-creator plugin. just-dna-compiler validates and compiles them into Parquet tables and a manifest. The module is published to just-dna-registry or another source, discovered and installed through the Module Catalog, and read by the annotation engine."}

**Figure 3. The life of an annotation module.** A researcher writes the module as a YAML specification and CSV tables, without code, optionally drafted by an AI assistant with the just-module-creator plugin (Section 3.4). just-dna-compiler validates and compiles them into Parquet tables and a manifest that records the module's identity, integrity and version. The module is published to just-dna-registry or to any source listed in `modules.yaml`, and users discover and install it in the Module Catalog with no software update; the annotation engine reads only the compiled tables. Drawn for this paper from the text.
<!-- @/rev C133 -->
<!-- @/rev R8 -->

<!-- @rev J7 rounds=3 by=claude:2026-10-13,claude:2026-12-13,claude:2026-12-22 -->
The `just-dna-format` library defines two things: the specification an author writes, and the rules for a compiled module's manifest, integrity checks and versioning. Module discovery, the platform's search of its configured sources for modules, reads a module's declared files from its manifest, or finds the tables directly in older Parquet modules that have none.
<!-- @/rev J7 -->

<!-- @rev R9 rounds=13 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-11-29,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22 -->
The sources of modules are configured in `modules.yaml`. The platform reads the repository's default copy of that file together with a local working copy, which holds the changes a user makes while the platform runs. Sources may include HuggingFace datasets, GitHub repositories, HTTP/HTTPS servers, cloud storage or local paths, all read through the fsspec file-system library. The open-source `just-dna-registry` service (https://module-registry.just-dna.life) lets users submit and share their own annotation modules and browse and retrieve versioned modules contributed by others. Artifact manifests provide identity and integrity information. When a module's files are on the user's computer, as for an installed or locally compiled module, each annotation run recomputes their hashes and the module's digest, a single hash over the list of files with their hashes and sizes, and compares them with its manifest, when it has one. For a module installed from the registry it also checks that the manifest names the registry as the compiler. A mismatch is shown as a warning at the top of the module's report section. A module read in place from a remote source, or one that has no manifest, is reported as not checked. The check establishes that the files match the recorded artifact, not that its scientific claims are correct.
<!-- @/rev R9 -->

<!-- @rev C66 rounds=1 by=claude:2026-11-20 -->
### **2.3 Web Interface**
<!-- @/rev C66 -->

<!-- @rev R10 rounds=16 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-13,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-11-29,claude:2026-11-29,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25,claude:2026-12-25,claude:2026-12-25 -->
The interface is organised around samples and cohorts (Figure 1a). A sample is one person's genome file, and a cohort is a named group of samples, a family for example. The left side lists the user's cohorts and an example cohort made of the two public genomes analysed in this paper. Files arrive in its Sample editor or inside an open cohort, uploaded from the computer or imported from a Zenodo record; a file added inside a cohort joins that cohort. A sample and a cohort open on the same tabs, for reports, polygenic scores, ancestry and the runs made so far, and a sample also lists its files. A *New analysis* menu starts module annotation (including the optional Ensembl annotation) or polygenic scoring, for one sample or for every member of a cohort at once. An annotation run writes <!-- @rev V12 rounds=2 by=claude:2026-10-19,claude:2026-10-26 -->one HTML report per run, with a section for each selected module<!-- @/rev V12 -->. Each report section opens with summary counts, and each matched variant opens to the module's conclusion, its text about that genotype and its sources (Figure 4). Registry modules are installed from a Module Catalog (Supplementary Figure S2). Users can browse the full variant table with sorting, filtering and search, including the columns the optional Ensembl annotation adds. All data can be exported as Parquet for downstream analysis in Python, R, DuckDB or any Arrow-compatible tool. The interface is built with the Astro and Solid web frameworks and is served by the application's own HTTP API. An earlier interface, written in Python with Reflex<!-- @rev V11 rounds=1 by=claude:2026-10-19 --> (Reflex, 2026)<!-- @/rev V11 -->, is still shipped.
<!-- @/rev R10 -->

<!-- @rev CR1 rounds=2 by=claude:2026-12-25,claude:2026-12-25 -->
**Reports for several people.** For a cohort, the same menu starts a comparison, which writes one report for all its members (Figure 1b; the command line has it as `pipelines compare-report`). A module's rows are joined by variant, so each position is one row with a group of columns for each person: the genotype, whether it was read from the file or inferred, the result and the size of the effect. Positions where the people differ come first. Effect bars share one scale, so bars of equal length mean equal effects for different people. Where a position has a result for one person and none for another, the row gives the reason recorded in that person's own run. A comparison is refused when the samples were annotated with different versions of a module, unless the user allows it, and the module's section then says so. We describe what a comparison shows; whether it helps a reader more than the single reports was not evaluated.
<!-- @/rev CR1 -->

<!-- @rev RL1 rounds=1 by=claude:2026-12-25 -->
**Relatedness within a cohort.** A cohort's Family tab estimates how every two of its members are related and sets the estimate beside the family labels the user gave the samples (a role, and links to a father and a mother); the command line has it as `pipelines kinship`. Its purpose is a check on the files: one file uploaded under two names, or a label typed wrong. It is not a paternity test, and the interface says so. The estimate is the KING-robust kinship coefficient (Manichaikul et al., 2010), which needs no allele frequencies and so no reference population. It is computed over autosomal single-nucleotide sites that pass the quality filter. Where one file has a variant and the other has no record, the other is read as reference only if it is a whole genome and the position lies outside the regions that the Genome in a Bottle consortium lists as hard to map or duplicated. Every fault in a file lowers the estimate and none raises it. A pair read from an exome, a chip, a lifted file or a shallow file is therefore reported as a lower bound, and a disagreement with a label is shown only where no fault in a file could explain it. On public Genome in a Bottle data, the six parent-and-child pairs among nine exomes were named as such and the other 30 pairs as unrelated, with each of two variant callers; among five whole genomes of the same people, the two parent-and-child pairs were named and the other eight pairs read as unrelated (`docs/KINSHIP.md`). The two public genomes of the example cohort read as unrelated. Full siblings and more distant relatives were not measured on public data, since the public sets at hand hold none; they are covered only by simulated families in the tests.
<!-- @/rev RL1 -->

<!-- @rev N7 rounds=4 by=codex:2026-10-19,claude:2026-10-28,claude:2026-11-22,claude:2026-12-13 -->
Users can install and run the web interface on their own computers to analyse their personal genomes locally; in this paper, 'web interface' means that local installation. The public demonstration at https://lite.just-dna.life/ offers public genomes on which to try the platform; a private genome belongs on a local installation and should not be uploaded there.
<!-- @/rev N7 -->

## **3. Algorithm and Implementation: Annotation Modules and Polygenic Scoring**

<!-- @rev R11 rounds=4 by=robi:2026-09-25,claude:2026-10-19,claude:2026-10-28,claude:2026-12-22 -->
Just-DNA-Lite ships with a default set of annotation modules, which illustrate the module system across several trait domains. <!-- @rev C13a rounds=7 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-19,claude:2026-10-28,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22 -->Some are curated from the published literature, by experts or by AI agents as each module's manifest declares. The others are derived from public databases (ClinVar, Landrum et al., 2025; ClinPGx, formerly PharmGKB, Whirl-Carrillo et al., 2021).<!-- @/rev C13a --> The platform is designed so that other researchers, such as bioinformaticians and geneticists, can add their own modules without writing code, either by hand or with AI assistance (Section 3.4). The modules annotate user variants against published variant-trait association databases; they do not perform clinical interpretation or generate diagnoses.
<!-- @/rev R11 -->

<!-- @rev R12 rounds=6 by=robi:2026-09-25,claude:2026-10-19,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->
The default set began in Generation I, the OakVar-based Just-DNA-Seq (Kulaga et al., 2024), which was built around longevity and longevity-associated traits. Until December 2026 Generation II shipped ten modules: counterparts of the nine Generation I modules, most of them ported largely unchanged, and Pathogenic, which Generation I did not have (Supplementary S1). Since then most of the literature-curated modules have been rebuilt from the published studies and new ones added, so the default set of 25 December 2026 holds 19 modules (Table 1). They serve as worked examples of the no-code module format rather than as a definitive trait catalogue.
<!-- @/rev R12 -->

<!-- @rev T2 rounds=5 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-28,claude:2026-10-28,claude:2026-12-22 -->
The default collection brings together longevity-associated variants, common variants associated with disease risk and with everyday traits, pathogenic variants from ClinVar and drug-response associations (Table 1).
<!-- @/rev T2 -->

<!-- @rev C13b rounds=12 by=robi:2026-09-25,claude:2026-10-10,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-21,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->
**Table 1.** The 19 annotation modules that the platform installs by default from the module registry (namespace `just-dna-seq`), as the registry served them on 25 December 2026. Seventeen of the 19 versions were published on 23 December 2026 and two, Skin and looks and Sleep, rhythm and quirks, on 24 December. Variants and genes are the counts each module's manifest states; papers are the distinct papers the module's studies cite, counted by PubMed identifier; Longevity genetics cites 53 by identifier and one preprint by its DOI. A dash marks a count the module's tables do not hold: Your genes and medicines lists positions of one gene and no single variants, and it and Pharmacogenomics cite a guideline or a database release and no papers (Supplementary Table S4). Cardio and Cancer take their variants from the ClinVar release of 2026-11-15 and Pathogenic from the release of 2026-06-27, as each module's record of its sources states; all three place their variants on the genome with the release of 2026-12-08. The last column gives the authorship each manifest declares; it is stated by whoever builds the module and is not verified (Section 3.4). The module validation (Section 4.5) and the timing on a cluster node (Section 4.1) ran on the versions of 22 December 2026, one release earlier for each module. Sixteen of the 19 hold the same rows in every table on both dates. Three changed: Skin and looks gained a section on actinic keratosis with 77 variants, Statin response genetics gained the CPIC tables of CYP2C9 for fluvastatin, and Sleep, rhythm and quirks was reworded with its variants unchanged. The speed benchmark of Table 2 ran on an earlier set, named in Section 4.1. The counts and the comparison of the two dates are recorded in the repository (`docs/manuscript/v0.8/module-counts-2026-12-25.md`). For four modules the manifest's count differs from the count read from the module's own tables (Coronary, 284 and 285 genes; Gut, liver and teeth, 595 and 596 variants; Superhuman, 74 and 80 variants; Pathogenic, 308,990 and 309,398 variants); the record gives both. Supplementary Table S4, a separate table file, gives for each of the 19, and for two further modules of the same namespace that are not installed by default, its artifact digest, the authorship its manifest declares, how its variants were chosen, the source databases with their release and every paper it cites.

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
| Statin response genetics | 0.3.0 | Statin exposure, muscle symptoms and LDL response; SLCO1B1, ABCG2 and, for fluvastatin, CYP2C9 results follow the CPIC guideline, with 123 positions of SLCO1B1 and CYP2C9 read as gene versions | 9 | 8 | 11 | AI agent |
| Your genes and medicines | 0.1.2 | Clopidogrel response from CYP2C19, read from 5 positions as a pair of gene versions (60 pair rows) under the CPIC guideline | — | 1 | — | AI agent |
| Superhuman | 2.4.5 | Rare protective and enhancing alleles from the Church laboratory's list | 74 | 28 | 29 | Not stated |
| Cardio | 2.1.2 | ClinVar pathogenic and likely pathogenic variants in cardiac-disease genes | 61,828 | 294 | 8,701 | Olga Borysova, Alex Karmazin, Maria Koval, just-dna-seq |
| Cancer | 2.1.2 | ClinVar pathogenic and likely pathogenic variants in cancer-predisposition genes | 72,832 | 288 | 9,811 | Olga Borysova, Alex Karmazin, Maria Koval, just-dna-seq |
| Pathogenic | 2.0.2 | Genome-wide ClinVar pathogenic and likely pathogenic variants | 308,990 | 4,793 | 51,758 | just-dna-seq (human and AI) |
| Pharmacogenomics | 1.0.5 | Drug response by genotype from the ClinPGx (PharmGKB) clinical annotations at evidence levels 1A to 2B: 1,531 annotation rows for 65 drugs | 154 | 35 | — | just-dna-seq (human and AI) |

<!-- @/rev C13b -->

### **3.1 Longevity Variants Module (example)**

<!-- @rev P4 rounds=19 by=claude:2026-10-19,codex:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-16,claude:2026-12-21,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23,claude:2026-12-25 -->
The Longevity Variants module (published as Longevity Map) connects an individual's genotypes to studies of lifespan, healthspan and survival to old age, with each finding's sources available for inspection. Version 1 is a port of the LongevityMap database (Tacutu et al., 2018; build 3, June 2017, 3,144 variants in 884 genes) that kept the variants with significant associations, added 50 entries from post-2017 literature and edited 876 records. Version 2.1.0, published on 12 December 2026, is a re-curation from the evidence (Supplementary S13 gives where each version was served, and until when). It holds the lead variants of 172 loci, drawn mostly from genome-wide studies and each re-read against its sources. They are stored as 513 genotype rows over 171 rsIDs; the 172nd locus, APOE, is read from its two positions as a pair of the three versions ε2, ε3 and ε4 (six possible pairs, each with one result row for each of two traits, Alzheimer's disease and lifespan). The module's 697 study rows cite 53 PubMed records and one preprint without a PubMed ID (`data/modules/longevitymap_v2/` in the repository). Users now get Longevity genetics 3.0.3, the default module of Table 1, a later release of this re-curation in the module registry. It has the same counts, 513 genotype rows over 171 rsIDs, but its rows were not compared with those of 2.1.0. The example below stays on 2.1.0.
<!-- @/rev P4 -->

<!-- @rev J8 rounds=15 by=claude:2026-10-13,claude:2026-10-19,codex:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-20,claude:2026-12-22,claude:2026-12-22 -->
Version 2.1.0 carries no weights and gives no summed score. Each locus is graded by the evidence for its lead variant. Tier A needs p < 5×10⁻⁸ for a longevity, lifespan, parental-lifespan or healthspan phenotype in a genome-wide study of at least 100,000 people (or at least 3,000 cases above the 90th survival percentile), independent replication with the same allele and direction, and no red-flag heterogeneity. Tier B is a genome-wide significant locus that falls short of A, for example with no independent replication. Tier C is early evidence: suggestive (p < 1×10⁻⁵), a candidate-gene association replicated only in small samples, or a preprint. Tier D is not supported: a candidate-gene association with no adequately powered replication, one explicitly contradicted, or a null meta-analysis. Of the 171 rsIDs, 14 are in tier A, 75 in B, 44 in C and 38 in D. Each genotype row states a direction: of the 513 rows, 121 are protective, 101 risk, 228 neutral, 60 unknown and 3 contested. The report groups the rows into eight categories by the system a locus acts through, such as heart and vessels or metabolism (348 rows are in general ageing, with no system named). Within a category it lists first the rows read from the user's file as higher risk, then those read as lower risk, then the rest, each group ordered by tier. A tier grades the evidence for an association; it is not an effect size and not a prediction for one person.
<!-- @/rev J8 -->

<!-- @rev N9 rounds=8 by=codex:2026-10-19,codex:2026-10-19,codex:2026-10-19,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-12-13,claude:2026-12-13 -->
<!-- @rev T3 rounds=14 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->
**A report in use.** In a stored Longevity Variants report for Anton Kulaga's public genome, made with version 2.1.0, rs2802292, in the FOXO3 region, is called G/T and appears in the general-ageing category in tier B. Figure 4 traces it from the called genotype to its linked studies, and Supplementary S13 preserves the extracted row and its provenance. The expanded row shows the genotype's direction (Neutral), the module's conclusion, its note on possible downsides and six linked study rows from five publications: studies of parental lifespan, healthspan and survival to the 90th and 99th percentiles of age, and a multivariate analysis that pools three of them, all in samples of mostly European ancestry. The conclusion says that G/T is the most common combination and the reference with which the other two are compared; the module records G/G as protective and T/T as risk. The row carries no weight, and its tier is not a predicted change in lifespan. The module's own notes mark five of the six study rows as nominal and not genome-wide significant (the healthspan row only one-sided; its two-sided p is 0.060), and the sixth is the multivariate analysis. The module's study table records that analysis at the analysis's own lead variant, rs1159806, and notes that it has r² 0.40 with rs2802292 and that its T allele travels with the G allele of rs2802292, a pairing the module derives from allele frequencies. The stored conclusion of that row, "T on the longer-lived side", therefore names the allele of rs1159806 and is consistent with the module recording G/G as protective.
<!-- @/rev T3 -->

![](figures/figure-2-worked-annotation.png){width=50% alt="Diagram of three boxes linked by arrows. The called-genotype box gives rs2802292 in the FOXO3 region, genotype G/T, called, from Anton Kulaga's public genome on GRCh38. One arrow leads right to the report annotation: category general ageing, direction Neutral and evidence tier B with no weight, with the note that a tier grades the evidence and is not an effect size or a prediction. Another arrow leads down to the linked study records, six rows, each with its recorded population or sample and its PubMed ID."}

**Figure 4. A genotype linked to its annotation and sources.** Selected fields from a Longevity Variants report for Anton Kulaga's public genome, made with Longevity Map 2.1.0: the called genotype at rs2802292 in the FOXO3 region, the module's general-ageing category, direction and evidence tier, and six linked study rows. The diagram reconstructs recorded report fields, with the category and sample names reworded for reading. Supplementary S13 provides the extracted fields, provenance and source report.
<!-- @/rev N9 -->

### **3.2 Polygenic Risk Scores**

<!-- @rev J9 rounds=8 by=claude:2026-10-13,claude:2026-10-19,codex:2026-10-19,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-22 -->
Polygenic risk scores (PRS) aggregate the effects of many variants into a single weighted sum (Lambert et al., 2021), which is read as a position within a reference population for a given trait. Each published score is a model: one scoring file of the PGS Catalog, the open database of published polygenic scores (PGS, another name for PRS). The file lists one variant per row with its position, effect allele and weight. We developed the just-prs library (github.com/dna-seq/just-prs) as the PRS computation engine for Just-DNA-Lite; it can also be used on its own (Section 3.2.1). just-prs scores the harmonized scoring files of the PGS Catalog, in which the Catalog gives each variant's position on a named genome build (Lambert et al., 2021; harmonized files documented at https://www.pgscatalog.org/downloads/). A file-level audit reads each harmonized GRCh38 scoring file in full and classifies it by whether just-prs can place its rows (each has a harmonized position) and match them (the effect allele is a nucleotide string that a VCF allele can equal). A file is “as specified”, “approximated” or “cannot be scored” (Table S5). It is approximated, for example, when rows that cannot be placed or matched carry 10% or more of the file's total absolute weight, the sum of the absolute weights of all its rows, or when dominant or recessive terms are scored additively. It cannot be scored when no scorable row with nonzero weight is left. Section 4.3 gives the counts.
<!-- @/rev J9 -->

<!-- @rev C139a rounds=1 by=claude:2026-11-23 -->
Scoring a genome takes four steps. A published score is taken from a prepared copy of the PGS Catalog (*A prepared catalogue*, below). Its variants are matched to the genome's genotypes and its weights summed (*Matching a score to the genome*). The sum is placed within a reference population matched to the genome's ancestry (*A reference population*; Section 3.2.2). The result gets a quality label and is shown beside the trait's other models (*Quality labels and the trait view*). The parts below give each step's special cases.
<!-- @/rev C139a -->

<!-- @rev F3 rounds=24 by=claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-11-22,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22 -->
**A prepared catalogue.** The scoring files, metadata and reference distributions that just-prs reads are prepared once, stored as Parquet and downloaded on first use from HuggingFace (datasets `just-dna-seq/pgs-catalog` and `just-dna-seq/prs-percentiles`), so users do not assemble them; Table S15 lists what they hold for each score. The metadata are cleaned. The Catalog names the genome build a score was developed on in nine spellings. These spellings, such as GRCh37 and hg19, are mapped to the three builds they name, GRCh37, GRCh38 and NCBI36, or to "not reported". Performance metrics that the Catalog publishes as text, such as "1.55 [1.52,1.58]", are parsed into estimates, confidence intervals and standard errors. This covers odds ratios, hazard ratios, betas, the area under the receiver operating characteristic curve (AUROC) and C-index. Each score's 1000 Genomes reference distribution (described below) is audited before release by scoring seven test genomes with it. A score is withheld when at least four of the seven fall in the outermost 1% of the reference distribution at either end and the score fails a scale check, because a real genome's score is then not on the reference scale. The scale check fails when the test genomes that fall there lie at a median of at least six standard deviations from the reference mean, or have a median of fewer than half of the score's variants matched. These thresholds are our own choices and follow no published standard: four is a majority of the seven genomes, and the scale check is meant to spare a score on which the genomes sit in a real tail of the distribution. A score is also withheld when fewer than half of its variants match the reference panel or its reference distribution has undefined spread. Section 4.3 reports how many scores passed.

<!-- @rev R13 rounds=6 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,claude:2026-11-20,claude:2026-12-22 -->
**<!-- @rev C139d rounds=1 by=claude:2026-11-23 -->Matching a score to the genome.<!-- @/rev C139d -->** just-prs provides two scoring engines: DuckDB (SQL-based, out-of-core scoring;<!-- @rev V13 rounds=2 by=claude:2026-10-19,claude:2026-10-19 --> Raasveldt and Mühleisen, 2019<!-- @/rev V13 -->) and Polars (LazyFrame joins). <!-- @rev C17 rounds=8 by=robi:2026-09-25,claude:2026-10-10,validator:2026-10-10,claude:2026-10-19,claude:2026-11-20,claude:2026-11-29,claude:2026-12-13,claude:2026-12-13 -->For diploid genotypes both engines compute the same score (they agreed to within 5.68 × 10⁻¹⁴ on 100 scores; Section 4.2). They join the scoring file to the genome by chromosome and position, then check that the genotype record is the scoring row's variant, since an indel shares its first base with any single-nucleotide variant (SNV) at that position. An SNV row scores only from a record with an SNV alternate allele, and an indel row only from a record whose alleles include its effect allele and, where the scoring file names one, its other allele. Multi-allelic records are split into their alleles. The dosage is the number of called alleles equal to the effect allele (0, 1 or 2), and the score is the sum of dosage times effect weight. No strand flipping is applied. A position whose records all fail the check is handled as an absent locus, like a missing genotype. The engines differ in how the join runs. DuckDB runs it as SQL, joining large scoring files in chunks of 250,000 to 2,000,000 variants sized from available memory, under a memory limit of 75% of RAM by default. Polars runs it as a single lazy in-memory dataframe join.<!-- @/rev C17 --> <!-- @rev V1 rounds=1 by=claude:2026-10-19 -->On the sex chromosomes and the mitochondrial genome, both engines count copies of the effect allele, using the sample's inferred karyotype (Supplementary S9).<!-- @/rev V1 --> Neither engine uses PLINK2: it is not part of just-prs and served only as an external comparator in the benchmark (Section 4.2).
<!-- @/rev R13 -->

<!-- @rev J10 rounds=9 by=claude:2026-10-13,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-11-20,claude:2026-12-22 -->
For variant-only whole-genome VCFs, just-prs can count scoring loci absent from the file as homozygous reference, which raises coverage, the share of a score's variants matched in the genome, on the assumption that those loci were callable; the web interface does so by default for a whole-genome sample, and the user can turn it off. For consumer arrays, the library can estimate untyped scoring variants from typed ones with linkage disequilibrium (LD) proxy tables, which the web upload does not yet use (Section 5.4). Supplementary S15 gives the rules for both. Coverage, and the assumption used to recover each missing locus, remain part of the result's interpretation.
<!-- @/rev J10 -->

<!-- @rev C16 rounds=11 by=robi:2026-09-25,claude:2026-10-10,validator:2026-10-10,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-10-27,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13 -->
**<!-- @rev C139c rounds=1 by=claude:2026-11-23 -->A reference population.<!-- @/rev C139c -->** just-prs scores the 3,202 individuals of the 1000 Genomes reference panel (Byrska-Bishop et al., 2022) with each model, computing each individual's score as it computes the user's. It summarizes the observed scores as a mean and standard deviation for each of five superpopulations (African, AFR; admixed American, AMR; East Asian, EAS; European, EUR; South Asian, SAS) and places a user's score on the corresponding normal distribution. The reference therefore reflects real genotypes and their linkage structure. Generation I instead simulated 10,000 genotypes from gnomAD allele frequencies and fitted a normal distribution to the simulated scores (Kulaga et al., 2024).<!-- @/rev C16 --> The reference superpopulation is inferred from the genome (Section 3.2.2) and the user can choose another; the percentile is the user's position within that distribution.

**<!-- @rev C139b rounds=1 by=claude:2026-11-23 -->Quality labels and the trait view.<!-- @/rev C139b -->** Each computed score carries one of four quality labels, *High*, *Moderate*, *Low* or *Very low*, set by how much of the score's weight the genome covers, by the score's AUROC reported in the Catalog and by the genome build it was developed on; Supplementary S15 gives the thresholds. The trait view, which shows a trait's models together (Figure 5), ranks them by a second measure, a numeric quality score from 0 to 100. It combines the reported discrimination, the size of the evaluation cohort, the share of the score's variants matched and the genome build (Supplementary S15). The labels and the ranking are rules of our own design, applied to the Catalog's published metrics and to coverage, and have not been validated against measured performance; they do not measure how reliable a score is for the genome scored. For 2,282 scores, in a curation published on 27 September 2026, just-prs further records what a higher score means (higher or lower risk, or more or less of a measured trait). AI agents annotated these directions from the source publications (with the curation instructions, called skills, of the just-prs plugin for the Claude Code assistant, run with Anthropic's Claude Opus models); they are pending expert review. The same curation assigns these scores to concepts, each of which can bring together models that the Catalog maps to different trait terms: models for oestrogen-receptor-positive and -negative breast cancer, for example, fall under breast cancer. The Catalog's trait terms stay as they are; concepts group them for display only. The trait view (Figure 5) groups models by concept, and a model without one by its mapped Experimental Factor Ontology term; users can also group by the Catalog's mapped trait term or by the trait as the score's authors reported it.
<!-- @/rev F3 -->

<!-- @rev T4 rounds=2 by=codex:2026-10-19,claude:2026-10-26 -->
For traits with several published models, the interface displays the scores together, each with its percentile, coverage and quality label, beside a summary across the models and the reference population, so that users can inspect agreement and disagreement (Figure 5).
<!-- @/rev T4 -->

<!-- @rev N10 rounds=23 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-11-23,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-23,claude:2026-12-25 -->
![](figures/figure-5-ldl-scores.png){width=100% alt="Screenshot of the Polygenic scores tab of a cohort of two people, with numbered marks. A field adds scores by PGS Catalog identifier and a button chooses them from the catalog; the view is By trait, searched for LDL, and shows one trait with 106 scores. For LDL cholesterol each person has four cards: median percentile (1st for one person, 47th for the other, each over 106 of 106 models), most reliable model (PGS000115 for both, at the 2nd and the 22nd percentile), whether the models agree, with the spread in percentile points (19.0 and 23.0), and an overall label. Below, a chart draws the European reference group's bell curve against distance from the group's average, with one dot and one dashed vertical line per model, red for one person and blue for the other; the red dots lie mostly left of the average, many at the left edge, and the blue dots around the average. A solid vertical line marks each person's median."}

**Figure 5. Polygenic scores for one trait in a cohort.** The Polygenic scores tab for the cohort of Figure 1, opened on low-density lipoprotein (LDL) cholesterol. All 106 PGS Catalog models for the trait were computed for both genomes on the interface's default path, which counts scoring loci absent from the file as homozygous reference (Section 3.2); on that path all 106 are rated Moderate. (1) Scores are chosen by trait or by PGS Catalog identifier and are computed for every member. (2) Each person's summary: the median, over the models rated High or Moderate, of the person's percentile in each model's reference distribution (1.51 for A.K. and 47.73 for L.Z., shown as 1st and 47th); the percentile in the model the interface ranks first by the numeric quality score of Section 3.2; and the spread of the percentiles, as a standard deviation in percentile points. The words on the last two cards ("Possible outlier") are labels from just-prs's trait summary, whose rules we did not evaluate; no model here has the data for an absolute risk. (3) The reference group each genome is placed in, from its inferred superpopulation (European for both). (4) Each dot, with its dashed line, is one model, placed by the person's standardized score for that model, each model normalized separately. A dot's height carries no information: the dots are drawn on the reference curve with a small offset that keeps them apart. A model more than 3.4 standard deviations from the average is drawn at 3.4, which is where the leftmost dots stand. Solid lines are each person's median and grey dashes the reference percentiles. A percentile places a score among reference genomes; it is neither a measured cholesterol level nor a risk. Section 4.2 quotes a median of 1.28 for A.K.: that figure is over the 98 models that stay Moderate when absent loci are not counted, and this one is over all 106, the same percentiles model by model. The numeric quality score is a rule combining reported discrimination, evaluation cohort size, coverage and genome build that has not been validated against measured performance. Screenshot of 25 December 2026 from a local installation; the numbered marks and the legend were added by the capture script.
<!-- @/rev N10 -->

### **3.2.1 Standalone PRS Use and MCP Access**

<!-- @rev P5 rounds=3 by=claude:2026-10-19,claude:2026-10-26,claude:2026-10-27 -->
Users who only want polygenic scores can run just-prs on its own, through its Python API, command-line interface, dedicated web UI, `just-prs-mcp` server or the `/prs` skill of its Claude Code plugin, without the annotation-module workflow.
<!-- @/rev P5 -->

<!-- @rev J11 rounds=6 by=claude:2026-10-13,claude:2026-10-26,claude:2026-10-28,claude:2026-11-22,claude:2026-12-13,claude:2026-12-13 -->
Just-DNA-Lite also has its own MCP server for the full workflow (samples, modules, annotation jobs and their results), while `just-prs-mcp` covers PRS alone; both let AI assistants call the software through typed tools. The PRS tools cover catalogue search, model metadata, genome-build and ancestry detection, scoring, reference-population comparison and result-quality assessment. Both servers document their setup for Claude Code and Cursor, and just-prs-mcp also for Codex (docs/MCP_SERVER.md; the just-prs README). Other clients that speak MCP use the same protocol; the clients were not compared. The just-module-creator plugin adds module-authoring skills for Claude Code and Codex (Section 3.4).
<!-- @/rev J11 -->

<!-- @rev WN7 rounds=1 by=claude:2026-12-22 -->
`just-prs-mcp` is listed in the BioContextAI registry, a community catalogue of MCP servers for biomedical research (Kuehl et al., 2025).
<!-- @/rev WN7 -->

<!-- @rev R14 rounds=6 by=robi:2026-09-25,claude:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28 -->
The tools return PGS IDs, variant-match rates, quality labels, reference populations, percentiles and agreement or disagreement among models for a trait. These fields give the assistant computational context, but they do not ensure that the assistant will explain them correctly. Both servers run locally, but a remotely hosted assistant may receive tool outputs containing genomic results. Whether scoring is local and whether the conversation is private are therefore separate questions (Section 5.2).
<!-- @/rev R14 -->

<!-- @rev J13 rounds=7 by=claude:2026-10-13,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-11-22,claude:2026-12-13 -->
All these interfaces call one scoring implementation. What was tested is that implementation: its DuckDB and Polars engines agree to within 5.68 × 10⁻¹⁴ on 100 scores, and its scores agree with PLINK2's on one genome, for 100 scores on chromosomes 1 to 22 with the counting of absent loci turned off (Section 4.2). The interfaces were not compared with each other, and the accuracy of assistant-generated explanations was not assessed.
<!-- @/rev J13 -->

### **3.2.2 Ancestry Inference**

<!-- @rev V14 rounds=14 by=claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-25,claude:2026-12-25 -->
The reference superpopulation is chosen by a k-nearest-neighbour classifier, built once from the 1000 Genomes high-coverage panel (Byrska-Bishop et al., 2022) after its related individuals were removed with a KING kinship list (Manichaikul et al., 2010), and downloaded as a fixed model. A principal component analysis of common, independent SNVs in the panel, selected with PLINK2 (Chang et al., 2015), defines the space; the user's genome is projected into it with the method of FRAPOSA (Zhang et al., 2020) and is assigned the superpopulation most common among its nearest reference individuals. The model reads the genome at a fixed set of SNV positions (sites); sites that a variant-only VCF does not list are assumed to be homozygous reference, and for the 18 exome files we ran, where most of them are not read, no superpopulation was called (Supplementary S18). For a genotyping-chip file nothing is assumed at the positions the chip does not test, and no ancestry is called. When too few of the model's sites can be used, the ancestry is reported as unknown and the user chooses the reference. Supplementary S16 gives the panel, its quality control, the projection and the thresholds; Section 4.4 reports how well the classifier separates the reference superpopulations.
<!-- @/rev V14 -->

<!-- @rev AN1 rounds=3 by=claude:2026-12-25,claude:2026-12-25,claude:2026-12-25 -->
**Two further ancestry models.** The superpopulation above has five groups and nothing between them. Two further models, shown beside it in the interface's Ancestry tab (Supplementary Figure S3) and in the report, give a finer answer; neither chooses the reference population of a score. The first places the genome among 3,330 people of the harmonized Human Genome Diversity Project and 1000 Genomes resource (Koenig et al., 2024), at the panel's 51,802 sites and on its first 30 principal components, and gives a probability for each of 68 reference populations from a distance-weighted vote of the 20 nearest reference individuals. Sites the file does not show are left out of the placement, never set to the panel's average, and no placement is made when fewer than 40% of the sites are read. The model can only name populations that are in the panel, so a person from a population the panel lacks is given the nearest ones; a genome that lies further from every population's centre than 95% of the panel's own held-out people is marked as not close to any population in the panel. The second fits the genome as a mixture of eight genetic-ancestry groups of the Genome Aggregation Database, gnomAD v4.1 (https://gnomad.broadinstitute.org), from the allele frequencies gnomAD publishes for each group at 250,292 markers, with the frequencies held fixed in the likelihood model of ADMIXTURE (Alexander et al., 2009). A share is reported as "like gnomAD's group", never as evidence of that ancestry: a person from a population gnomAD does not sample is fitted as a mixture of the nearest groups. Section 4.4 gives what was measured for each model and what was not. The two model files (9.5 MB together) are published since 24 December 2026 (https://huggingface.co/datasets/just-dna-seq/ancestry-models). The software downloads a missing file the first time one of the two models is run, from a fixed revision of that repository, and keeps it only when its size and SHA-256 checksum are the ones the software records; without a network the model gives no result for that run and says why.
<!-- @/rev AN1 -->

### **3.3 Additional Trait Annotation Modules**

<!-- @rev C18 rounds=14 by=robi:2026-09-25,claude:2026-10-10,validator:2026-10-10,claude:2026-10-13,claude:2026-10-19,claude:2026-10-28,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22 -->
Beside Longevity genetics (Section 3.1), the default set of Table 1 holds three kinds of module. Thirteen are curated from the published literature: coronary artery disease, lipid metabolism, thrombophilia, VO2 max, muscle and strength, skin and looks, sleep and daily rhythm, eyes and ears, gut, liver and teeth, lactose tolerance, the Big Five personality traits, statin response and clopidogrel response. The last two combine several positions into a pair of gene versions and report the result that the prescribing guideline of the Clinical Pharmacogenetics Implementation Consortium (CPIC) gives for that pair. Four are derived from databases: three from ClinVar (cardiac-disease genes, cancer-predisposition genes and Pathogenic, which covers ClinVar's pathogenic and likely pathogenic variants genome-wide) and one from the ClinPGx clinical annotations. Superhuman is the list of rare protective alleles from the Church laboratory's Protective and Enhancing Alleles list, ported from Generation I.<!-- @/rev C18 --> <!-- @rev DS1 rounds=9 by=claude:2026-10-27,claude:2026-10-28,claude:2026-11-19,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22 -->Four of the thirteen (coronary artery disease, lipid metabolism, thrombophilia and VO2 max) began as an expert's selections in Generation I and were rebuilt with an AI agent, as their manifests declare. They grew in the rebuild: lipid metabolism from 15 variants to 1,061 and coronary artery disease from 27 to 342. Seven of the others declare an AI agent as their only author, and the manifests of two state no author. Table S4 gives the curation and sources of each of the 19.<!-- @/rev DS1 -->

### **3.4 Growing the Module Ecosystem**

<!-- @rev J14 rounds=2 by=claude:2026-10-13,claude:2026-11-20 -->
Because modules are data and versioned, new modules and new versions of a module reach users through configured repositories or `just-dna-registry` without changes to the annotation engine or a new application release, while evidence review and scientific curation stay with module contributors. <!-- @rev D1 rounds=8 by=claude:2026-10-10,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-11-19,claude:2026-11-20,claude:2026-12-13,claude:2026-12-22 -->Rather than embedding its own assistant, the platform exposes its operations to the AI assistants users already use. Modules can be drafted in such an assistant through the just-module-creator plugin (github.com/dna-seq/just-module-creator); the result is the same kind of artifact, validated and compiled the same way. Its manifest can mark it as AI-generated through its authorship entries, which tag each contributor as human or AI. These entries are declared by whoever builds the module and are not verified, so an AI draft left unmarked reads as a human-curated module (Section 5.4). Through the platform's MCP server, the assistant can then install the draft, annotate a genome with it and inspect the result (Section 3.2.1).<!-- @/rev D1 -->
<!-- @/rev J14 -->

<!-- @rev F4 rounds=9 by=claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-12-13,claude:2026-12-22,claude:2026-12-25,claude:2026-12-25 -->
In the registry, a researcher claims a namespace and publishes a compiled module; each published version is immutable and identified by its digest. Users browse the registry in the web interface's Module Catalog (Supplementary Figure S2), install a module with one action and apply it in their next run. On 25 December 2026 the public registry listed 35 modules from five publishing accounts: the 19 modules of Table 1, two further modules in the same namespace that are not installed by default (Bones, joints and pain; Thinking, memory and schooling), ten from the first author's own account and four from three other accounts. The fourteen from the other accounts include modules on APOE type, ABO and Rh blood groups, FUT2 secretor status, HFE iron storage, loci associated with attention-deficit/hyperactivity disorder (ADHD) and the genetics of placebo response, and earlier versions of modules that Table 1 lists in a rebuilt form. Some of these combine several variants into one result, such as a blood group or an APOE type, instead of reporting each variant alone.
<!-- @/rev F4 -->

### **3.5 Variant Effect Prediction with a Sequence Model**

<!-- @rev KG1 rounds=1 by=claude:2026-12-25 -->
An optional step asks a sequence-to-function model what a variant might do, which a table of published associations cannot say for a variant no study has examined. The platform keeps a list of such models, each pinned to one published version, and one of them is the default. Since 25 December 2026 the default is KronGenome 64bp 10x6h (https://huggingface.co/just-dna-seq/KronGenome-64bp-10x6h), developed by one of the authors (A.K.). For a single-nucleotide variant, the model reads 131,072 bases of the GRCh38 reference sequence centred on the variant, once with the reference allele and once with the alternate allele, and the report gives the difference between the two: the largest change in predicted splice-site probability within 50 bases of the variant and the change in predicted DNase accessibility. The published model has further outputs; the platform reads only these two and shows nothing of the others. By default a run takes the variants the latest annotation run matched in the file, never genotypes the platform inferred, and a default limit of five variants per run keeps a run without a graphics card short. Insertions and deletions, mitochondrial variants, alleles the sample does not carry and variants beyond the limit stay in the output marked as not assessed, each with the reason.

The model's limits are part of its description. KronGenome 64bp 10x6h is a research model at an intermediate training checkpoint (step 320,000; its training run was scheduled to 380,000 steps and stopped at 327,000), released under the non-commercial CC BY-NC 4.0 licence. It was trained and benchmarked on windows of 1,000,000 bases and reads 131,072 bases here, so the platform's entry for the model says that its scores here are somewhat lower than its benchmark figures. We did not evaluate its predictions in this paper and quote no benchmark figure for it. The model it replaced, KronGenome F (https://huggingface.co/just-dna-seq/KronGenome-F-1Mb), stays in the list marked as superseded and still runs, so reports made with it are still recognised; its entry says that its splice-site prediction is well behind AlphaGenome (Avsec et al., 2026). The results of either model are written to a separate report, which says that they are predictions of a research model, and they are never merged into the annotation report.
<!-- @/rev KG1 -->

## **4. Benchmarking and Validation**

<!-- @rev ST5 rounds=15 by=claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23,claude:2026-12-27 -->
This section reports seven tests, each answering one question about the software.

*How fast is annotation?* In October 2026 a whole genome was annotated with ten modules in about half a minute to a minute. The current release, timed once on another machine with its 19 default modules, took about three and a half minutes. The configured Generation I workflow, which also ran a gene mapper and database annotators, needed more than an hour and a half on the same workstation (Section 4.1).

*Does the scoring library compute what an established tool computes?* On one genome and 100 scores, just-prs and PLINK2 gave nearly the same results, and the small differences left come from sites that carry more than two alleles (Section 4.2). This shows only that the two tools produced close totals under their own matching rules, with absent loci not counted. Counting them, as the web interface does by default, left one genome's median percentile over one trait's models nearly unchanged but moved single models by many points.

*How much of the PGS Catalog can be scored?* Nearly every scoring file passed the file compatibility checks, though such a file can hold rows that cannot be placed. A separate audit of the reference distributions released on 2 September 2026 passed 6,117 of 6,977 scores, for which a percentile can be shown (Section 4.3).

*Does the ancestry classifier separate the reference groups?* Within the reference panel it assigned 99.65% of individuals to their own group, a figure that is likely optimistic for a user's genome (Section 4.4).

*Does the annotation engine apply a module as written, and do the modules agree with other data on the direction of an effect?* Every listed genotype that the check covers, written as the module writes it, came back matched to a module row at its position with that genotype. Where a direction could be compared with published scores or with cohort results, most comparisons agreed (Section 4.5).

*Does a result match what the person says about themselves?* For five simple traits, results were compared with the answers that participants of the Harvard Personal Genome Project gave about themselves. Most participants who answered got no result, because their files were converted from the older reference genome and the software then infers nothing. Of the results that were given, nearly all matched the answer (Section 4.6).

*Does one person get the same result from a genome, an exome and a chip?* For seven reference individuals, an exome and a chip-like file made from each person's genome file never stated another genotype at a position that both files read. The smaller files read far fewer positions, and most of their polygenic percentiles are withheld (Section 4.6).

Together the tests cover only the parts they exercise, in the configurations tested. The reading of gene-version pairs and the wording of reports are not among them, and the inference of reference genotypes was compared with a person's answer for six people only. Only the check of Section 4.6 compares a result with a person, and it does so for five simple traits in a few dozen people. None of the tests measures how well a risk result or a polygenic percentile predicts a person's trait.
<!-- @/rev ST5 -->

### **4.1 Annotation Speed**

<!-- @rev B22 rounds=11 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-10-19,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-12-22 -->
We measured the annotation wall time and peak memory of Just-DNA-Lite against the Generation I OakVar-based system on one workstation (Supplementary Data, <!-- @rev C24b rounds=2 by=robi:2026-09-25,claude:2026-10-13 -->Table S6<!-- @/rev C24b -->). The main input was Anton Kulaga's published whole-genome call set (Zenodo record 18370498, CC0), also used for the PRS benchmark in Section 4.2. Two more inputs vary the caller and the size: Livia Zaharia's public genome, called with DRAGEN (Behera et al., 2024; Zenodo record 19487816, CC BY 4.0), and the HG002 reference sample (Zook et al., 2016) as output by the DeepVariant 1.0.0 whole-genome case study (Poplin et al., 2018).<!-- @rev B27 rounds=2 by=claude:2026-10-11,claude:2026-10-13 --> The benchmark scripts, the record of every run and the script that generates every benchmark table from them are in the repository (`docs/manuscript/benchmarks/a3/`),<!-- @/rev B27 --> so the benchmark can be reproduced on the three public genomes. Reproducing the Generation I runs also needs an OakVar store account (Table S2).
<!-- @/rev B22 -->

<!-- @rev B24 rounds=13 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23 -->
Generation II annotated each genome with the ten modules that formed the default set then (Longevity Map, Coronary Artery Disease, Lipid Metabolism, VO2 Max, Superhuman, Thrombophilia, Cardio, Cancer, Pathogenic and Pharmacogenomics), in the versions the registry held on 10 October 2026 (listed in the benchmark record), with Ensembl annotation off, in three modes. *Warm* runs reuse the sample's quality-filtered table, so the VCF is not read again. *Full* runs start from a fresh instance and read the VCF, as every OakVar run does, so they are the counterpart of an OakVar run (same VCF and same kind of report, not the same computation). *Cold* runs are full runs after the operating system's page cache, its in-memory copy of recently read files, has been dropped, so the VCF and the module files are read from disk again. Generation I was OakVar 2.13.1 (Oak Bioinformatics, 2026) with its modules and annotation databases installed from the OakVar store. It ran on the published call set and on Livia Zaharia's genome; a further series on the published call set, with its dbSNP annotator alone, was compared with Generation II with Ensembl annotation on. Supplementary S2 gives the run order, how the machine was used during each series and the Generation I setup. The software timed was release 0.3.25, at a commit of 10 October 2026 (Table S6). The pipeline has changed since: it reads the VCF with the just-vcf library, the Ensembl step adds more columns than the rsID, and the default set has grown to 19 modules. None of these changes was timed on that workstation.
<!-- @/rev B24 -->

<!-- @rev CT1 rounds=3 by=claude:2026-12-23,claude:2026-12-23,claude:2026-12-25 -->
The current release was timed on a different machine, a cluster node (Intel Xeon Gold 6248, eight cores given to the job), on 23 December 2026, and its times are not set beside those of Table 2. Each configuration annotated Anton Kulaga's published call set three times in each mode, with Ensembl annotation off. With the 19 default modules of Table 1, in their versions of 22 December, a full run took a median of 216.4 s (216.2 to 220.3) and a warm run 127.4 s (127.2 to 127.5), with a peak memory of about 3.2 GB. Three further configurations with ten modules, on the same node, tell apart what changed since October. Release 0.3.25 with the ten October module versions took 69.1 s for a full run and 40.1 s warm; the workstation had taken 33.2 s and 16.3 s, so the node is about twice as slow. The current code with the same October versions took 106.7 s and 56.1 s, about one and a half times the old release. The current code with the same ten modules in their versions of 22 December, several of which grew in their rebuild (Section 3.3), took 130.7 s and 77.2 s, a further 1.2 to 1.4 times. Peak memory rose from about 2.1 GB for release 0.3.25 to 2.9 GB for the current code on the same modules. We did not examine which change in the code accounts for the added time. Every run and its script are in the repository (`docs/manuscript/benchmarks/2026-12-23/`).
<!-- @/rev CT1 -->

<!-- @rev A3a rounds=21 by=claude:2026-10-11,claude:2026-10-13,claude:2026-10-13,claude:2026-10-15,claude:2026-10-19,claude:2026-10-19,claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-23 -->
On Anton Kulaga's published call set, the median full Generation II run took 33.2 s against 6,005.4 s for Generation I, an approximately 181-fold speedup; across the two call sets Generation I ran on, it was 128- to 181-fold (Table 2). Most Generation I runs on Livia Zaharia's genome were made with the desktop in light use, the ordinary everyday use of a workstation, rather than idle at night (Supplementary S2).

Against a whole-genome reference database the gap narrows. Generation II with Ensembl annotation turned on took a median of 103.1 s and Generation I with dbSNP alone 3,537.2 s, about 34-fold (two runs each; 24- to 57-fold across pairs of runs). These ratios apply to these configurations and these inputs, rather than to OakVar generally. With Ensembl annotation off, a warm run took a median of 16.3 s on Anton Kulaga's call set, 17.0 s on HG002 and 20.2 s on Livia Zaharia's genome (Table 2).

Peak memory of a Generation II run was at most 4,525 MB on any genome with Ensembl annotation off (at most 4,611 MB for Generation I) and at most 5,750 MB with Ensembl annotation on. The benchmark ran on a workstation with SSD storage and 63 GiB RAM (Table S6); a laptop and rotational disks were not tested. Supplementary S10 gives memory by run mode and the stage times.
<!-- @/rev A3a -->

<!-- @rev C22 rounds=7 by=claude:2026-10-11,claude:2026-10-13,claude:2026-10-15,claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-28 -->
**Table 2.** Annotation wall time, from command start to report written: Just-DNA-Lite (Generation II) vs OakVar (Generation I). *n*, number of repeated runs; SEM, standard error of the mean; SD, standard deviation. For the two genomes Generation I ran on, the ten full Generation II runs pool five made with the machine idle and five on a second day in light desktop use; most Generation I runs on Livia Zaharia's genome were also made in light use (Supplementary S2). The last column divides the median Generation I time by the median of the row; a dash marks a row with no comparison: a warm run, which does not read the VCF, or the HG002 genome, on which Generation I was not run. In the last section, the reference is Generation I with its dbSNP annotator alone, and the first run of each series is dropped as its warm-up.

| Genome / run | *n* | Median (min–max), s | Mean ± SEM, s | SD, s | Generation I ÷ this (medians) |
|---|---|---|---|---|---|
| **Anton Kulaga, published call set (Zenodo 18370498)** |  |  |  |  |  |
| Generation II, warm | 11 | 16.3 (16.2–17.2) | 16.4 ± 0.1 | 0.3 | — |
| Generation II, full | 10 | 33.2 (31.9–50.8) | 35.2 ± 1.8 | 5.7 | 181× |
| Generation II, cold | 3 | 35.9 (35.6–36.0) | 35.9 ± 0.1 | 0.2 | 167× |
| Generation I (OakVar 2.13.1), full | 3 | 6,005.4 (5,889.3–6,068.5) | 5,987.7 ± 52.5 | 90.9 | 1× (ref.) |
| **Livia Zaharia (Zenodo 19487816)** |  |  |  |  |  |
| Generation II, warm | 11 | 20.2 (20.1–20.8) | 20.3 ± 0.1 | 0.2 | — |
| Generation II, full | 10 | 65.1 (62.0–107.6) | 72.7 ± 5.0 | 15.8 | 128× |
| Generation II, cold | 3 | 65.6 (65.3–65.7) | 65.5 ± 0.1 | 0.2 | 127× |
| Generation I (OakVar 2.13.1), full | 3 | 8,337.6 (8,325.7–10,627.7) | 9,097.0 ± 765.4 | 1,325.6 | 1× (ref.) |
| **Community reference (HG002, DeepVariant case study)** |  |  |  |  |  |
| Generation II, warm | 11 | 17.0 (16.9–17.2) | 17.0 ± 0.0 | 0.1 | — |
| Generation II, full | 5 | 38.4 (38.2–38.5) | 38.3 ± 0.1 | 0.1 | — |
| Generation II, cold | 3 | 41.9 (41.7–42.0) | 41.8 ± 0.1 | 0.2 | — |
| **Anton Kulaga, published call set, against a whole-genome reference database (first run of each dropped)** |  |  |  |  |  |
| Generation II, full + Ensembl | 2 | 103.1 (64.2–142.0) | 103.1 ± 38.9 | 55.0 | 34× |
| Generation I (OakVar 2.13.1), dbSNP only | 2 | 3,537.2 (3,446.8–3,627.5) | 3,537.2 ± 90.3 | 127.8 | 1× (ref.) |
<!-- @/rev C22 -->

### **4.2 PRS Computation**

<!-- @rev T5 rounds=10 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-22,claude:2026-12-23 -->
This section tests whether just-prs computes the same scores as the external tool PLINK2 (Chang et al., 2015), which computes the same weighted sum, on one genome (Table 3). Supplementary S3 gives how variants were matched, how the runs were timed and how long each tool took; it reports memory for the 0.10.1 run.
<!-- @/rev T5 -->

<!-- @rev B29 rounds=16 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-10-19,claude:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-11-20,claude:2026-11-20 -->
Both just-prs engines and PLINK2 scored 100 PGS Catalog scores (listed in Supplementary S3) on Anton Kulaga's published whole-genome VCF of Section 4.1 (Zenodo 18370498), on the workstation of Table S6.
<!-- @/rev B29 -->

<!-- @rev A3b rounds=13 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23 -->
The results below are from a rerun with just-prs 0.10.2; an earlier run with just-prs 0.10.1, which matched genotypes by position alone, is in Supplementary S3 with its recorded protocol. The rerun was made in the just-prs repository, on the same 100 scores and the same genome as the earlier run. The same PLINK2 build read the PASS records, and its score file was the one that Supplementary S3 calls the fixed input. Both tools read chromosomes 1 to 22 only.
<!-- @/rev A3b -->

<!-- @rev A3h rounds=13 by=claude:2026-10-19,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23 -->
Against PLINK2, Pearson *r* was 0.99999996 for DuckDB and Polars alike (Table 3). Since *r* across scores of very different sizes is close to 1 almost by construction, the per-score figures say more: for 75 of the 100 scores the absolute difference from PLINK2's score was below 10⁻³, and the largest difference, 0.049, was on PGS000015, whose score is 58.69, about 0.08% of it (just-prs repository, `docs/benchmarks.md`).

A script of the just-prs benchmark recomputed both tools' sums variant by variant and assigned every difference to a cause. Of the absolute difference summed over all scores, 92% came from multi-allelic sites where the effect or other allele is the second or a later alternate allele; 30 scores hold such a site. The other 8% came from SNVs where the sample carries a third allele beside the effect allele and just-prs counts the one effect-allele copy; 15 scores hold such a site. A score can hold sites of both kinds, and some of these scores are among the 75 whose difference is below 10⁻³.

Of these 100 scores, just-prs scored half in under a tenth of a second (median 0.082 s with DuckDB). The timings cover scoring from prepared inputs, and Supplementary S3 gives what each includes.
<!-- @/rev A3h -->

<!-- @rev C26 rounds=4 by=claude:2026-10-11,claude:2026-10-26,claude:2026-10-27,claude:2026-11-20 -->
**Table 3.** Score concordance between engines in the just-prs 0.10.2 rerun, with PLINK2 given the fixed input. *r* is computed across the scores of one genome, so the largest scores dominate it.

| Engine pair | *N* PGS | Pearson *r* | Max \|Δ score\| |
|---|---|---|---|
| just-prs DuckDB ↔ just-prs Polars | 100 | 1.000000 | 5.68 × 10⁻¹⁴ |
| just-prs DuckDB ↔ PLINK2 | 100 | 0.99999996 | 0.049 |
| just-prs Polars ↔ PLINK2 | 100 | 0.99999996 | 0.049 |
<!-- @/rev C26 -->

<!-- @rev C27 rounds=13 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-12-13,claude:2026-12-13,claude:2026-12-23 -->
DuckDB and Polars apply the same dosage rule and weighted sum and differ mainly in how the join runs, so their agreement (Table 3) checks the implementation, not the method. just-prs and PLINK2 differ in variant identification: just-prs joins on chromosome and position and then checks the alleles (Section 3.2), with no strand flipping and with the counting of absent loci turned off, while PLINK2 matches exact chr:pos:ref:alt identifiers. The two can therefore still treat some variants differently (the multi-allelic sites and third alleles above), and scores can differ despite the same weighted-sum calculation. These differences come from the PLINK2 configuration used here and are not a general limitation of PLINK2.
<!-- @/rev C27 -->

<!-- @rev B31 rounds=15 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-11-20,claude:2026-12-22,claude:2026-12-23 -->
Coverage, the share of a score's variants matched in the genome (Section 3.2), was about half for both tools (median 53% for just-prs and 51% for PLINK2), with the counting of absent loci as reference turned off; the two percentages are not quite the same measure, since just-prs counts scoring rows matched to a called genotype and PLINK2 counts variants it processed and matched by identifier (Supplementary S3).
<!-- @/rev B31 -->

<!-- @rev PT1 rounds=2 by=claude:2026-12-23,claude:2026-12-23 -->
The PLINK2 comparison does not cover the web interface's default, which counts scoring loci absent from the VCF as homozygous reference (Section 3.2). We therefore scored Anton Kulaga's genome on the LDL cholesterol models of Figure 5 both ways, with the catalogue of 23 December 2026 (106 models; `docs/manuscript/benchmarks/2026-12-23/`). All 106 were rated Moderate with absent loci counted and 98 without. Over these 98 the median percentile was 1.28 with absent loci counted and 1.64 without, so the default did not move the median. Single models moved more: for 21 of the 98 the two percentiles differed by more than 5 points, and for PGS000340, a score of 28 variants, they were 99.7 and 14.1. On the same models, without counting absent loci, Livia Zaharia's genome had a median percentile of 40.3 (94 models). The low median of Figure 5 is therefore not an offset shared by every genome. The test compares two ways of scoring and two genomes; it does not show that a percentile is right.
<!-- @/rev PT1 -->

<!-- @rev V2 rounds=2 by=claude:2026-10-19,claude:2026-10-19 -->
The rerun covers chromosomes 1 to 22; Supplementary S9 reports a run of 195 scores with X, Y, the pseudoautosomal regions and the mitochondrial genome included.
<!-- @/rev V2 -->

<!-- @rev F6 rounds=10 by=claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-23 -->
### **4.3 PGS Catalog Coverage**

This section counts how many PGS Catalog scores just-prs can compute, and for how many of them it can say where a genome falls among reference genomes. The file-level audit of Section 3.2, run with just-prs 0.10.1 against the PGS Catalog release of 17 September 2026, placed 6,910 of 6,991 scoring files in the “as specified” category, 76 in “approximated” and 5 in “cannot be scored” (Table S5; Figure S5 shows how the weight on unplaceable rows is distributed). These categories record whether a file passed the compatibility checks: of the 6,910 files in the first, 2,639 carry some weight on rows that cannot be placed or matched, 13 of them 5% or more of the file's absolute weight. None of the three categories establishes complete coverage in an individual genome or predictive validity.

A second audit, separate from the file-level one, decides whether a percentile is shown: it tests each score's reference distribution on seven test genomes (Section 3.2). The reference distributions were released on 2 September 2026, before the Catalog release counted above, and cover 6,977 scores. Of these, 6,117 passed this audit and 860 were withheld; those that passed map to 778 traits of the Experimental Factor Ontology.

For 847 of the withheld scores, at least four of the seven test genomes fell in the outermost 1% of the reference distribution (all seven, for 783) and the scale check failed. A genome's score on such a model is likely not on the reference scale, so its percentile is withheld (Section 3.2). The other 13 were withheld because too few of their variants matched the reference panel (12) or their reference distribution had undefined spread (1).
<!-- @/rev F6 -->

<!-- @rev F7 rounds=10 by=claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-25 -->
### **4.4 Ancestry Classification**

The superpopulation classifier of Section 3.2.2 has no separate test set. In leave-one-out classification of the reference individuals, on principal components computed from the whole panel, 99.65% were assigned their own superpopulation (2,566 of the panel's 2,575 unrelated individuals; 95% Wilson interval 99.34 to 99.82%); seven of the nine misassigned individuals belong to the admixed American group, of whom 344 of 351 were assigned correctly.

This measures how well the five groups separate within the panel. It is likely an optimistic estimate for real use, which was not tested. The test classified panel members whose genotypes were all known. A user's genome is instead projected onto the panel's components on its own (with FRAPOSA), with every model position its VCF does not list assumed to carry the reference allele, so its accuracy may be lower. Accuracy on admixed genomes and on populations the panel does not sample was not measured (Section 5.4).
<!-- @/rev F7 -->

<!-- @rev AN2 rounds=1 by=claude:2026-12-25 -->
The finer population model of Section 3.2.2 was tested on its own panel, held out by person. The 3,329 people who could be scored were split into five folds, with relatives to the second degree kept in one fold; each fold's principal components were computed from the training people alone, and each held-out person was projected from their own genotypes. The leading population was the person's own for 86.8% of them, their own population was among the first three for 99.0%, and the broad group was right for 99.4%. These people were sequenced and called together with the panel, so the figures are an upper bound for a file from another laboratory, which was not measured. Both public genomes show the model's limit: neither a Ukrainian nor a Romanian population is in the panel, the model names north-western European and Tuscan populations for them with probabilities near 0.9, and it marks both as not close to any population in the panel. The mixture model was tested only on simulated people who are exact mixtures of the gnomAD groups; its accuracy on real people of known ancestry was not measured.
<!-- @/rev AN2 -->


<!-- @rev MV1 rounds=11 by=claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25 -->
### **4.5 Module Validation**

The platform carries three checks of an annotation module (`pipelines validate-module`). We ran them on the 19 default modules of Table 1, in the versions the production registry served on 22 December 2026, one release before those Table 1 lists (its caption names the three modules whose content has changed since), each downloaded and verified against its digest. Table 4 gives the totals, and the committed results give the counts for every module and check and list every disagreement (`docs/validation/production_2026-12-22.md` and the JSON file beside it; made with the code at commit cc008b8). An earlier run, on the 27 modules the registry served on 18 December 2026, is committed beside it (`production_2026-12-18.md`).

*Known-answer genomes.* Every genotype a module lists at a placed position is written into synthetic call sets and annotated by the engine that reads a user's file; it must come back matched to a module row at its position with that genotype. All 903,245 genotypes in 17 modules did. A further 1,926 genotypes in four of these modules were not assessed: 1,640 belong to variants placed at more than one position, and 286 are not diploid. The other two modules, Your genes and medicines and Pharmacogenomics, lead with gene-version or drug tables, which this check does not cover. The check compares the engine with the modules' own tables, so it shows that the engine applies a module as written, not that the module's content is right.

*Direction against the PGS Catalog.* Where a PGS Catalog score is mapped to the same trait identifier as a module row and carries the same variant, the sign of the module's effect is compared with the sign of the score's weight for the same allele, after the score is oriented by the curated direction that just-prs publishes for it. The scores are read from the project's prepared copy of the Catalog (Section 3.2), and only a score whose direction that curation has resolved is compared: 1,533 comparisons with scores whose direction is not resolved were left out. Seven modules had such a comparison, and 21,488 of 22,645 comparisons agreed (94.9%). One comparison is one module effect against one score, and an effect is compared with every such score, so the comparisons are not independent. They cover 1,714 module effects: 1,238 agreed with every score they were compared with, 16 with none and 460 with some. Lipid Metabolism supplies 17,972 of the comparisons (16,936 agreeing) and Coronary 3,271 (3,164 agreeing), so the total mostly describes these two modules. Agreement differs by the size of the score. With scores of at most 10,000 variants, 1,641 of 1,651 comparisons agreed (99.4%); with larger, genome-wide scores, 19,847 of 20,994 did (94.5%). The weights of a genome-wide score are fitted jointly with those of linked variants, so its sign for one variant can differ from the sign of that variant's own association, and the check counts the two kinds of score apart.

*Direction in cohort summary statistics.* The same comparison is made against genome-wide association results from FinnGen release 12 (Kurki et al., 2023) and from the Pan-UK Biobank (Karczewski et al., 2025). FinnGen is a separate cohort from the UK Biobank, which contributed to most of the studies the modules cite, so we checked each reported effect's direction against FinnGen, for two sleep traits. Agreement in the Pan-UK Biobank (984 of 984 comparisons in two modules, Big Five and sleep) is therefore not an independent test and is reported apart. The check looks up eleven traits, listed by hand for the sleep and Big Five modules; two of them, insomnia and restless legs syndrome, have a FinnGen phenotype in that list, so only the sleep module was compared with FinnGen. For restless legs syndrome, 25 of 25 comparisons agreed (95% Wilson interval 86.7 to 100%; one-sided sign test against the half expected by chance, p = 3.0 × 10⁻⁸), 17 of them at p < 0.05 in FinnGen. For insomnia, 39 of 55 agreed (57.9 to 81.2%; p = 0.0013), 7 of the 39 at that threshold. The intervals and the tests treat the variants as independent.

**Table 4.** Module validation on the 19 default modules of Table 1, as the production registry served them on 22 December 2026. A direction comparison is made only where a module row can be compared; most rows are not assessed in the direction checks, for instance because they state no signed effect, because no PGS Catalog score mapped to their trait carries their variant, or because their trait is not among the eleven the cohort check looks up.

| Check | Modules with a comparison | Comparisons | Agreeing | Compared with |
| :--- | ---: | ---: | ---: | :--- |
| Known-answer genomes | 17 | 903,245 | 903,245 (100%) | the module's own table |
| Direction against PGS Catalog weights | 7 | 22,645 | 21,488 (94.9%) | published scores, which may rest on the same studies |
| Direction in FinnGen release 12 | 1 | 80 | 64 (80.0%) | a cohort separate from the UK Biobank |
| Direction in the Pan-UK Biobank | 2 | 984 | 984 (100%) | a cohort most source studies used |

The two direction checks compare only the sign of an effect, and only for the minority of rows whose trait has a public score or cohort result. They do not test the size of an effect, and none of the three checks tests what a result means for one person. The reading of several positions as a pair of gene versions is outside all three checks, and this paper reports no test of it. The two default modules that report a CPIC guideline's result rest on that reading (Section 3.3).
<!-- @/rev MV1 -->


### **4.6 Checks Against Public Genomes**

<!-- @rev PP1 rounds=1 by=claude:2026-12-27 -->
The checks of Section 4.5 compare a module with its own table and with other studies. None of them compares a result with the person it is about. Two further checks do this on public genomes, and a third looks at polygenic scores. Their results are committed with the count of every comparison and the reason for every comparison that could not be made (`docs/VALIDATION.md` and `docs/validation/` in the repository; the first two were run with the code at commit f4edead, of 26 December 2026).

*Results against a participant's own answers.* A few projects publish whole genomes together with what the same participants report about themselves. The check (`pipelines validate-phenotypes`) annotates each person's file as the software annotates a user's file, reads from the run the result a report would show, and compares it with the person's answer. The traits and the rule for each were written down in one file (`phenotype_traits.yaml`), and only traits with one clear genetic reading are compared: lactase persistence (rs4988235) against lactose intolerance in the survey's list of conditions, blood group O against any other group (rs8176719 in *ABO*, which a default module reads for the risk of blood clots), blue against brown eyes (rs1129038 in *HERC2*), red hair (four strong *MC1R* variants) and sex (the heterozygous share of the calls on chromosome X, with thresholds that belong to the check). No disease is compared, because a risk result has no single answer to match. Each person and trait is counted as agreeing, as disagreeing or as not assessed with the reason. A result read from the file and a result the software inferred are counted apart, and cohorts are not pooled.

The largest cohort is 43 participants of the Harvard Personal Genome Project (Ball et al., 2014), whose files were called on GRCh37 and are lifted by the software (Table 5). The first finding is how few people got a result. The software infers no reference genotype in a lifted file (Section 5.4), and for four of the five traits the common answer is the reference genotype. So the people with a result are mostly the carriers of the other allele: all 31 lactase results are of people who carry the persistence allele, and 29 of them did not report intolerance. The agreement over the results given therefore describes carriers. The last column of Table 5 shows what the comparison would be if every position without a record were the reference genotype. The software does not make this assumption. Under it, the 11 further people have no persistence allele, and 9 of them did not report intolerance, which counts as a disagreement. The rule expects this, because most adults without the allele do not call their digestion a condition.

**Table 5.** Results for five simple traits against the answers of 43 Harvard Personal Genome Project participants, from GRCh37 call sets lifted to GRCh38. "Answered" counts the people whose answer is one of the compared categories. "Got a result" counts those of them for whom the run gave a result that decides the trait; all were read from the file, and none was inferred. The interval is a 95% Wilson interval. The last column is a sensitivity analysis and not what the software does.

| Trait | Answered | Got a result | Matched | 95% interval | If positions without a record were reference |
| :--- | ---: | ---: | ---: | :--- | ---: |
| Lactase persistence | 43 | 31 | 29 of 31 | 79.3 to 98.2% | 31 of 42 |
| Blood group O or another | 35 | 18 | 17 of 18 | 74.2 to 99.0% | 30 of 32 |
| Blue or brown eyes | 21 | 7 | 7 of 7 | 64.6 to 100% | 9 of 9 |
| Red hair | 37 | 2 | 1 of 2 | 9.5 to 90.5% | 35 of 36 |
| Sex | 31 | 15 | 15 of 15 | 79.6 to 100% | 15 of 15 |

Each of the four disagreements was read. Two people with two copies of the persistence allele reported lactose intolerance; the module itself says that 7% of carriers tested intolerant. One person who reported group O carries one copy of the inserted base at rs8176719, which this marker reads as a group other than O. One blond person carries two strong *MC1R* variants. For sex, 15 further people fall between the two thresholds and are not compared, and the thresholds were first written down after this cohort had been run. So "15 of 15" is the agreement outside a band that was not fixed blind.

The check also found two faults in the software, and both are fixed. One caller in these files writes the *ABO* insertion with one more base than the module does. The engine did not match the two spellings, so nobody got a blood-group result until it learned to read an indel written another way (Section 2.1). One of the 43 files has no header. The software read it as GRCh38, although it is on GRCh37, and inferred the group O genotype and the brown-eye genotype for a person who reports group A and blue eyes. The build of such a file is now decided from its rows (Section 5.4). Table 5 was made before that change and leaves the file out.

Three smaller groups were run the same way. For 11 participants of the Personal Genome Project UK (Chervova et al., 2019), whose files are also lifted from GRCh37, sex matched in 11 of 11, blood group in 5 of 5 (7 answered) and eye colour in 2 of 2 (4 answered), and no red-hair result was given. Six Genome in a Bottle individuals are Harvard participants, and their benchmark files are on GRCh38, so here the software does infer reference genotypes. From these files 3 of 3 blood-group results read from the file matched and 2 of 3 inferred ones did; for lactase, 1 of 1 read and 1 of 3 inferred. Full call sets of one family of three, made from reads aligned to GRCh38, gave the same disagreement as the benchmark file for the son: his genome has no insertion at rs8176719 in three call sets, and the survey records group B. The check cannot say which of the two is wrong. The inferred lactase disagreements are again people without the persistence allele who did not report intolerance.

*One person as a genome, an exome and a chip.* A result should not depend on the kind of file a person brings, except through what the file does not hold. The check (`pipelines validate-file-types`) makes the smaller files from the larger one, so that a difference between them is a difference in what was kept. For seven Genome in a Bottle individuals (HG001 to HG007) the genome is the benchmark call set on GRCh38, which is not a full call set: it holds the variants of the confident regions of chromosomes 1 to 22. The exome is the records inside one capture kit's regions. The chip-like file states a genotype, reference genotypes included, at the positions of a 23andMe export from the openSNP collection (Greshake et al., 2014). Each file was annotated with the 19 default modules and 20 PGS Catalog scores.

No position that two files of one person both read stated another genotype, in any module or pair of files. A genome run read about 5,700 module positions per person, the chip-like file about 840 and the exome about 130. The gene-version pair for *CYP2C19* was given from the genome for five people. From the exome and the chip-like file it was never given, and never given differently. The polygenic scores showed the fault that Section 5.4 reports for real exomes. Before the rule for partial files, the exome showed a percentile for all 231 pairs of person and score that had one from the genome, and 167 of them lay more than 10 points from the genome's. With the rule, no exome percentile is shown. The chip-like file shows 31 of 238, each with at least 90% of the score's variants. Eight of those 31 still lie more than 10 points from the genome's percentile (at most 37), all in three scores. This is open: the share of a score's variants does not say how much of its weight the missing ones carry. The made exome was also compared with a real exome of the same people: of about 21,700 calls, 20,100 to 20,800 are in the real exome, with the same genotype in 99.7 to 99.9% of them. The check shows that one position gives one result whichever file it came from. It does not show that a real chip would agree with the genome.

The same run compared one lifted genome with the same person's GRCh38 file (HG002, both benchmark sets). Of the 12 scores with a percentile in both, the percentile moved by a median of 5.6 points and by at most 15.7, and part of that comes from the two benchmark sets, not from the lift. A lifted genome therefore keeps its percentile, and the report marks it as approximate.

*Polygenic scores against reported height, IQ and education.* The third comparison used chip files that members of openSNP published with their own answers. The comparisons were written down before any score was computed. Of 394 accounts with a reported IQ or education and a genotype file, 332 were read and scored, and the comparison was made in the largest ancestry cluster, within each chip version. A height score followed reported height (PGS004407, rank correlation 0.37, 95% interval 0.21 to 0.50, 147 people). One of three intelligence scores followed reported IQ (PGS004427, 0.34, 0.14 to 0.51, 93 people), and the other two did not. The main education score was weak (PGS003573, 0.13, -0.01 to 0.25, 225 people). These chips hold 38 to 39% of each score's variants, a coverage at which the software shows no percentile. So the comparison is of partial sums, and it says nothing about the percentiles shown for whole genomes. The answers are self-reported, and the people who post an IQ are not a sample of a population: the median reported value is 138. A rank correlation of 0.34 leaves almost 90% of the differences unexplained, so no score here can state a person's IQ. The IQ result rests on one small cohort.

These checks have limits that go with every number above. The answers are what a participant typed once; nobody measured a blood group. The groups are small, and 38 of the 43 Harvard participants describe themselves as White. Only simple traits were compared, so nothing here shows that a risk result is right.
<!-- @/rev PP1 -->

## **5. Discussion**

<!-- @rev T6 rounds=3 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-27 -->
The platform connects a genome to the evidence used to annotate it: an individual variant's supporting studies and the reference population behind a polygenic percentile.<!-- @rev F5 rounds=3 by=claude:2026-10-26,claude:2026-11-21,claude:2026-12-25 --> Because the main operations are reachable from a web interface, an AI assistant or a Python library, one installation serves citizen scientists reading their own genome, researchers who publish and test modules, and developers who build on its libraries (Box 1).<!-- @/rev F5 --> The Longevity Variants example makes that connection visible at one locus; the module format lets researchers extend it to other questions without changing the annotation engine. Local execution and visible provenance address two practical barriers to exploration: having to upload the genome to a third-party server, and curation that users cannot verify. Their value depends on the underlying calls, studies and curation, whose limits are discussed below.
<!-- @/rev T6 -->

### **5.1 Limitations of Variant Annotation**

<!-- @rev R17 rounds=8 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-12-13 -->
Variant annotation tools <!-- @rev C30 rounds=2 by=robi:2026-09-25,claude:2026-10-10 -->are based on<!-- @/rev C30 --> statistical associations from published literature. Most reported variants are associations from genome-wide association studies (GWAS) without an established causal mechanism; many GWAS hits are tagging SNPs, and effect sizes typically shrink in replication. Heritability is a population-level statistic, not a measure of individual determinism, and estimates change with environment, study design and cohort. A polygenic risk score is a linear weighted sum that reflects where an individual falls in a reference population's distribution. However, not all biological effects are linear, and a polygenic score does not always capture gene-gene and gene-environment interactions, feedback loops, developmental windows and compensatory mechanisms. When the PGS Catalog was first described, most of its scores had been developed in individuals of European ancestry (Lambert et al., 2021), so associations may not transfer to other ancestries (Section 5.4).
<!-- @/rev R17 -->

<!-- @rev R18 rounds=5 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-12-13 -->
AI-generated modules carry additional uncertainty: they are automated drafts produced by language models reading published papers, and they will contain mistakes. Users should trust them less than expert-curated modules and review the underlying evidence. Errors can also enter before and during annotation: raw VCFs contain false positives, and automated annotations have inherent error rates. Just-DNA-Lite is a research tool and does not interpret results in a clinical context.
<!-- @/rev R18 -->

### **5.2 Local Processing and Data Privacy**

<!-- @rev R19 rounds=9 by=robi:2026-09-25,claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-11-19,claude:2026-12-25 -->
Core annotation and PRS computation use local genome files, cached reference datasets and local result storage. Downloading reference data does not require uploading the user's genome to the Internet. This architecture reduces the need to disclose genomic data to a hosted analysis service. However, local execution is not a guarantee against disclosure through other parts of the workflow, and the optional AI explanations and MCP clients need a privacy assessment of their own. In an annotation report, each variant row with an rsID has buttons that open a prepared question about it in ChatGPT, Claude, Perplexity or Grok. Following one sends that variant's genotype, gene and stored interpretation to that provider. A polygenic-score trait report in the earlier interface has the same buttons, and following one sends that trait's results, model by model, to the provider. When an assistant uses an external model provider, prompts and tool outputs may transmit sensitive results even if the raw VCF remains local. Privacy therefore depends on the deployment, the selected services and the information shared with them. The platform's local architecture alone does not establish regulatory compliance.
<!-- @/rev R19 -->

### **5.3 Platform Philosophy: Transparency and the Right to Read Your Own Genome**

<!-- @rev R20 rounds=4 by=robi:2026-09-25,claude:2026-10-19,claude:2026-10-19,claude:2026-10-27 -->
Just-DNA-Lite starts from the view that people have the right to read and explore their own genomic data, and that well-intentioned researchers have the right to work with public genomes without a gatekeeper's permission. Many data-protection laws give people a right of access to their personal data. In the European Union, for example, the GDPR's right of access (Article 15) entitles individuals to obtain a copy of their personal data, and the emerging European Health Data Space is designed to give people access to and control over their own health information. A tool that runs locally and shows users useful information in their own genome helps them exercise a right they already have.
<!-- @/rev R20 -->

<!-- @rev R21 rounds=6 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27 -->
Genomic findings can be misinterpreted or provide false reassurance, particularly when analytical errors and ancestry differences are overlooked (Tandy-Connor et al., 2018; Manrai et al., 2016). The interface presents model provenance, variant-match rates, ancestry context and differences among scores to make these limitations inspectable. Displaying this information is a design choice; whether it improves user understanding requires a usability study. The platform is not intended to provide medical advice. Each report states that it is not a diagnosis and that clinical decisions, medicines, supplements and lifestyle changes need review by a qualified healthcare professional together with validated testing. The interface also advises re-testing interesting findings with a clinically validated method in a certified laboratory.
<!-- @/rev R21 -->

### **5.4 Limitations**

<!-- @rev R22 rounds=22 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-13,claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-11-20,claude:2026-12-13,claude:2026-12-15,claude:2026-12-15,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25,claude:2026-12-25,claude:2026-12-27 -->
**Transferability across ancestries.** The percentile distributions based on 1000 Genomes provide population-specific reference points (AFR, AMR, EAS, EUR, SAS), but most modules and PGS Catalog scoring files derive from predominantly European cohorts; transferability to non-European populations is a known limitation of the source data<!-- @rev WN2 rounds=1 by=claude:2026-12-22 --> (Martin et al., 2019; Privé et al., 2022; Ding et al., 2023)<!-- @/rev WN2 -->. The quality labels take a score's AUROC from its largest Catalog evaluation, with European-ancestry evaluations preferred, whatever the ancestry of the genome scored. A label can therefore overstate how well a score performs in another ancestry.

**Ancestry selection.** The reference superpopulation is inferred from the genome and can be changed by the user, but five continental superpopulations do not represent admixed or finer-scale ancestry.

**Input format.** The platform supports whole-genome (WGS) and whole-exome (WES) VCFs on GRCh38 and, since 25 December 2026, the raw downloads of two consumer genotyping chips, 23andMe and AncestryDNA. Other chip layouts are refused by name until they have been run, and a VCF made from a genotyping array is treated as a chip file. A chip tests far fewer positions than sequencing reads, and the platform treats it accordingly. A position the chip does not list is reported as not on the chip and is never inferred as reference. Insertions and deletions are not read, nor are the mitochondrial positions of a 23andMe file. No ancestry is called, and a polygenic score shows a percentile only when the chip holds at least 90% of the score's variants. A chip file needs the same one-time preparation as a GRCh37 file (Section 2.1), because its reference letters are read from the reference genome. We ran chip input on the three public files of one person from the openSNP archive: a 23andMe export, an AncestryDNA export and a whole-genome VCF (`docs/CHIP_FILES.md`). Each chip agreed with the genome at about 99.7% of the positions where it gave a result. The chips gave a result at 5.6% and 8.0% of the 387,620 positions that the default modules of that run read. Of 20 PGS Catalog scores, one reached the 90% bound on the 23andMe file and five on the AncestryDNA file. A single position can still be read wrongly: at the main APOE position the AncestryDNA file differs from both the genome and the 23andMe file, which changes the APOE result. A result read from a chip therefore carries a caution in the report and does not replace a laboratory test. One person's files show that chip input runs; they do not validate it. An exome is read with limits of the same kind. We ran the exomes of nine Genome in a Bottle people, each called by two variant callers, 18 files in all, with the 19 default modules (`docs/EXOMES.md`). No absent position was inferred as reference in any of them. A module made from association studies reads few of its positions from an exome: a median of 14 of the 342 positions of the coronary module, against 333 from the whole genomes of five of the same people. None of the three ancestry models gave an answer for an exome, and none gave a wrong one. The exomes held a median of 0.6% to 20% of the variants of the 33 polygenic scores we tried, so the 90% rule withheld the percentile for all 594 pairs of a file and a score. Until 25 December 2026 that rule covered chip files only. Before then, 504 of the 594 pairs showed a percentile marked reliable, although most of each score had been computed from positions assumed to be reference; for one person a score read the 91st to 92nd percentile from the exome and the 8th from the whole genome. A report on one person does not yet say that its file is an exome. Supplementary S18 gives the run in full. The just-prs library can score a GRCh37 sample against the PGS Catalog's harmonized GRCh37 files. Annotation reads GRCh38 positions only. The build of a VCF is read from the chromosome lengths its header lists (by the just-vcf library); a GRCh37 file is lifted to GRCh38 when it is normalized, through Ensembl's GRCh37-to-GRCh38 chain, and a file on any other build is refused. The lift works only after a one-time preparation (Section 2.1). The lift has costs. On the Genome in a Bottle (GIAB) HG002 benchmark genome it left 7,314 of 4,033,796 rows behind (0.18%), and of the 3,857,501 lifted rows inside the GRCh38 benchmark regions, 3,843,952 matched the GRCh38 benchmark in position, alleles and genotype (`docs/LIFTOVER.md`). Missing calls are not restored as reference genotypes in a lifted sample, and indels are not left-aligned on GRCh38, so a module joined by position can miss an indel in a repeat. A file whose header does not show its build is no longer read as GRCh38 on trust. Its rows are counted against a table of 100,000 common variants whose position differs between the two builds. A file whose rows show GRCh37 is lifted, one whose rows show GRCh38 is read as written, and one the rows do not settle is refused (`docs/LIFTOVER.md`). One of the Harvard Personal Genome Project files of Section 4.6 is written without a header: it matched 59,246 of these variants at their GRCh37 positions and 11 at their GRCh38 positions. In all 77 public files tested whose header names a build, the rows gave the same build. Before this check the software read such a file as GRCh38, and a GRCh37 file read so gives wrong results, not slightly shifted ones. In a trial on three simulated genomes, drawn from public allele frequencies, such a file lost about 99% of its true results and showed about 47 false ones per person, nearly all of them marked pathogenic or likely pathogenic (`docs/probes/BUILD_FROM_DATA.md` in the repository). A common variant of one build can lie at the position number of a rare disease variant of the other, with the same letters, so the check of the reference letters does not catch it. No real person's file was read in that trial. A report made from a file that was read before the check, and whose build is not named, opens with a warning and infers nothing. The T2T-CHM13 reference, the first complete (telomere-to-telomere) human genome assembly, is not supported.

<!-- @rev C2d rounds=9 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-13,claude:2026-10-19,claude:2026-10-19,claude:2026-10-28,claude:2026-11-20,claude:2026-12-13,claude:2026-12-22 -->
**Benchmark scope.** Annotation runtime was measured on three whole-genome call sets from three people, all public, and score agreement on one. These benchmarks describe computational performance. Agreement with PLINK2 shows only that, on one genome, the two tools produced close totals under their own matching rules, with absent loci not counted. The benchmarks do not establish predictive accuracy or agreement in rankings across individuals.<!-- @/rev C2d --> <!-- @rev C28 rounds=4 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-19,claude:2026-12-22 -->Nor do they test whether annotations are correct, which depends on two things: whether the cited studies are right, and whether each module records their findings faithfully (which variant, allele and genotype, and what the report says about it).

**Module provenance.** <!-- @rev C35 rounds=5 by=robi:2026-09-25,claude:2026-10-10,claude:2026-10-26,claude:2026-12-22,claude:2026-12-22 -->Modules published by others are not treated as accurate by default: community- and AI-generated modules will contain mistakes. Instead of gatekeeping, the platform makes provenance visible,<!-- @/rev C35 --> so that a reader can judge how far to trust a module: the curator, method and authorship fields, declared by each module's builder and not verified, can record whether an expert or an AI drafted a module. A field the builder leaves unset takes the format's default value, and a reader cannot yet tell such a default from a declared value. For example, the project's own Pharmacogenomics module, drafted from a ClinPGx release by a script, carries the default curator and method (Table S4).<!-- @/rev C28 -->
<!-- @/rev R22 -->

### **5.5 Future Directions**

<!-- @rev R23 rounds=16 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-13,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-27,claude:2026-12-15,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-22,claude:2026-12-25,claude:2026-12-27 -->
Two extensions are underway or planned: fuller consumer-microarray support and T2T reference support. Within the ROGEN consortium, whose project funds this work (see Funding), population-calibrated polygenic risk scores are planned for a Romanian genomic cohort of approximately 5,000 individuals. That cohort is being sequenced as of October 2026, and none of the work reported here uses cohort data.

The check of results against participants' own answers (Section 4.6) covers a few dozen people and five traits. Larger groups, more traits and genomes called on GRCh38, for which the software infers reference genotypes, are the next step.

How best to curate and validate a large, decentralized ecosystem of genomic annotations is not yet known; Just-DNA-Lite is offered as a platform and as a testbed for that question.
<!-- @/rev R23 -->

### **5.6 Conclusion**

<!-- @rev R24 rounds=18 by=robi:2026-09-25,claude:2026-10-19,claude:2026-10-19,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-10-28,claude:2026-11-21,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-25 -->
Just-DNA-Lite gives researchers, including citizen scientists, a local way to read a genome against published evidence. It offers polygenic scoring of the PGS Catalog with the context to read each result, a registry of installable annotation modules that grows as researchers publish them, and its main operations from a web interface, AI assistants and Python libraries. The reported benchmarks <!-- @rev A3c rounds=17 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-19,claude:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-11-19,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-23 -->are computational: they show annotation of a whole genome with the ten modules that formed the default set in October 2026 in about a minute, timed on three call sets from three people, a single timing of the current release with its 19 default modules on another machine at about three and a half minutes, and close numerical agreement between scoring engines on one genome (100 scores on chromosomes 1 to 22, with the counting of absent loci turned off).<!-- @/rev A3c --> Beyond them, the module checks of Section 4.5 show that the engine applies a module as written, for the genotypes the check covers, and compare the direction of some effects with published scores and cohort results. Neither the benchmarks nor these checks test whether an annotation is correct or how well a score predicts its trait, and evaluation across individuals, reference populations and matched-variant sets remains necessary to establish the broader reliability of these workflows. The platform provides infrastructure for research and education, without establishing clinical validity for the findings it reports. Its public demonstration offers public genomes, and a local installation analyses a user's own genome on their own computer.
<!-- @/rev R24 -->

## **Contribution Statements**

<!-- @rev P7 rounds=2 by=claude:2026-10-19,claude:2026-10-26 -->
- **Kulaga Anton**: co-founded the project, bioinformatic pipeline development, Just-DNA-Lite architecture (Dagster/Polars/DuckDB pipeline, uv workspace), just-prs library development and benchmarking, web UI development, team management, article writing
<!-- @rev R25 rounds=1 by=robi:2026-09-25 -->
- **Usanov Nikolay**: co-founded the project, Just-DNA-Lite platform development, <!-- @rev D3 rounds=2 by=claude:2026-10-10,usanov:2026-10-10 -->the module system, the population ancestry discriminator (detection and algorithm), AI-assisted module authoring<!-- @/rev D3 -->, fundraising
<!-- @/rev R25 -->
- **Borysova Olga**: <!-- @rev C12g rounds=2 by=robi:2026-09-24,claude:2026-10-13 -->module curation<!-- @/rev C12g --> and report content (<!-- @rev C12f rounds=2 by=robi:2026-09-24,claude:2026-10-13 -->longevity variants, cardiovascular traits, lipid metabolism, thrombophilia, VO2 max, athletic performance, pharmacogenomics, and the Superhuman module, built from George Church's Protective and Enhancing Alleles list<!-- @/rev C12f -->), LongevityMap database curation and expansion, pathway categorization, report structure, data collection and analysis
- **Karmazin Alexey**: lead architect of the <!-- @rev C37 rounds=2 by=robi:2026-09-25,claude:2026-10-10 -->report system of Generation I (the OakVar-based Just-DNA-Seq)<!-- @/rev C37 -->, OakVar report modules and preparation utilities, PRS modules
- **Koval Maria**: report modules, report template, <!-- @rev C12h rounds=2 by=robi:2026-09-24,claude:2026-10-13 -->code of the trait annotation modules (thrombophilia, cardiovascular)<!-- @/rev C12h -->
- **Pushkareva Malvina**: software development and testing
- **Zaharia Livia**: beta-testing, provided her whole genome for testing and benchmarking
- **Fuellen Georg**: co-supervision, valuable suggestions and comments
- **Tacutu Robi**: <!-- @rev C38 rounds=2 by=robi:2026-09-25,claude:2026-10-10 -->co-supervision,<!-- @/rev C38 --> bioinformatics and ageing research advising, LongevityMap database
<!-- @/rev P7 -->

<!-- @rev AU3 rounds=1 by=claude:2026-10-26 -->
**Acknowledgments:** We thank Ryangguk Kim (Oak Bioinformatics, LLC), who created and maintains OakVar and extended it for the Generation I platform; Alina Fedorova for bioinformatic utilities and scientific literature exploration; Sergey Evfratov for developing the Generation I pharmacogenomics (drug) module; and Volodymir Semenuik for help with documentation.
<!-- @/rev AU3 -->

<!-- @rev V17 rounds=5 by=claude:2026-10-19,claude:2026-10-27,claude:2026-11-20,claude:2026-12-13,claude:2026-12-22 -->
**Use of AI tools.** Claude Code (Anthropic; mostly the Claude Opus 5.5 model) was the main AI assistant in this work, and Codex (OpenAI; mostly GPT-6.1 Sol) served as a second model that checked Claude Code's output from time to time, through harnesses the authors wrote to catch potential mistakes. Claude Code drafted and rewrote passages throughout the manuscript, the Results and Discussion included, and checked the text against the code, the benchmark tables and the cited sources. Claude Code also wrote and edited source code of Just-DNA-Lite, which the co-author lines of the repository's commits record. Its use in the research itself, to annotate what a higher polygenic score means, is described in Section 3.2. The authors reviewed the output and take full responsibility for the content. Every number in the benchmark tables is generated by a script from the recorded runs in the repository (`docs/manuscript/benchmarks/a3/`). Details are in Supplementary S11.
<!-- @/rev V17 -->

## **Funding**

<!-- @rev R26 rounds=3 by=robi:2026-09-25,claude:2026-10-13,claude:2026-10-19 -->
This work was supported by the Ministry of Investments and European Projects, through the Managing Authority for the Health Program [PS/272/PS_P5/OP1/RSO1.1/PS_P5_RSO1.1_A9–ROGEN Project, MySMIS 324809, to A.K. and R.T.]; and the Romanian Academy [to R.T.].
<!-- @/rev R26 -->

## **Code Availability**

<!-- @rev J15 rounds=4 by=claude:2026-10-13,codex:2026-10-19,claude:2026-10-27,claude:2026-12-13 -->
**Source code:** Just-DNA-Lite (AGPL-3.0), https://github.com/dna-seq/just-dna-lite; just-prs (MIT), https://github.com/dna-seq/just-prs. Table S8 lists the repositories of both generations. Just-DNA-Lite runs on Linux, macOS and Windows. It is installed from its repository with uv (`uv sync`, then `uv run start`), or built and run as a container with Podman or Docker Compose; the optional Ensembl annotation downloads about 14.5 GB of reference data for its core table and about 14 GB more for the columns it adds beyond the rsID.
<!-- @/rev J15 -->

<!-- @rev P6 rounds=3 by=claude:2026-10-19,claude:2026-11-29,claude:2026-12-21 -->
Annotation modules and reference datasets are published to the just-dna-seq organization on HuggingFace (annotators, ensembl_variations_split, clinvar, pgs-catalog, prs-percentiles). The annotators dataset was the default source of modules until 20 December 2026; since then the platform installs its default modules from the module registry. Other fsspec-compatible sources are also supported.
<!-- @/rev P6 -->

## **Data Availability**

<!-- @rev V3 rounds=14 by=claude:2026-10-19,claude:2026-10-19,codex:2026-10-19,claude:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-12-13,claude:2026-12-21,claude:2026-12-22,claude:2026-12-25,claude:2026-12-27 -->
The two personal genomes used in the benchmarks and examples are public on Zenodo: Anton Kulaga's whole-genome VCF (Kulaga, 2026; https://doi.org/10.5281/zenodo.18370498, CC0 1.0) and Livia Zaharia's (Zaharia, 2026; https://doi.org/10.5281/zenodo.19487816, CC BY 4.0). The genomes and answers of Section 4.6 are public: those of the Harvard Personal Genome Project (https://www.personalgenomes.org/us, whose guidelines name a CC0 waiver or an equivalent public domain licence), those of the Personal Genome Project UK (https://www.personalgenomes.org.uk/data/, offered as open access data; the page names no licence), both pages as read on 27 December 2026, the Genome in a Bottle benchmark call sets (Zook et al., 2016) and the openSNP data dump of 7 April 2025 (CC0). The committed results hold the participant codes and the compared genotypes of the Harvard participants only. The HG002 VCF is the public output of the DeepVariant 1.0.0 whole-genome case study (Google, 2020; https://storage.googleapis.com/deepvariant/case-study-outputs/1.0.0/WGS/output/HG002.output.vcf.gz). The annotation modules of Table 1 are published in the module registry (https://module-registry.just-dna.life, namespace `just-dna-seq`), where each published version is immutable: the versions the benchmark downloaded on 10 October 2026 and checked by digest are listed with their digests in the benchmark record (`docs/manuscript/benchmarks/a3/env.json`), and Table S4 lists the versions of 25 December 2026; the table of 22 December, whose versions the module validation ran on, is kept beside it (`supplementary/S4_2026-12-22/`). The reference datasets the platform downloads are published on HuggingFace (https://huggingface.co/just-dna-seq): the PGS Catalog scoring files as Parquet with their cleaned metadata and the ancestry model (just-dna-seq, 2026c; revision db1a17c of 27 September 2026), the reference distributions (just-dna-seq, 2026d; revision 5570095 of 2 September 2026) and the Ensembl Variation cache (just-dna-seq, 2026b). The HuggingFace mirror of the modules (`just-dna-seq/annotators`; just-dna-seq, 2026a), which the platform read by default until 20 December 2026, held a different version from the registry's for each of the ten on 13 December 2026 (the table of that date, `docs/manuscript/v0.8/supplementary/S4_2026-12-13/` in the repository). The benchmark scripts, the record of every run and the generated tables are in the just-dna-lite repository (`docs/manuscript/benchmarks/a3/`) [and in the archived release, DOI to be added]; the just-prs rerun reported in Section 4.2, made with just-prs 0.10.2 (Git tag v0.10.2, commit f15dd7b; PyPI has no 0.10.2 release), is in the just-prs repository (`just-prs/benchmarks/results/2026-10-11/`; https://github.com/dna-seq/just-prs/tree/main/just-prs/benchmarks/results/2026-10-11). Supplementary Tables S4 and S5 and the worked report row of Supplementary S13 are provided as data files with this article.
<!-- @/rev V3 -->

## **Competing Interests**

- Anton Kulaga, Olga Borysova, Maria Koval, Nikolay Usanov, and Alexey Karmazin are co-founders of SecvADN SRL, which provides additional services on top of the open-source modules.
<!-- @rev WN9 rounds=1 by=claude:2026-12-22 -->
- Anton Kulaga and Nikolay Usanov are co-authors of the BioContextAI paper (Kuehl et al., 2025), whose registry lists `just-prs-mcp` (Section 3.2.1).
<!-- @/rev WN9 -->

## **Ethics Statement**

<!-- @rev V4 rounds=6 by=claude:2026-10-19,claude:2026-10-19,claude:2026-10-19,claude:2026-10-27,claude:2026-10-28,claude:2026-12-27 -->
The personal genomes analysed are those of two of the authors, Anton Kulaga and Livia Zaharia, each of whom published their whole-genome VCF on Zenodo on their own initiative, under an open licence (see Data Availability). Each consents to the publication of the results from their own genome shown in this paper. HG002 is a Genome in a Bottle reference sample, analysed through public variant calls (Zook et al., 2016). The checks of Section 4.6 use genomes and answers that participants of the Harvard Personal Genome Project, of the Personal Genome Project UK and of openSNP published themselves. The Personal Genome Project's guidelines state that participants share their data publicly and that neither anonymity nor confidentiality is promised to them (https://www.personalgenomes.org/us, read on 27 December 2026). We report counts and, for the Harvard participants, the project's public codes with the genotype and the answer compared; no other information about a participant is used or published. No data from the ROGEN cohort were used. The Ethics Committee of the Institute of Biochemistry of the Romanian Academy examined the work and determined that it does not constitute research on human subjects and does not require the Committee's approval (ethics register no. 17, 23 September 2026).
<!-- AUTHOR TODO: confirm with Livia Zaharia that she consents to publishing the results from her genome, before this statement says so. -->
<!-- @/rev V4 -->

## **Bibliography**

<!-- @rev C3r rounds=3 by=claude:2026-10-10,codex:2026-10-19,claude:2026-10-26 -->
Chen, T., et al. (2023). VCFshiny: an R/Shiny application for interactively analyzing and visualizing genetic variants. *Bioinformatics Advances*, 3(1), vbad107. doi:10.1093/bioadv/vbad107.

Ehman, M., et al. (2025). The cost and cost trajectory of genome sequencing and bioinformatics analysis for Indigenous children with suspected rare diseases. *Genetics in Medicine*, 27(11), 101568. doi:10.1016/j.gim.2025.101568.

Illumina (2023). Illumina's revolutionary NovaSeq X exceeds 200th order milestone in first quarter 2023. Press release, 4 April 2023 ("$200 per genome"), https://www.illumina.com/company/news-center/press-releases/2023/4b48580b-42d4-419b-8512-5adcbb069836.html; NovaSeq X product page ("$200 USD genome", sequencing consumables only, 100 Gb per genome), https://www.illumina.com/systems/sequencing-platforms/novaseq-x-plus/applications/broad-sequencing.html (accessed 10 October 2026).

Mordaunt, D. A., et al. (2024). The cost of proband and trio exome and genome analysis in rare disease: a micro-costing study. *Genetics in Medicine*, 26(4), 101058. doi:10.1016/j.gim.2023.101058.

National Human Genome Research Institute (2021). The Cost of Sequencing a Human Genome. https://www.genome.gov/about-genomics/fact-sheets/Sequencing-Human-Genome-cost (accessed 10 October 2026).

Nelson, S. C., et al. (2019). Third-Party Genetic Interpretation Tools: A Mixed-Methods Study of Consumer Motivation and Behavior. *American Journal of Human Genetics*, 105(1), 122–131. doi:10.1016/j.ajhg.2019.05.014.

O'Daniel, J. M., et al. (2025). Direct-to-Consumer Genetic Testing. *NEJM Evidence*, 4(11), EVIDra2400455. doi:10.1056/EVIDra2400455.

Ultima Genomics (2025). Ultima Genomics increases output by over 50% and lowers sequencing costs by a further 20% with the introduction of UG 100 Solaris. PR Newswire, 24 February 2025. https://www.prnewswire.com/news-releases/ultima-genomics-increases-output-by-over-50-and-lowers-sequencing-costs-by-a-further-20-with-the-introduction-of-ug-100-solaris-302382977.html

Wiewiórka, M., Khamutou, P., Zbysiński, M., & Gambin, T. (2025). polars-bio: fast, scalable, and out-of-core operations on large genomic interval datasets. *Bioinformatics*, 41(12), btaf640. doi:10.1093/bioinformatics/btaf640.

<!-- @/rev C3r -->
<!-- @rev V18 rounds=2 by=claude:2026-10-19,claude:2026-12-27 -->
Ball, M. P., et al. (2014). Harvard Personal Genome Project: lessons from participatory public research. *Genome Medicine*, 6(2), 10. https://doi.org/10.1186/gm527

Behera, S., et al. (2024). Comprehensive genome analysis and variant detection at scale using DRAGEN. *Nature Biotechnology*, 43(7), 1177–1191. https://doi.org/10.1038/s41587-024-02382-1

<!-- @/rev V18 -->
<!-- @rev I5 rounds=1 by=codex:2026-10-19 -->
Broer, L., et al. (2015). GWAS of longevity in CHARGE consortium confirms APOE and FOXO3 candidacy. *The Journals of Gerontology: Series A*, 70(1), 110–118. https://doi.org/10.1093/gerona/glu166
<!-- @/rev I5 -->

<!-- @rev V19 rounds=1 by=claude:2026-10-19 -->
Byrska-Bishop, M., et al. (2022). High-coverage whole-genome sequencing of the expanded 1000 Genomes Project cohort including 602 trios. *Cell*, 185(18), 3426–3440.e19. https://doi.org/10.1016/j.cell.2022.08.004

<!-- @/rev V19 -->
<!-- @rev I6 rounds=1 by=codex:2026-10-19 -->
Caruso, C., et al. (2022). How important are genes to achieve longevity? *International Journal of Molecular Sciences*, 23(10), 5635. https://doi.org/10.3390/ijms23105635
<!-- @/rev I6 -->

<!-- @rev V20 rounds=2 by=claude:2026-10-19,claude:2026-12-27 -->
Chang, C. C., et al. (2015). Second-generation PLINK: rising to the challenge of larger and richer datasets. *GigaScience*, 4, 7. https://doi.org/10.1186/s13742-015-0047-8

Chervova, O., et al. (2019). The Personal Genome Project-UK, an open access resource of human multi-omics data. *Scientific Data*, 6(1), 257. https://doi.org/10.1038/s41597-019-0205-4

Costello, N. (2026). GeneChat MCP server [software]. https://github.com/natecostello/genechat-mcp

Dagster Labs (2026). Dagster: an orchestration platform for data assets. https://github.com/dagster-io/dagster

<!-- @/rev V20 -->
<!-- @rev WN3 rounds=1 by=claude:2026-12-22 -->
Ding, Y., et al. (2023). Polygenic scoring accuracy varies across the genetic ancestry continuum. *Nature*, 618(7966), 774–781. https://doi.org/10.1038/s41586-023-06079-4

<!-- @/rev WN3 -->
<!-- @rev V21 rounds=1 by=claude:2026-10-19 -->
Dyer, S. C., et al. (2025). Ensembl 2025. *Nucleic Acids Research*, 53(D1), D948–D957. https://doi.org/10.1093/nar/gkae1071

<!-- @/rev V21 -->
<!-- @rev WN4 rounds=2 by=claude:2026-12-22,claude:2026-12-27 -->
Gerke, S., Jacoby, M. B., & Cohen, I. G. (2025). Bankruptcy, genetic information, and privacy: selling personal information. *New England Journal of Medicine*, 392(10), 937–939. https://doi.org/10.1056/NEJMp2415835

Greshake, B., Bayer, P. E., Rausch, H., & Reda, J. (2014). openSNP: a crowdsourced web resource for personal genomics. *PLoS ONE*, 9(3), e89204. https://doi.org/10.1371/journal.pone.0089204

<!-- @/rev WN4 -->
<!-- @rev JA3 rounds=2 by=claude:2026-10-27,claude:2026-11-29 -->
[dataset] Google (2020). DeepVariant 1.0.0 whole-genome case study: HG002 output VCF. https://storage.googleapis.com/deepvariant/case-study-outputs/1.0.0/WGS/output/HG002.output.vcf.gz.

[dataset] just-dna-seq (2026a). annotators: Genomic Variant Annotators. HuggingFace. https://huggingface.co/datasets/just-dna-seq/annotators.

[dataset] just-dna-seq (2026b). ensembl_variations_split: Ensembl variation (split parquet). HuggingFace. https://huggingface.co/datasets/just-dna-seq/ensembl_variations_split.

[dataset] just-dna-seq (2026c). pgs-catalog: PGS Catalog scoring files and metadata (Parquet). HuggingFace. https://huggingface.co/datasets/just-dna-seq/pgs-catalog.

[dataset] just-dna-seq (2026d). prs-percentiles. HuggingFace. https://huggingface.co/datasets/just-dna-seq/prs-percentiles.

<!-- @/rev JA3 -->
<!-- @rev MV2 rounds=1 by=claude:2026-12-22 -->
Karczewski, K. J., et al. (2025). Pan-UK Biobank genome-wide association analyses enhance discovery and resolution of ancestry-enriched effects. *Nature Genetics*, 57(10), 2408–2417. https://doi.org/10.1038/s41588-025-02335-7

<!-- @/rev MV2 -->
<!-- @rev AN3 rounds=1 by=claude:2026-12-25 -->
Alexander, D. H., Novembre, J., & Lange, K. (2009). Fast model-based estimation of ancestry in unrelated individuals. *Genome Research*, 19(9), 1655–1664. https://doi.org/10.1101/gr.094052.109

Avsec, Ž., et al. (2026). Advancing regulatory variant effect prediction with AlphaGenome. *Nature*, 649(8099), 1206–1218. https://doi.org/10.1038/s41586-025-10014-0

Koenig, Z., et al. (2024). A harmonized public resource of deeply sequenced diverse human genomes. *Genome Research*, 34(5), 796–809. https://doi.org/10.1101/gr.278378.123

<!-- @/rev AN3 -->
<!-- @rev WN8 rounds=1 by=claude:2026-12-22 -->
Kuehl, M., et al. (2025). BioContextAI is a community hub for agentic biomedical systems. *Nature Biotechnology*, 43(11), 1755–1757. https://doi.org/10.1038/s41587-025-02900-9

<!-- @/rev WN8 -->
<!-- @rev V5 rounds=1 by=claude:2026-10-19 -->
[dataset] Kulaga, A. (2026). Anton Kulaga genome. Zenodo. https://doi.org/10.5281/zenodo.18370498.

<!-- @/rev V5 -->
<!-- @rev I7 rounds=1 by=codex:2026-10-19 -->
Kulaga, A., et al. (2024). Just-DNA-Seq, open-source personal genomics platform: longevity science for everyone. *arXiv*:2403.19087. https://arxiv.org/abs/2403.19087
<!-- @/rev I7 -->

<!-- @rev MV3 rounds=1 by=claude:2026-12-22 -->
Kurki, M. I., et al. (2023). FinnGen provides genetic insights from a well-phenotyped isolated population. *Nature*, 613(7944), 508–518. https://doi.org/10.1038/s41586-022-05473-8

<!-- @/rev MV3 -->
<!-- @rev I8 rounds=1 by=codex:2026-10-19 -->
Lambert, S. A., et al. (2021). The Polygenic Score Catalog as an open database for reproducibility and systematic evaluation. *Nature Genetics*, 53(4), 420–425. https://doi.org/10.1038/s41588-021-00783-5
<!-- @/rev I8 -->

Lambert, S. A., et al. (2024). Enhancing the Polygenic Score Catalog with tools for score calculation and ancestry normalization. *Nature Genetics*, 56(10), 1989–1994. https://doi.org/10.1038/s41588-024-01937-x

<!-- @rev V22 rounds=2 by=claude:2026-10-19,claude:2026-12-22 -->
Landrum, M. J., et al. (2025). ClinVar: updates to support classifications of both germline and somatic variants. *Nucleic Acids Research*, 53(D1), D1313–D1321. https://doi.org/10.1093/nar/gkae1090

<!-- @/rev V22 -->
<!-- @rev WN5 rounds=1 by=claude:2026-12-22 -->
LoTempio, J. E., Jr., et al. (2025). Impact of the 23andMe bankruptcy on preserving the public benefit of scientific data. *Nature Genetics*, 57(12), 2933–2936. https://doi.org/10.1038/s41588-025-02423-8

<!-- @/rev WN5 -->
<!-- @rev RC5a rounds=1 by=claude:2026-10-27 -->
Manichaikul, A., et al. (2010). Robust relationship inference in genome-wide association studies. *Bioinformatics*, 26(22), 2867–2873. https://doi.org/10.1093/bioinformatics/btq559

<!-- @/rev RC5a -->
<!-- @rev I9 rounds=1 by=codex:2026-10-19 -->
Manrai, A. K., et al. (2016). Genetic misdiagnoses and the potential for health disparities. *The New England Journal of Medicine*, 375(7), 655–665. https://doi.org/10.1056/NEJMsa1507092
<!-- @/rev I9 -->

<!-- @rev WN6 rounds=1 by=claude:2026-12-22 -->
Martin, A. R., et al. (2019). Clinical use of current polygenic risk scores may exacerbate health disparities. *Nature Genetics*, 51(4), 584–591. https://doi.org/10.1038/s41588-019-0379-x

<!-- @/rev WN6 -->

<!-- @rev RC5b rounds=2 by=claude:2026-10-27,claude:2026-10-28 -->
McLaren, W., et al. (2016). The Ensembl Variant Effect Predictor. *Genome Biology*, 17, 122. https://doi.org/10.1186/s13059-016-0974-4

Oak Bioinformatics (2026). OakVar, version 2.13.1 [software]. https://github.com/rkimoakbioinformatics/oakvar

Pagel, K. A., et al. (2020). Integrated informatics analysis of cancer-related variants. *JCO Clinical Cancer Informatics*, 4, 310–317. https://doi.org/10.1200/CCI.19.00132

Pain, O., Al-Chalabi, A., & Lewis, C. M. (2024). The GenoPred pipeline: a comprehensive and scalable pipeline for polygenic scoring. *Bioinformatics*, 40(10), btae551. https://doi.org/10.1093/bioinformatics/btae551

<!-- @/rev RC5b -->
<!-- @rev V23 rounds=2 by=claude:2026-10-19,claude:2026-12-22 -->
Poplin, R., et al. (2017). Scaling accurate genetic variant discovery to tens of thousands of samples. *bioRxiv*, 201178. https://doi.org/10.1101/201178

Poplin, R., et al. (2018). A universal SNP and small-indel variant caller using deep neural networks. *Nature Biotechnology*, 36(10), 983–987. https://doi.org/10.1038/nbt.4235

Privé, F., et al. (2022). Portability of 245 polygenic scores when derived from the UK Biobank and applied to 9 ancestry groups from the same cohort. *The American Journal of Human Genetics*, 109(1), 12–23. https://doi.org/10.1016/j.ajhg.2021.11.008

Raasveldt, M., & Mühleisen, H. (2019). DuckDB: an embeddable analytical database. *Proceedings of the 2019 International Conference on Management of Data (SIGMOD '19)*, 1981–1984. https://doi.org/10.1145/3299869.3320212

Ram, N., et al. (2025). The precarious future of consumer genetic privacy. *Science*, 389(6765), 1092–1094. https://doi.org/10.1126/science.adz7229

Reflex (2026). Reflex: web apps in pure Python. https://github.com/reflex-dev/reflex

<!-- @/rev V23 -->
<!-- @rev V24 rounds=1 by=claude:2026-10-19 -->
Shenhar, B., Pridham, G., De Oliveira, T. L., Raz, N., Yang, Y., Deelen, J., Hägg, S., & Alon, U. (2026). Heritability of intrinsic human life span is about 50% when confounding factors are addressed. *Science*, 391(6784), 504–510. https://doi.org/10.1126/science.adz1187

<!-- @/rev V24 -->
<!-- @rev I10 rounds=1 by=codex:2026-10-19 -->
Tacutu, R., et al. (2018). Human Ageing Genomic Resources: new and updated databases. *Nucleic Acids Research*, 46(D1), D1083–D1090. https://doi.org/10.1093/nar/gkx1042
<!-- @/rev I10 -->

<!-- @rev I11 rounds=2 by=codex:2026-10-19,claude:2026-10-28 -->
Tandy-Connor, S., et al. (2018). False-positive results released by direct-to-consumer genetic tests highlight the importance of clinical confirmation testing for appropriate patient care. *Genetics in Medicine*, 20(12), 1515–1521. https://doi.org/10.1038/gim.2018.38

Vink, R., et al. (2026). pola-rs/polars [software]. Zenodo. https://doi.org/10.5281/zenodo.7697217
<!-- @/rev I11 -->

<!-- @rev RC5c rounds=1 by=claude:2026-10-27 -->
Wang, K., Li, M., & Hakonarson, H. (2010). ANNOVAR: functional annotation of genetic variants from high-throughput sequencing data. *Nucleic Acids Research*, 38(16), e164. https://doi.org/10.1093/nar/gkq603

<!-- @/rev RC5c -->
<!-- @rev V25 rounds=1 by=claude:2026-10-19 -->
Whirl-Carrillo, M., et al. (2021). An evidence-based framework for evaluating pharmacogenomics knowledge for personalized medicine. *Clinical Pharmacology & Therapeutics*, 110(3), 563–572. https://doi.org/10.1002/cpt.2350

<!-- @/rev V25 -->
<!-- @rev V6 rounds=1 by=claude:2026-10-19 -->
[dataset] Zaharia, L. (2026). Livia Zaharia genome. Zenodo. https://doi.org/10.5281/zenodo.19487816.

<!-- @/rev V6 -->
<!-- @rev V26 rounds=1 by=claude:2026-10-19 -->
Zhang, D., et al. (2020). Fast and robust ancestry prediction using principal component analysis. *Bioinformatics*, 36(11), 3439–3446. https://doi.org/10.1093/bioinformatics/btaa152

Zook, J. M., et al. (2016). Extensive sequencing of seven human genomes to characterize benchmark reference materials. *Scientific Data*, 3, 160025. https://doi.org/10.1038/sdata.2016.25
<!-- @/rev V26 -->
