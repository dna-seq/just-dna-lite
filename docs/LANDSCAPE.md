# Landscape

Projects that do some of what just-dna-lite does: what we take from each, and what we leave. Kept by
`pm-winternewt`. Each entry holds only at its pinned version and date; the full surveys are kept outside this repository.
The paper's Table S7 (`docs/manuscript/v0.8/`) is the wider feature list, read 2026-10-10.

## PharmCAT 3.5.1 (commit 5cef39c7, surveyed 2026-12-25)

Turns one person's VCF into star-allele pairs and drug-response statements, and ships CPIC's tables with the program.
We keep the tables in modules instead.

- **Take, in the modules:** CPIC's "either letter" positions and the *38 allele for CYP2C19, and the two forms of
  SLCO1B1 *45 ([#52](https://github.com/dna-seq/just-dna-lite/issues/52)).
- **Take, in the report (small):** a result the module does not list should say the panel is short, since that is the
  usual cause; and the possibilities of an undecided gene in one sentence.
- **Research:** accepting a gene result from another caller, the only way CYP2D6 could be answered (R9).
- **Skip:** naming the best-scoring pair when several fit, naming a pair from one position, reading every absent
  position as the reference by a switch, and copying the tables into this repository.
- **Ours and not theirs:** absent positions read from coverage under measured conditions and marked as inferred, and a
  plain sentence for each kind of undecided result.
