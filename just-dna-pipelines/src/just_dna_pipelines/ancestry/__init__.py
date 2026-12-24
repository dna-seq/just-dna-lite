"""Ancestry models run on a sample (roadmap RM23).

``models`` lists the models (one entry each), ``artefacts`` finds and installs the files they need,
``fine`` places a genome among a reference panel's populations, ``mixture`` fits it as a mixture of gnomAD's
groups, ``compute.run_models`` runs them on a sample's normalized parquet, and ``results`` keeps what they
said in ``ancestry.json`` beside the sample and tells a reader its state. docs/ANCESTRY.md has what each
answer means.
"""

from just_dna_pipelines.ancestry.compute import run_models  # noqa: F401
