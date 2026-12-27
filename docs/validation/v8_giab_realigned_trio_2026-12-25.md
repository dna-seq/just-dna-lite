# V8 results against self-reported traits: Genome in a Bottle HG002 to HG007

6 people in the cohort, 3 with a file; 5 traits. Self-reported answers; small numbers; simple traits only. Cohorts are reported apart and never pooled.

- Survey: Six Genome in a Bottle people are Harvard Personal Genome Project participants; their answers are rows of that project's survey.
- Files: Either Genome in a Bottle's GRCh38 benchmark VCFs (v4.2.1: the variants of the confident regions of chromosomes 1 to 22 only, not a full call set, so a position outside those regions is absent without being reference) or a new call set on GRCh38 from the reads. The two are never pooled.
- Terms: terms not yet checked

## How many got a result, and how many of those matched

| trait | usable answers in the survey | people answered | got a result | read: agree / n | Wilson 95% | inferred: agree / n | not assessed |
|---|---|---|---|---|---|---|---|
| lactase_persistence | 4 | 3 | 3 | 1 / 1 | 0.206 to 1.000 | 0 / 2 | 3 |
| abo_o_blood_group | 6 | 3 | 3 | 1 / 1 | 0.206 to 1.000 | 1 / 2 | 3 |
| eye_colour_blue_brown | 0 | 0 | 0 | 0 / 0 | n/a | 0 / 0 | 6 |
| red_hair | 0 | 0 | 0 | 0 / 0 | n/a | 0 / 0 | 6 |
| sex | 1 | 0 | 0 | 0 / 0 | n/a | 0 / 0 | 6 |

*usable answers in the survey*: people whose answer is one of the compared categories, whether or not their file is here. *people answered*: those of them with a file. *got a result*: those of them the run gave a result that decides the trait, read from the file or inferred. The agreement is over results read from the file; inferred ones are counted apart. Never quote the agreement without the two columns before it.

## Sensitivity analysis: absent positions read as reference

Not what the app does. A position the file has no record at (no call, and no call the quality filter dropped) is read here as homozygous reference, to show what the comparison would be if these files' absent positions were reference calls.

| trait | people answered | compared | added by the assumption | agree / n | Wilson 95% |
|---|---|---|---|---|---|
| lactase_persistence | 3 | 3 | 0 | 1 / 3 | 0.061 to 0.792 |
| abo_o_blood_group | 3 | 3 | 0 | 2 / 3 | 0.208 to 0.939 |
| eye_colour_blue_brown | 0 | 0 | 0 | 0 / 0 | n/a |
| red_hair | 0 | 0 | 0 | 0 / 0 | n/a |
| sex | 0 | 0 | 0 | 0 / 0 | n/a |

## Why a person has no result

- **lactase_persistence**: no file on disk: 1; no survey answer: 2
- **abo_o_blood_group**: no file on disk: 3
- **eye_colour_blue_brown**: no survey answer: 6
- **red_hair**: no survey answer: 6
- **sex**: no file on disk: 1; no survey answer: 5

## Every disagreement

| trait | participant | survey answer | genotype | read or inferred | the report's text |
|---|---|---|---|---|---|
| lactase_persistence | not written | 0 | G/G | inferred | Lactase: 0 A (58% tested intolerant) / You carry no copy of the A version (written T on the gene's own strand), the European variant that keeps the lactase enzyme working into adulthood. Most adults in the world, and people with this result, make less lactase after childhood. In 603 people tested in |
| lactase_persistence | not written | 0 | G/G | inferred | Lactase: 0 A (58% tested intolerant) / You carry no copy of the A version (written T on the gene's own strand), the European variant that keeps the lactase enzyme working into adulthood. Most adults in the world, and people with this result, make less lactase after childhood. In 603 people tested in |
| abo_o_blood_group | not written | B+ | T/T | inferred | Blood clots: 0 TC copies / At this spot in the ABO gene you carry two copies of the T version. In a study of 349,038 UK Biobank participants (14,723 who had had a clot in the veins), each copy of the TC version went with 1.31 times the odds of a clot (odds ratio 1.31 per copy, P = 6.94 × 10−106), an |

## What is compared

### lactase_persistence: Lactase persistence (rs4988235) against self-reported lactose intolerance

Rule: Exact category. One or two copies of the persistence allele (A on the forward strand, -13910*T) is compared with not reporting lactose intolerance; no copy (G/G) with reporting it.

Limits: The survey lists conditions a participant ticked; 0 means the list was answered and this one was not ticked, which is not a statement of tolerance. Most G/G adults make less lactase and never call it a condition, and intolerance has causes other than this variant (the module's own figures: 58% of G/G and 5 to 7% of carriers tested intolerant), so disagreement is expected in both directions. The variant explains persistence in people of European descent; other persistence alleles are separate positions.

### abo_o_blood_group: ABO blood group O against non-O (rs8176719) against self-reported blood type

Rule: A stated collapse: A, B and AB are read as non-O, and the rhesus sign is ignored. No copy of the inserted base (T/T, the reference genome's own spelling, which is the common O deletion) is compared with group O; one or two copies with a group other than O.

Limits: The production modules read this position for clotting risk, not for blood group: no module calls A, B or AB, so only O against non-O can be compared. An O allele of another kind (O03 and rarer ones, which carry the inserted base and lose function elsewhere) reads as non-O here. O/O is the reference genotype, so a variant-only file lists nothing there.

### eye_colour_blue_brown: Blue against brown eyes (HERC2 rs1129038) against self-reported eye colour

Rule: Exact category on the two ends only. Two copies of the T version (which travels with rs12913832 G) are compared with blue or grey eyes, no copy with brown. One copy does not decide the colour and is not assessed, and so is an answer that names green, hazel or amber, or colours of both ends.

Limits: One position of a trait that prediction models read from six or more; no production module carries an eye-colour model yet, so the module's single HERC2 row is what a report shows. Self-described colour; brown-eyed people of non-European ancestry are C/C almost without exception, which makes agreement easy there.

### red_hair: Red hair (two strong MC1R variants) against self-reported hair colour

Rule: Two or more copies in total of the four strong ("R") MC1R variants the module carries (D84E, R151C, R160W, R142H), at one position or two, are compared with red hair; fewer, with every one of the four positions read, with blond, brown or black hair. Grey and white hair is no answer about natural colour.

Limits: The module has no row for D294H (rs1805009), a fifth strong variant, so a red-haired carrier of it reads as not red. Two strong variants give red hair in most carriers, not all. "Not red" needs all four positions read, and all four are reference genotypes in most people, which a variant-only file does not list.

### sex: Sex from the share of heterozygous chrX calls against self-reported sex

Rule: Exact category. The app shows the heterozygous share of a file's chrX calls as a sex check and names no sex itself; here a share under 0.25 is read as male, over 0.40 as female, and between them as undecided.

Limits: The Harvard survey's sex at birth as answered (its separate gender question is not used); the UK listing and the Austrian page state one sex. The thresholds are this check's, not the app's. A caller that writes a man's single chrX as heterozygous in the pseudoautosomal and duplicated stretches raises the share. The two thresholds were first committed after the first cohort (Harvard's 43) had been run, so they were not fixed blind to it and the band between them is not a prediction. On that cohort 15 of 31 people fall in the band and are not compared: 14 reported men at 0.256 to 0.369 and one reported woman at 0.258. Under any single cut at 0.26 or above that woman would be the one disagreement (and a cut that low would misread men up to 0.369). "15 of 15" is the agreement outside the band and nothing more.

## Not testable with these modules

- **abo_a_b_ab**: No production module calls the ABO group (the phenotype caller's ABO pilot is not a published module), so A, B and AB cannot be told apart; only O against non-O is compared, from the clotting module's rs8176719.
- **rhesus**: No production module reads RHD, whose common negative type is a whole-gene deletion a small-variant file does not show.
- **eye_colour_model**: No production module carries a prediction model (format 0.12 model_terms), so no IrisPlex-style outcome exists to compare; the single HERC2 row is compared instead.
- **earwax_type**: superhuman carries rs17822931 with a body-odour conclusion and no trait label, and the survey has no earwax question.
- **hair_colour_other_than_red**: Blond, brown and black are polygenic in the module (hundreds of small effects, never added up); no single result to compare.
- **handedness**: Polygenic with tiny effects; no module states a handedness result for a person (the UK survey asks it).
- **height**: No module reports height; a polygenic score is a rank within a reference panel, not a height (the Harvard and UK surveys ask it).
- **colour_blindness**: Caused mostly by rearrangements of the OPN1LW/OPN1MW gene array on chrX, which a small-variant VCF does not show; no module reads it.
- **diseases**: Left out on purpose: the survey's condition list (clots, cancers, hemochromatosis, Gilbert syndrome and the rest) is about diseases with incomplete penetrance, and a risk result has no one answer to match.

## The files

| build read | lifted from | an absent position means | caller | files |
|---|---|---|---|---|
| GRCh38 | not lifted | weak_reference | DeepVariant | 3 |
