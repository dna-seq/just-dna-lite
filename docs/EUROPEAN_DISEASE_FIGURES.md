# How common the diseases are in Europe

The app turns a polygenic score into an absolute risk with a figure for how common the disease is. The figures in use
are American. This page holds European ones for 27 of the same 29 diseases, collected on 2027-01-01. **The app does not
use them yet.**

The table as data, with confidence limits where the source gives them and the years and method of each study:
[prevalence/trait_prevalence_europe.csv](prevalence/trait_prevalence_europe.csv). The American table is on
[just-prs issue 22](https://github.com/dna-seq/just-prs/issues/22).

## Why they are not in use

just-prs picks a figure by sex and ancestry and has no column for the country, so European and American rows for one
disease would be mixed by their order. Ancestry cannot stand in for the country: a person of European ancestry may live
in America. The proposal sent to just-prs is a `country` column, a country argument in the lookup, and the American row
when no country is given. The app can then offer a choice of country and show it beside the figure.

## The figures

"Lifetime risk" is the chance of ever getting the disease. "Share of people" is how many have it, or have had it, when
asked or examined. The two are different quantities, so read the column on the American figure before comparing.

| Disease | Who | Europe | Kind | Country | America | Same measure as the American figure? | Source |
|---|---|---|---|---|---|---|---|
| breast carcinoma | women, all ages | 13.2 % | lifetime risk | Germany | 13 % | yes | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| prostate carcinoma | men, all ages | 14.2 % | lifetime risk | Germany | 13.2 % | yes | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| ovarian carcinoma | women, all ages | 1.2 % | lifetime risk | Germany | 1.1 % | yes | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| testicular cancer | men, all ages | 0.7 % | lifetime risk | Germany | 0.4 % | yes | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| melanoma | women, all ages | 2.3 % | lifetime risk | Germany | 2.2 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| melanoma | men, all ages | 2.6 % | lifetime risk | Germany | 2.2 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| colorectal cancer | women, all ages | 4.6 % | lifetime risk | Germany | 3.9 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| colorectal cancer | men, all ages | 5.5 % | lifetime risk | Germany | 3.9 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| colorectal carcinoma | women, all ages | 4.6 % | lifetime risk | Germany | 3.9 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| colorectal carcinoma | men, all ages | 5.5 % | lifetime risk | Germany | 3.9 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| lung carcinoma | women, all ages | 4.4 % | lifetime risk | Germany | 5.2 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| lung carcinoma | men, all ages | 5.9 % | lifetime risk | Germany | 5.2 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| lung cancer | women, all ages | 4.4 % | lifetime risk | Germany | 5.2 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| lung cancer | men, all ages | 5.9 % | lifetime risk | Germany | 5.2 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| urinary bladder carcinoma | women, all ages | 0.9 % | lifetime risk | Germany | 2.1 % (everyone) | no: tumours that have not yet grown inwards are left out, the American figure counts them | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| urinary bladder carcinoma | men, all ages | 2.4 % | lifetime risk | Germany | 2.1 % (everyone) | no: tumours that have not yet grown inwards are left out, the American figure counts them | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| thyroid gland carcinoma | women, all ages | 0.8 % | lifetime risk | Germany | 1.1 % (everyone) | yes, split by sex | [Robert Koch Institute, Cancer in Germany 2021-2023](https://www.krebsdaten.de/Krebs/EN/Content/Publications/Cancer_in_Germany/cancer_chapters_2021_2023/cancer_c00-c97_all_sites.pdf) |
| diabetes mellitus | women, 18+ | 8.2 % | share of people | Germany | 9.44 % (everyone) | nearly: past 12 months, the American figure is ever diagnosed | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| diabetes mellitus | men, 18+ | 9.6 % | share of people | Germany | 9.44 % (everyone) | nearly: past 12 months, the American figure is ever diagnosed | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| coronary artery disorder | women, 18+ | 5.1 % | share of people | Germany | 4.9 % (everyone) | no: past 12 months, the American figure is ever diagnosed | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| coronary artery disorder | men, 18+ | 6.6 % | share of people | Germany | 4.9 % (everyone) | no: past 12 months, the American figure is ever diagnosed | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| stroke disorder | women, 18+ | 2.1 % | share of people | Germany | 2.9 % (everyone) | no: past 12 months, the American figure is ever had a stroke | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| stroke disorder | men, 18+ | 2.3 % | share of people | Germany | 2.9 % (everyone) | no: past 12 months, the American figure is ever had a stroke | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| asthma | women, 18+ | 9.1 % | share of people | Germany | 8.5 % (everyone) | nearly: past 12 months by own report, the American figure is current asthma | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| asthma | men, 18+ | 7 % | share of people | Germany | 8.5 % (everyone) | nearly: past 12 months by own report, the American figure is current asthma | [GEDA 2019/2020-EHIS, Robert Koch Institute, 2021](https://pmc.ncbi.nlm.nih.gov/articles/PMC8734117/) |
| myocardial infarction | women, 40-79 | 2.5 % | share of people | Germany | 4.5 % (everyone) | no: ages 40 to 79, the American figure is all adults | [Gößwald et al. 2013, PMID 23703482](https://pubmed.ncbi.nlm.nih.gov/23703482/) |
| myocardial infarction | men, 40-79 | 7 % | share of people | Germany | 4.5 % (everyone) | no: ages 40 to 79, the American figure is all adults | [Gößwald et al. 2013, PMID 23703482](https://pubmed.ncbi.nlm.nih.gov/23703482/) |
| type 2 diabetes mellitus | women, all ages | 21 % | lifetime risk | Denmark | 8.6 % (everyone) | no: lifetime risk, the American figure is the share who have it now | [Carstensen et al. 2021, PMID 33653710](https://pubmed.ncbi.nlm.nih.gov/33653710/) |
| type 2 diabetes mellitus | men, all ages | 26 % | lifetime risk | Denmark | 8.6 % (everyone) | no: lifetime risk, the American figure is the share who have it now | [Carstensen et al. 2021, PMID 33653710](https://pubmed.ncbi.nlm.nih.gov/33653710/) |
| type 1 diabetes mellitus | women, all ages | 1 % | lifetime risk | Denmark | 0.55 % (everyone) | no: lifetime risk, the American figure is the share who have it now | [Carstensen et al. 2021, PMID 33653710](https://pubmed.ncbi.nlm.nih.gov/33653710/) |
| type 1 diabetes mellitus | men, all ages | 1.2 % | lifetime risk | Denmark | 0.55 % (everyone) | no: lifetime risk, the American figure is the share who have it now | [Carstensen et al. 2021, PMID 33653710](https://pubmed.ncbi.nlm.nih.gov/33653710/) |
| atrial fibrillation | everyone, 45+ | 30.9 % | lifetime risk | Denmark | 30.9 % | the same row: already European | [Vinter et al. 2024 BMJ, PMID 38631726](https://pubmed.ncbi.nlm.nih.gov/38631726/) |
| hypertensive disorder | everyone, 18-79 | 32 % | share of people | Germany | 47.7 % | no: 140/90 and up, the American figure starts at 130/80 | [Neuhauser et al. 2015, PMID 25273858](https://pubmed.ncbi.nlm.nih.gov/25273858/) |
| gout | everyone, 20+ | 1.8 % | share of people | Sweden | 3.9 % | no: diagnoses in registers, the American figure is self-reported | [Dehlin et al. 2016, PMID 27412614](https://pubmed.ncbi.nlm.nih.gov/27412614/) |
| rheumatoid arthritis | everyone, 18+ | 0.95 % | share of people | Germany | 0.5 % | no: another case definition, and the American figure is commercially insured people only | [Hense et al. 2016, PMID 27120440](https://pubmed.ncbi.nlm.nih.gov/27120440/) |
| psoriasis | everyone, all ages | 2.51 % | share of people | Germany | 3 % | no: diagnosed within a year, the American figure is ever diagnosed | [Hagenström et al. 2024, PMID 38128108](https://pubmed.ncbi.nlm.nih.gov/38128108/) |
| major depressive disorder | everyone, 18-75 | 24.9 % | share of people | Netherlands | 20.6 % | yes, ages 18 to 75 | [ten Have et al. 2023, PMID 37159351](https://pubmed.ncbi.nlm.nih.gov/37159351/) |
| chronic kidney disease | everyone, 18-79 | 12.7 % | share of people | Germany | 14 % | no: corrected to lasting cases, the American figure is not; ages 18 to 79 | [Girndt et al. 2016, PMID 26931624](https://pubmed.ncbi.nlm.nih.gov/26931624/) |
| inflammatory bowel disease | everyone, all ages | 0.744 % | share of people | Germany | 0.721 % | nearly: people in active treatment at one regional insurer, the American figure is diagnosed people with four years of cover | [Hein et al. 2014, PMID 25259808](https://pubmed.ncbi.nlm.nih.gov/25259808/) |
| Alzheimer disease | everyone, 65+ | 4.4 % | share of people | Europe | 11 % | no: studies of the 1990s, the American figure is a 2026 estimate | [Lobo et al. 2000, PMID 10854354](https://pubmed.ncbi.nlm.nih.gov/10854354/) |

## How they were collected

- **Cancers:** the Robert Koch Institute prints most lifetime risks only as bars (figure 3.0.3 of
  *Cancer in Germany 2021-2023*). The bars were measured in the PDF, good to about 0.1 points. The measurement gives
  14.22 % for prostate cancer, where the report prints 14.2 %.
- **Check:** a second agent opened the sources of a first draft of 41 rows. Every printed number matched its source. It found
  7 rows with a wrong note or wording and 1 it could not settle. These were corrected or removed. The corrected table
  was not checked a second time.
- **Checked by just-prs against the sources, 2 January 2027** ([its issue](https://github.com/dna-seq/just-prs/issues/22)): no value was wrong. On its word the asthma rows moved to the newer survey (2019/2020), the heart attack rows gained their ranges, the bowel disease row reads "nearly", and the diabetes rows say that diabetes in pregnancy is left out. The two figures it could not confirm were then read in the papers (the lead, same day): depression 24.9 % is the paper's own figure for major depressive disorder at some time in life ([its table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC10168151/): men 19.2 %, women 30.5 %, all 24.9 %), and the erratum to the rheumatoid arthritis paper ([PMID 27752758](https://link.springer.com/article/10.1007/s00393-016-0191-2)) corrects the letters and colours of three figures and no number, so 0.95 % stands.
- **Read only as abstracts:** hypertensive disorder, rheumatoid arthritis, psoriasis, inflammatory bowel disease and
  Alzheimer disease. The rheumatoid arthritis paper's erratum (PMID 27752758) was read later; see the check above.
- **Left out:** heart failure, because the paper is closed and its age range is unknown, and hypothyroidism, because the
  pooled figure contradicts another in the same paper.
- **Added after the check:** Alzheimer disease, from studies of the 1990s.
