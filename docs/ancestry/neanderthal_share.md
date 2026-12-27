# The Neanderthal share

One number with its error: how much of a genome comes from Neanderthals. Model `neanderthal_share`, code
`just_dna_pipelines/ancestry/neanderthal.py`. Roadmap RM23; built and measured 2026-12-27.

## How it is estimated

The f4 ratio with two Neanderthals (Patterson et al. 2012; Prüfer et al. 2017). At sites where the Altai Neanderthal
differs from the chimpanzee, the sample's lean towards the Neanderthal, beyond that of African reference people, is
divided by the lean of a second Neanderthal (Vindija 33.19). The error is a jackknife over 5 Mb stretches.

**The panel** (`pipelines ancestry build-neanderthal-panel AADR_DIR`) comes from the Allen Ancient DNA Resource v62.0, lifted to
GRCh38 as the ancient mixture's is: 185,779 autosomal sites where Altai and chimpanzee differ, both Neanderthals are
read and at least 50 African alleles are. The Africans are 125 Yoruba people (24 `Yoruba.DG`, 101 `YRI.DG`).

**Reading a file.** A site the file does not list is read as the reference under the repository's restoration rules,
as for the ancient mixture. Where those do not hold (an exome, a chip, a gVCF, a file lifted from GRCh37), and under
90,000 sites read, there is no answer.

## What it was measured on

3,816 present-day people of the AADR read from whole genomes, each given a share from this panel:

| Group | People | Mean share | Spread between people | Error of one person |
|---|---|---|---|---|
| Europeans (CEU, GBR, FIN, IBS, TSI) | 497 | 1.77 % | 0.25 | 0.33 |
| East Asians (CHB, CHS, CDX, JPT, KHV) | 498 | 1.91 % | 0.23 | 0.36 |
| South Asians (PJL, GIH, BEB, STU, ITU) | 483 | 1.62 % | 0.25 | 0.33 |
| West Africans (ESN, GWD, MSL) | 298 | 0.09 % | 0.23 | 0.23 |
| African Americans (ASW) | 55 | 0.40 % | 0.31 | 0.25 |
| Papuans (`Papuan.DG`) | 28 | 2.85 % | 0.22 | 0.39 |
| Ju/'hoan (`Ju_hoan_North.DG`) | 9 | 1.27 % | 0.15 | 0.28 |

- **The spread between people of one group is no larger than one person's own error.** Two Europeans' numbers cannot be
  told apart, and the page must not suggest that they can.
- **The order of the groups is the published one**: East Asians above Europeans, West Africans near zero.
- **Papuans are too high** because they also descend from Denisovans; the Denisovan genome itself scores 24 %.
- **The Ju/'hoan are probably too high.** They are far from the Yoruba reference; the cause was not worked out.

**People whose answer is known.** Two Neanderthals not in the panel score 100.0 % (Chagyrskaya 8) and 99.7 %
(Mezmaiskaya 2). Oase 1, a man of about 40,000 years ago with a recent Neanderthal ancestor, scores 6.0 % (error 0.7; published
6 to 9 %), and four people of Bacho Kiro cave score 2.9 to 4.4 %. Twenty Esan genomes with stretches replaced by
Vindija's gave 0.1, 2.0, 4.9 and 18.8 % for 0, 2, 5 and 20 % put in; the last is low by about a sixteenth.

**The two public genomes**, read from their VCF files: Anton Kulaga 1.8 % (1.1 to 2.5 %), Livia Zaharia 2.1 %
(1.4 to 2.7 %). The two intervals overlap almost wholly.

## Limits

- **The choice of sites moves the number.** On transversions alone people from outside Africa score 0.7 to 1.4 points higher (Europeans about
  2.8 %). The number is comparable only with others of this method.
- The Africans are set to zero and are not quite zero, so every share is slightly low.
- It says nothing about which genes came from Neanderthals, nor about health.
