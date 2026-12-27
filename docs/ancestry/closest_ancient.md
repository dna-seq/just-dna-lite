# Closest ancient individuals: tested, not built

Tested 2026-12-27 for roadmap RM23. The question was whether the app could name the ancient people, or the ancient groups,
that a genome is closest to. **For most Europeans it cannot with this data and these measures**, so the app does not offer it.

## What was tested

213,237 transversion sites on GRCh38 and 6,890 ancient people of the Allen Ancient DNA Resource v62.0, dated before 1500
CE, each with at least 400,000 sites read. The judges were present-day people of known origin from the same resource, and the two
public genomes read from their VCF files. Each ranking was made again on two halves of the genome (alternate 5 Mb
stretches): a real answer comes out alike in both.

| What was ranked | Measure | What came out |
|---|---|---|
| Single ancient people | allele sharing, against Mbuti people or against the ancient average | For most people of European origin the two halves shared 0 to 3 names of their top twenty |
| Groups by country and period, 10 people or more | the average of the second measure | Steadier (4 to 10 shared of the top ten), but it favours hunter-gatherers with little diversity: first for four Finns, four Russians and two of four French people was Mesolithic Denmark or Sweden |
| 154 groups by country and period, 8 people or more | f2 distance corrected for sample size | Table below |
| 175 published groups, 8 people or more | the same | Less steady than by country and period for Europeans |

The f2 distance by country and period:

| People | Top five shared by the two halves | Groups not told from the first (under 2 standard errors) | Most often in the first three |
|---|---|---|---|
| French (15) | 1.9 | 13 | Slovenia, Austria and France, 500 BCE to 500 CE |
| British, GBR (15) | 1.8 | 15 | Slovenia 500 BCE to 500 CE; Denmark 500 to 1500 CE |
| Finnish (15) | 2.9 | 10 | Sweden, Norway and Poland, 500 to 1500 CE |
| Sardinian (15) | 3.3 | 4 | Italy, 2000 to 500 BCE |
| Druze (15) | 3.2 | 6 | Lebanon, 500 BCE to 500 CE |
| Punjabi, PJL (15) | 4.5 | 2 | Pakistan, 500 BCE to 500 CE and 2000 to 500 BCE |
| Japanese (15) | 4.6 | 1 | China, 8000 to 4000 BCE |
| Yoruba (15) | 4.0 | 1 | Kenya, 500 to 1500 CE |

The two public genomes had 12 (Anton Kulaga) and 9 (Livia Zaharia) groups not told from the first.

## Why it is not offered

- **For Europeans the first place is close to chance.** Ten or more groups usually fit equally well, and half of the genome names others than
  the other half does.
- **A steady answer can still be a poor one.** Japanese and Yoruba people get the same groups each time because the
  resource holds few ancient groups near them, and a reader would take "Kenya" for a finding about a Nigerian.
- Druze, Punjabi and Sardinian people get sensible answers, too few origins to offer the page to everyone.

One error was found on the way. Nearly all of these ancient genomes are written with one allele read per site (6 of the 6,890 are not),
and the first f2 run counted two, which favoured large groups. The figures above are after the correction.

## What might work

Long shared stretches of DNA carry more recent kinship than single sites do. Reading them needs imputed ancient genomes
and a phased sample. That was not tried here.
