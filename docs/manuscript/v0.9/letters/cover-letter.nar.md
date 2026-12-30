Dear Editor,

We submit “Just-DNA-Lite: a Local-First, Open-Source Platform for Personal Genome Annotation and Polygenic Risk Scoring” for consideration as a Methods article in Nucleic Acids Research. Just-DNA-Lite annotates a VCF and computes polygenic risk scores locally, so the genome does not have to be uploaded to a third-party server. What the platform reports comes from modules, versioned tables of variant-trait associations that researchers write as tables, with no program code, and publish to just-dna-registry, an open registry. On one workstation, the ten modules that formed the default set in October 2026 annotate a whole genome in about a minute, and on one genome and 100 scores, just-prs and PLINK2 gave nearly the same results.

The reported benchmarks are computational, and none of the tests measures how well a risk result or a polygenic percentile predicts a person's trait.

Nucleic Acids Research's guidelines describe Methods articles as “New methods should demonstrate superior performance through comparative testing to existing alternatives with fair benchmarking”. The comparison with an existing system that the paper holds is of annotation time: we measured the annotation wall time and peak memory of Just-DNA-Lite against the Generation I OakVar-based system on one workstation, where the median full Generation II run took 33.2 s against 6,005.4 s for Generation I on Anton Kulaga's published call set, and these ratios apply to these configurations and these inputs, rather than to OakVar generally.

[TO FILL, optional: a recent paper in Nucleic Acids Research close to this one, if the authors know one]

Use of AI tools: Claude Code (Anthropic; mostly the Claude Opus 5.5 model) was the main AI assistant in this work, and Codex (OpenAI; mostly GPT-6.1 Sol) served as a second model that checked Claude Code's output from time to time. Claude Code drafted and rewrote passages throughout the manuscript, the Results and Discussion included, and wrote and edited source code of Just-DNA-Lite. The authors reviewed the output and take full responsibility for the content.

Anton Kulaga, Olga Borysova, Maria Koval, Nikolay Usanov, and Alexey Karmazin are co-founders of SecvADN SRL, which provides additional services on top of the open-source modules. Anton Kulaga and Nikolay Usanov are co-authors of the BioContextAI paper (Kuehl et al., 2025), whose registry lists just-prs-mcp.

Yours sincerely,

Robi Tacutu, Institute of Biochemistry of the Romanian Academy, Bucharest, Romania, corresponding author, for all authors
[TO FILL: the corresponding author's email]
