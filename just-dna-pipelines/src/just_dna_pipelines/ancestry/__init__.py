"""Ancestry models run on a sample (roadmap RM23).

``models`` lists the models (one entry each), ``artefacts`` finds and installs the files they need,
``fine`` places a genome among a reference panel's populations, ``mixture`` fits it as a mixture of gnomAD's
groups, ``ancient`` as a mixture of three ancient source populations (``ancient_panel`` builds its panel),
``compute.run_models`` runs them on a sample's normalized parquet, and ``results`` keeps what they
said in ``ancestry.json`` beside the sample and tells a reader its state. docs/ANCESTRY.md has what each
answer means.

Nothing is imported here: the API reads `models`, `artefacts` and `results` only, and a re-export of
`compute` made every route depend on private names of just-vcf and just-prs that `fine` uses (an import that
failed took the whole API down; the independent review, 2026-12-24).
"""
