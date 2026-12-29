Dear Editor,

We submit “Just-DNA-Lite: a Local-First, Open-Source Platform for Personal Genome Annotation and Polygenic Risk Scoring” for consideration as a Research Article in iScience. Just-DNA-Lite annotates a VCF and computes polygenic risk scores locally, so the genome does not have to be uploaded to a third-party server. What the platform reports comes from modules, versioned tables of variant-trait associations that researchers write as tables, with no program code, and publish to just-dna-registry, an open registry. On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute, and on one genome and 100 scores, just-prs and PLINK2 gave nearly the same results.

Researchers with a whole-genome variant file (VCF) can find it hard to annotate it against published databases without programming expertise, and commercial reports do not show how a result was reached. In the platform, modules are data: versioned tables of variant-trait associations with their sources, written as CSV and YAML without code, which users install and apply to their genome with no new software release. Table S7 compares the documented features of 24 tools for personal-genome annotation, polygenic scoring and AI-assisted interpretation; none of them documents a graphical interface, annotation sets that users add as data tables without writing code, PGS Catalog scoring and ancestry-matched percentiles together. Just-DNA-Lite gives researchers, including citizen scientists, a local way to read a genome against published evidence. The reported benchmarks are computational, and none of the tests measures how well a risk result or a polygenic percentile predicts a person's trait; the platform is infrastructure for research and education and does not establish the clinical validity of what it reports.

iScience's guidelines describe Research Articles as “Manuscripts that are technically accurate but do not report a significant contribution will not be considered”. The comparison with an existing system that the paper holds is of annotation time: we measured the annotation wall time and peak memory of Just-DNA-Lite against the Generation I OakVar-based system on one workstation, where the median full Generation II run took 33.2 s against 6,005.4 s for Generation I on Anton Kulaga's published call set, and these ratios apply to these configurations and these inputs, rather than to OakVar generally.

[TO FILL, optional: a recent paper in iScience close to this one, if the authors know one]

Anton Kulaga, Olga Borysova, Maria Koval, Nikolay Usanov, and Alexey Karmazin are co-founders of SecvADN SRL, which provides additional services on top of the open-source modules. Anton Kulaga and Nikolay Usanov are co-authors of the BioContextAI paper (Kuehl et al., 2025), whose registry lists just-prs-mcp.

Yours sincerely,

Robi Tacutu, Institute of Biochemistry of the Romanian Academy, Bucharest, Romania, corresponding author, for all authors
[TO FILL: the corresponding author's email]
