# Longevity genetics

Variants linked to lifespan and healthy ageing, each graded by evidence tier.

This module is the Longevity Map curated again from its evidence. Each locus is a curated row in
<https://github.com/dna-seq/longevity-loci>, and each claim in a row cites a passage quoted word for word from the
article it rests on. The tables here are an export of those rows; nothing is edited in the module by hand.

## What this module is not

- **Not a score.** The module authors no weights and forms no sum over variants. Read each result by its direction
  and its evidence tier.
- **Not all of it is support.** Tier D rows are kept so that a reader who meets a well-known candidate variant
  learns that the finding is not supported. They carry no effect size on the variant row; the estimate stays on
  its study line.
- **Not finished and not licensed.** The module records no closure, and `module_spec.yaml` names no licence.
  `licensing.csv` lists the sources the coordinates were resolved against.

## How the rows were chosen

- **Tiers.** A: well established (genome-wide significant and independently replicated); B: likely (genome-wide
  significant, replication missing or partial); C: early evidence (suggestive, or replicated only in small
  studies, or a preprint); D: not supported (a candidate finding with no adequate replication, or contradicted).

- **Where the tier is.** Each variant row carries its tier as a flag (`tier:A` to `tier:D`), and the rows'
  priority follows it.
- **Markers of biological ageing.** Rows in the category `ageing_markers` (telomere length, epigenetic age
  acceleration and the like) state every genotype as neutral with direction `unknown`: the studies say which way
  the marker moves, and what that means for lifespan is not known.
- **APOE.** The ε2, ε3 and ε4 pairs are in `haplotypes.csv` and `diplotypes.csv`. rs429358 and rs7412 have no
  genotype rows of their own; their studies are in `studies.csv`.
- **Study lines.** A paper gives one line per analysis the row cites. The format has no value for a nominal
  result, so a result significant only at the authors' own threshold is written `significant`, with
  "not genome-wide" in `statistical_test`. A P value is the one the paper prints for that analysis.
- **Effect units.** Each study line states its own unit in a sentence, so the units at one variant differ
  between studies and are not comparable without reading them.
- **Build and species.** GRCh38, human.
