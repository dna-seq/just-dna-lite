# Ancestry models

Six models read a sample's ancestry (roadmap RM23). Each reads the sample's normalized parquet, never the raw
VCF, and each answers either with a result or with the reason it has none. They run from the command line
(`pipelines ancestry`), through the HTTP API (a job of kind `ancestry`) and from Python
(`just_dna_pipelines.ancestry.run_models`). The report shows the answers already computed for a sample in a tab of
its own (`annotation/ancestry_report.py`), with the people side by side in a report for several; it computes none.

All six are for human samples on GRCh38. A sample of another species, or on a build the app does not analyse,
gets no result and is told why.

| Model | What it gives | Reference | Needs on this machine |
|---|---|---|---|
| `superpopulation` | One of five continental groups | 1000 Genomes; HGDP + 1000 Genomes | the panels just-prs fetches itself |
| `european_population` | For a European genome, probabilities over 11 European reference groups, or a refusal | 656 Europeans of HGDP + 1000 Genomes and 96 public Ukrainian genomes | `european_population.npz` (3.5 MB) |
| `fine_population` | Probabilities over 68 reference populations | HGDP + 1000 Genomes, 3,330 people | `fine_population.npz` (0.4 MB), and the `hgdp_1kg` panel just-prs fetches (18 MB) |
| `gnomad_mixture` | Shares of eight of gnomAD's groups | gnomAD v4.1 allele frequencies | `gnomad_aims.parquet` (9.1 MB) |
| `ancient_mixture` | Shares of three ancient source populations of Europe, or a refusal | AADR v62.0, 366 ancient people | `ancient_panel.parquet` (1.4 MB) |
| `neanderthal_share` | One number with its error: how much of the genome comes from Neanderthals | AADR v62.0: two Neanderthals, the chimpanzee and 125 Yoruba people | `neanderthal_panel.parquet` (1.1 MB) |

## What each answer means, and what it does not

### `superpopulation`: the continental group

This is the call the reports already use (`sample_ancestry.py`, just-prs's `infer_sample_ancestry`): the genome is
placed among the people of two reference panels and gets the continental group of its nearest neighbours, with a
confidence. The model here is that same call, read from the same `sample_ancestry.json`, so the tab can show it
beside the others. Under a confidence of 0.8 the reports do not use it, and the result says so.

It says which reference people the genome resembles. It has five groups and nothing between them.

### `fine_population`: the nearest reference populations

The genome is read at the 51,802 sites of the HGDP + 1000 Genomes panel, placed on the panel's first 30 principal
axes, and given a probability for each population from a vote of its 20 nearest reference people, a nearer person
counting more. A result lists the populations from the most probable down (those under 0.5 % are left out), the
broad group, the distance to the nearest population's centre and whether the genome is close to the panel.

What it does not mean:

- **It can only name populations that are in the panel.** Most of the world's are not: there are no Poles,
  Ukrainians, Romanians, Greeks, Turks, Ethiopians or Koreans in it. A person from such a population is given
  the nearest panel populations. The probabilities then say which of those is nearest, not how likely the person
  is to belong to it.
- **"Not close to any population in the panel"** (`close_to_panel: false`) is said when the genome lies further
  than 7.68 whitened units from every population's centre. That is the 95th percentile of the same distance for
  the panel's own people, each projected from their own genotypes onto a PCA built without them (median 4.16,
  99th percentile 10.85). So 5 % of people whose population *is* in the panel are flagged as well (1 % of
  Europeans), and a genome can be flagged because its file was made differently from the panel's, not only because
  its population is missing. Both public genomes (a Ukrainian and a Romanian) are flagged, at 9.3 and 8.6.
- **It is not a mixture.** A person with parents from two panel populations is not reported as half and half.
- CEU (Utah residents of north-western European ancestry) and GBR (British) cannot be told apart at these sites
  and are one label, `CEU_GBR`. HGDP and 1000 Genomes sampled four populations twice (Yoruba, Japanese, Tuscan,
  Dai); a classifier tells the two projects apart instead of the people, so each pair is one label.

**Sites the file does not show are left out of the placement, never set to the panel's average.** Averages pull a
genome towards the centre of the panel, where it is called something else. Below 40 % of the sites read, no
placement is made. Nor is one made when fewer than 10 % of the sites read match the reference: such a file shows only
where the person differs from it (one record with `<*>` makes the absent sites unknown while the rest are variants
alone; issue 72), and those sites alone can point to a wrong population.

How a file's absent sites are read: as just-prs reads them for its own call. In a variant-only file that lists
at least 40 % of the panel's sites, a site with no record is the reference genotype; in any other file it is
unknown and left out. This is the reading the accuracy below was measured with on the two public genomes; it is
not the restoration rule the mixture uses.

### `european_population`: the nearest European reference group

**The default population model for a genome whose continental group is European** (the maintainer's decision D14,
`docs/DECISIONS.md`); `fine_population` stays as it is, the population model for every other genome and a second
view for Europeans. How it was built and measured: [docs/ancestry/european_population.md](ancestry/european_population.md).

The genome is compared with 11 European reference groups at 185,292 positions chosen to be nearly independent of
one another. For each group the model works out how likely the genome's genotypes are under that group's allele
frequencies (a small group's frequencies pulled toward the average of all groups, with a prior worth 60 alleles),
adds the log-likelihoods over the positions read, divides by one temperature (158.5) and turns the result into a
probability per group. The temperature is there because people of one group are not independent draws from one
set of frequencies; without it every answer reads as certain.

The groups are north-western European (210 reference people: British, and Utah residents of north-western
European ancestry), Finnish (98), Spanish (107), Tuscan (111), French (27), Russian (25, from northern Russia),
Basque (22), Sardinian (26), Orcadian (15), Adygei (15) and **Eastern European (Ukrainian reference)**, learned
from 96 unrelated people of the public Ukrainian genomes (GigaDB dataset 100835).

**Every result says, in sight, who else gets that answer** (`reading`, never folded; the independent review of
2026-12-26: a Tuscan lead with no sentence read as "Italian" for a Greek or a Moldavian). The reading is up to
three sentences (`models.european_reading`):

1. the leading group's own (`models.EUROPEAN_GROUP_READINGS`, one per group, from the table "Who else is placed
   where" below). The Eastern European one: "Closest to our Eastern European reference, 96 people from Ukraine.
   People with roots in neighbouring countries get the same answer (every Belarusian, Lithuanian, Latvian, Czech
   and Croatian tested, and nearly every Russian and Slovak), and so did 7 of 13 Germans read from few positions;
   this reading cannot tell them apart." It no longer names Poland: that rested on one genome. The Tuscan one says
   that northern Italians, Greeks, Albanians, Moldavians and the Gagauz are placed there too and that
   south-eastern Europe has no reference group of its own;
2. for a lead under 0.7, that the placement is weak, with the measured figure;
3. always: "The model names the single nearest reference group and does not report a mixture: a person with
   parents from two groups gets one of them, or a group between the two." (`models.SINGLE_GROUP_READING`).

**`confidence_words`** is `weak`, `fair` or `strong` by the leading probability, and `confidence_reading` the
sentence behind it. Measured on the 752 reference people held out in five folds (`models.EUROPEAN_CONFIDENCE`):

| Leading probability | Words | Leads | Placed in their own group |
|---|---|---|---|
| under 0.7 | weak | 51 | 21 (41 %); under 0.5: 5 of 14, from 0.5 to 0.7: 16 of 37 |
| 0.7 to 0.9 | fair | 151 | 134 (89 %) |
| 0.9 and over | strong | 550 | 535 (97 %) |

The eastern group's id is `eastern_european`, its name "Eastern European (Ukrainian reference)", its short name
"Eastern European". It has no place on a map, and **a page draws no dot for any group of this model**: a dot in
Tuscany for a Greek, or in Ukraine for a Belarusian, reads as an origin.

**It answers only behind five gates**, each a `not_assessed` with its reason (`compute.run_european_population`):

1. **The continental call is European, with the confidence the app requires** (`compute.continental_gate`): the
   sample's current `superpopulation` answer names EUR at 0.8 or more. All 11 classes are European, so without
   the gate a person from anywhere would be told one of them with a probability. A run computes the continental
   call first (the registry's `requires`); another group, a call under 0.8 and no call each say so. A refused
   record's `result` is `{gate}` only (nothing where no call is stored), as it is for the gates below.
2. **The gnomAD mixture reads the genome as European** (`compute.european_gate`, the ancient mixture's own gate:
   one function for both models, each giving its own reason): the sample's current `gnomad_mixture` answer, read
   with absent positions restored, gives gnomAD's African, Admixed American, East Asian and South Asian groups at
   most 13 % together and its Middle Eastern group at most 30 %. The continental call has five groups and no
   Middle Eastern one (just-prs leaves the Middle Eastern reference people out), so a Levantine person's nearest
   neighbours there are Europeans: the independent review scored the panel's 120 Druze, Palestinian and Bedouin
   people with the first gate alone and 119 led "Tuscan" at 0.96 to 1.00. A child of a European and a
   non-European parent can pass the continental call too. A run computes the mixture first (`requires`); without
   a current mixture answer the reason names the model to run. What the gate refuses and what it costs is in
   "The gate by the gnomAD mixture, measured for the European model" below: it refuses every Levantine person
   and every simulated child of a non-European parent tried, and also all 15 of the model's own Adygei reference
   people, one of 107 Spanish ones, all 16 Komi and 3 of 7 Greeks from Macedonia.
3. **The file is a whole genome on GRCh38 whose absent positions can be read as reference**: restoration's own
   verdict, the one the two mixtures ask (`european.read_sample` calls `mixture.read_sample`; there is no second
   copy of the rules). A genotyping-chip file, an exome, a file lifted from GRCh37, a gVCF, a file whose build
   nothing names and one normalized before the facet record existed are refused with restoration's reason quoted.
   **There is no fallback to the listed positions**: the positions a variant-only file lists are the ones where
   the genome differs from the reference, so a score from those alone favours whichever group carries the
   alternate allele more often. Read that way, the two public genomes' leading probabilities fall from 0.98 to
   0.79 and from 0.69 to 0.47, and the second one's runner-up changes from Eastern European to Adygei.
4. **The map of hard-to-read regions was applied.** The model leaves the positions inside such regions out (as
   the mixtures do); when the map cannot be loaded, what the model answers with them left in was not measured, so
   it gives no answer and says to run again online. (The mixtures answer without the map and say so in `note`.)
5. **At least 75 % of the model's positions are read** (`european.MIN_SITE_SHARE`; 138,969 of 185,292). A whole
   genome reads 95 to 96 %. The floor is measured, on the two public genomes, by taking positions away at random
   (ten draws each; the probability of the group that leads the full reading):

   | Positions read | Leading 0.98 (Eastern European) | Leading 0.69 (Tuscan) | Leading label |
   |---|---|---|---|
   | 95 % (the whole file) | 0.980 | 0.687 | |
   | 86 % | 0.962 to 0.970 | 0.590 to 0.660 | held in every draw |
   | 76 % | 0.937 to 0.948 | 0.525 to 0.600 | held |
   | 67 % | 0.889 to 0.922 | 0.417 to 0.549 | held |
   | 57 % | 0.828 to 0.882 | 0.373 to 0.488 | held |
   | 38 % | 0.601 to 0.672 | 0.260 to 0.369 | held |

   The app's own texts quote these rounded: with 76 % read, 0.94 to 0.95 and 0.53 to 0.60; with 57 % (two fifths
   missing), 0.83 to 0.88 and 0.37 to 0.49.

   The label is robust; the number is not. The one temperature was fitted on full readings and does not scale
   with the positions read, so fewer positions flatten the probabilities steadily; there is no cliff. The floor is
   the lowest share tried at which a leading probability over one half stayed over one half in every draw. On the
   752 reference people held out, with 20, 40 and 60 % of the positions removed, accuracy stayed at 0.92 and the
   Eastern European probability changed by 0.012, 0.036 and 0.081 on average (0.19, 0.27 and 0.53 at most).
   **Between the floor and 90 % read the answer is given with a `note`** saying that its probabilities are
   flatter than a full reading gives (`european.FULL_READING_SHARE`).

A position inside a hard-to-read region is left out whatever the file shows there, as in the mixtures
(`mixture.likelihood_inputs` under `restore`). The research run kept the positions a file lists there; on the two
public genomes the difference is in "The two public genomes" below.

What it does not mean:

- **A probability says how sure the model is among its 11 groups**, not what share of the genome comes from
  where, and not how likely the person is to be from that country.
- **French and Orcadian people are mostly placed in the north-western European group** (0 of 27 and 4 of 15 named
  correctly when held out), and the Russian reference people, a northern sample, mostly in the Eastern European
  one (22 of 25).
- **It names one group, never a mixture.** A child of two European groups gets one of them or a group between
  (the gate table below has what simulated children got); every reading says so.
- People from European populations far from every reference group get the nearest one; the model has no "not
  close to any group" mark. The readings say which peoples are known to land in each group.

**A stored answer does not outlive what it read.** A record keeps `read_from`: the continental call's and the
mixture's records as digests (`results.record_digest`). When either is stored anew with another answer, the
European record is `stale` with `stale_reason: "inputs"`, and the next run computes it again (`inputs_current`;
before, a European answer stayed "computed" after the continental call had changed to another group).

**It is the default only where this machine can run it.** `default_population_model` is `european_population`
for a confidently European genome when the model's file is installed, or published so that a run downloads it;
otherwise `fine_population`, and `default_population_reason` says what is missing. The file is not published yet
(`published=None`), so on a machine without it the default stays the nearest reference populations.

### `gnomad_mixture`: a mixture over gnomAD's groups

The genome is fitted as a mixture of eight of gnomAD v4.1's genetic-ancestry groups (African and African American,
Admixed American, Ashkenazi Jewish, East Asian, Finnish, Middle Eastern, non-Finnish European, South Asian), from
the allele frequency gnomAD publishes for each group at 250,292 markers. A result lists the groups by share.

**A share is "like gnomAD's group X", never evidence of that ancestry: gnomAD has eight coarse groups, and a
person from a population it lacks is fitted as a mixture of the nearest ones.** That is every result's `reading`
(`models.MIXTURE_READING`, with what a share measures in front), the model's first caveat, and in every group's
name ("like gnomAD's Finnish group"). It has to stand in sight wherever shares are shown, with its reason: a
Romanian reader who sees an Ashkenazi share needs the why beside it, not in a fold. The model's `headline` says the
same in fewer words and does not replace it.

**The continental view, `coarse_shares`.** gnomAD's only European groups are non-Finnish European, Finnish and
Ashkenazi Jewish, so a European from a population it lacks is spread over the three, and the split reads as
nonsense (24 % Ashkenazi for one public genome, 16 % Finnish for the other). Beside `shares`, a result gives the
same fit with those three added into one European entry and every other group as its own:
`coarse_shares: [{id, name, short_name, share, low, high, members}]`, largest first. Which groups are added is
read from the registry (`Group.region`: `EUR` for the three, none for the others), not from a second list. An
entry's `share` is the sum of its members'. Its interval is taken from the bootstrap draws summed per draw, never
from the members' interval ends added: within Europe a draw that gives one group more gives another less, so the
sum moves far less than its parts. The two public genomes: European 0.972 and 0.912. A result stored before
2026-12-25 has no `coarse_shares` and is served without it.

**The sum has one source.** The HTML report shows the European row from `coarse_shares`, share and range
(`ancestry_report.merged_shares`), with the three groups folded under "How the European share was fitted". It adds
the three up by itself, without a range, only for a result stored before the field existed, and takes which groups
are European from the same registry field. The new UI does the same (`AncestryTab.tsx`, `mergedShares`): the
entry of `coarse_shares` with several `members` gives the row's share and range and names the rows of the fold,
and it sums by itself only when the field is absent.

The reasons a share is no more than "like the group":

- gnomAD has eight coarse groups and no finer ones. Ukrainians and Romanians are both inside its non-Finnish
  European group.
- A person from a population gnomAD lacks is fitted as a mixture of the nearest groups. gnomAD has no eastern or
  south-eastern European group: the Romanian public genome is fitted as 63 % non-Finnish European, 24 % Ashkenazi
  Jewish, 9 % Middle Eastern and 5 % Finnish, and the Ukrainian one as 79 % non-Finnish European and 16 %
  Finnish (the model's version 3; before it left out the markers in hard-to-read regions the two read 62 and
  78 %, and the Finnish share of the second 17 %). Neither is evidence of Ashkenazi, Middle Eastern or Finnish ancestry. Whether such shares are the
  rule for those regions has not been tested.
- gnomAD's Admixed American group is itself a mixture; a share of it is not an Indigenous American share.

How a file's absent markers are read: by the repository's own restoration rules
(`annotation.restoration`), as the annotation engine reads an absent position. On a whole-genome, variant-only file
whose facet record allows it, an absent marker is the reference genotype when the quality filter dropped no record
there, the position is outside the hard-to-read regions and a passing call lies within 10 kb; any other absent
marker is left out. Where restoration is refused for the file (no facet record, an exome, a gVCF, a file lifted
from GRCh37), only the markers the file lists are read, through a likelihood that allows for having seen carriers
only; the result's `absent_read_as` is then `truncated` and its `note` says why. Under 5,000 markers read, no
mixture is given (a floor that was chosen, not measured).

**A marker inside a hard-to-read region is left out whatever the file shows there** (model version 3, after an
independent review on 2026-12-24). An absent marker there is never read as reference, so keeping the ones the file
lists would keep the people who carry the allele and drop those who do not, and a marker that is missing or not
according to the genotype biases the shares. About 3,300 of 250,292 markers are left out for this on each public
genome (`markers.left_out_in_hard_regions`); the largest share moved by 0.8 and 0.9 points (see "The two public
genomes"). The map of those regions (GIAB's low-mappability and segmental-duplication mask) is fetched once; when
it cannot be loaded, restoration runs without it, absent markers inside such regions are read as reference, and
the result says so: `markers.hard_region_mask` is `false` and `note` gives the reason. It is `true` when the map
was used and `null` when nothing was restored. The same rule and the same two fields hold for `ancient_mixture`.

Intervals are optional (`intervals: true`, `--intervals`): a block bootstrap over 5 Mb stretches, 100 draws, 8 to
17 minutes a genome. They are about 10 points wide for a large share.

### `ancient_mixture`: three ancient sources of European ancestry

The genome is compared with ancient people whose DNA has been read, and fitted as a mixture of three groups of
them: Western hunter-gatherers (84 people, 8885 to 4762 BCE), early farmers (230 people of north-west Anatolia and
the first farming cultures of central Europe and the Balkans, 6366 to 4922 BCE) and Steppe herders (52 people,
Yamnaya, Afanasievo and Poltavka, 3155 to 2350 BCE), all from the Allen Ancient DNA Resource v62.0. The panel
holds each group's allele counts at 166,087 sites. How it was built and measured:
[docs/ancestry/ancient_mixture.md](ancestry/ancient_mixture.md).

What a result says, in words for a reader: "Compared with ancient people whose DNA has been read, your genome
resembles a mixture of about 16 % Western hunter-gatherers, 40 % early farmers and 44 % Steppe herders. The
method's own uncertainty is about 3 points; other published methods give shares that differ by 5 to 10 points, so
read these as rough proportions. They describe populations of 5,000 to 9,000 years ago, not your recent family,
and nearly every European has all three."

What it does not mean (the entry's `caveats`, to be shown with every result):

- **The shares describe populations of 5,000 to 9,000 years ago, not recent family.** Nearly every European has
  all three, so a share says nothing about a country, a people or a family.
- **The interval is the method's own error, about 3 points, not the model's.** Against published values for 21
  present-day populations (Haak et al. 2015) the shares differ by 5 to 8 points on average and up to 20 for single
  populations; the hunter-gatherer share is the weakest. Two people's shares should not be compared more finely
  than about 5 points. **Both of these are in every result's `reading`** (`models.ANCIENT_READING`), which a
  page shows beside the shares and never folds: the interval alone would read as the whole uncertainty.
- **It is for European ancestry only.** Two checks stand before an answer: the European gate, then `fit`.
- It is a research result, not a measurement.

**The European gate** (`compute.european_gate`, model version 2). The model's own distance assumes a person's two
alleles at a site come from one population. For a child of parents from two populations its heterozygosity term
takes the parents' difference off, so such a child scores lower than a European does: an independent review
(2026-12-25) found children of a British and a Han, Esan, Gujarati, Karitiana or Bedouin parent at 0.001 to 0.003,
`inside`, served three shares with two-point intervals. The fix is a second, independent check and not a tuned
distance: the ancient mixture answers only when the sample's current `gnomad_mixture` answer, read with absent
positions restored, gives gnomAD's African, Admixed American, East Asian and South Asian groups at most 13 %
together and its Middle Eastern group at most 30 %. Without such an answer it is `not_assessed` and says to run
`gnomad_mixture` first; a run does that by itself (the registry's `requires`), so asking for the ancient mixture
alone computes, or reuses, the gnomAD mixture before it, and an ancient answer is computed again whenever the
gnomAD answer it read was. A refused genome's `result` is `{gate}` only: no shares and no fit.

Measured (`scripts/ancestry/european_gate_measure.py`, 912 present-day people of the AADR read from whole
genomes; children simulated by drawing one allele from each parent at every site, a grandchild from such a child
and another European, six per other group; the gnomAD fit there on the 43,835 markers the 1240K set shares with
the marker table, a sixth of what a genome reads):

| Who | Kept | Refused |
|---|---|---|
| 254 Europeans of 11 groups | 254 | 0 |
| 120 children of two Europeans of different groups | 120 | 0 |
| Children of a European and an African, East Asian, South Asian, Siberian, Oceanian or Indigenous American person (21 groups) | 0 | 126 of 126 |
| Their grandchildren (one such grandparent) | 0 | 126 of 126 |
| Children and grandchildren with an African Caribbean or African American parent or grandparent | 0 | 24 of 24 |
| Children of a European and a Puerto Rican, Colombian or Mexican | 0 | 18 of 18 |
| Their grandchildren | 3 | 15 of 18 |
| Children of a European and a Bedouin, Druze or Adygei person | 6 (all six Adygei) | 12 of 18 |
| Their grandchildren | 14 | 4 of 18 |
| Great-grandchildren, all groups | 91 | 83 of 174 |

**The gate is not complete, and cannot be made so with these groups.** The limits sit where the Europeans end:
the largest outside-Europe share among them is 12.3 % (a Russian; gnomAD has no eastern European group and reads
Russians as 3 to 12 % like its East Asian group), the largest Middle Eastern share 27 % (Sardinians and Tuscans).
A grandchild of a Druze or Bedouin person (19 to 41 % Middle Eastern) and a grandchild of a Puerto Rican (8 to
20 % outside Europe) fall inside the Europeans' range. Refusing them would refuse Sardinians or Russians. Lower
limits were measured: at 5 % outside Europe 20 of the 254 Europeans are refused and still only 5 of 18
grandchildren of a Middle Eastern or Caucasian person. The model's caveats say who gets through.

**Heterozygosity does not separate them cleanly**, so it is reported and not used as a gate. A child of two
populations is heterozygous at more sites than the fitted mixture predicts (`heterozygosity_excess` in the
result; `ancient.heterozygosity_excess`). Among the 254 Europeans it runs from −0.036 to +0.030; children of a
European and an African person are at +0.13 to +0.23 and of an East Asian at +0.064 to +0.093, but those of a
South Asian start at +0.028, of a Druze at +0.019 and of an Adygei at +0.006, inside the Europeans' range, and
every grandchild has half the excess. A limit of +0.035 refuses no European and 146 of 174 children, 103 of 174
grandchildren: fewer than the gate above. Parents who are related and missed heterozygous
positions make it negative (−0.12 to −0.02, −0.08 to −0.03).

**`fit`** is the model's own answer to "does this apply to you". The `distance` is an estimate of how far the
genome's population lies from the best mixture of the three sources (a squared frequency difference over
heterozygosity; near zero for a mixture of them).

| `fit` | When | What is served |
|---|---|---|
| `inside` | distance up to 0.06, every source above zero | `computed`: the shares |
| `edge` | distance up to 0.06, a source at zero (its share or the lower end of its interval under 0.01) | `computed`: the shares, with the warning in `note`: "One of the three sources is at zero, which usually means ancestry this model has no source for (for example from the Caucasus or the Near East)." |
| `outside` | distance above 0.06 | `not_assessed`, **no shares**: "This file does not fit the model, so no shares are given. That can mean ancestry from outside Europe, parents who are related, or a file with many missed positions; the model cannot tell which." The record's `result` holds `fit`, `distance`, `distance_limit`, `heterozygosity_excess`, `markers` and `gate` only |

The refusal names what is known, the misfit, and every cause measured to produce it. Of 20 Europeans given one
sixteenth of the genome identical on both copies (parents who are first cousins) 15 were `outside`, and of 20 with
one heterozygous position in twenty read as reference 13 were; the sentence used to tell them their genome was
"too different".

The limit of 0.06 lies just above the largest distance among 254 present-day Europeans read from whole genomes
(0.054), and was set on those same people. Every person tried from outside West Eurasia was beyond it (563 people:
East Asian, Siberian, African, African American, Papuan, Native American groups) and nearly all South Asians.
People of the Caucasus and the Near East are mostly not beyond it and come out as `edge`.

**The estimator subtracts the sources' sampling noise.** A source's frequency at a site rests on a few dozen
alleles (median 62, 150 and 33 for the three), most ancient people giving one allele each. A fit that takes such
frequencies as exact, as the gnomAD mixture's likelihood does, gives the thinnest source too little: a person
wholly of the Steppe source came back as 72 to 81 % Steppe. The shares here are a least-squares fit with each
source's sampling variance subtracted (the correction the f-statistics of ADMIXTOOLS make), which brought such
people back at 98 % or more. Intervals are a block bootstrap over 5 Mb stretches, 200 draws; they take about two seconds,
so every result has them and `--intervals` changes nothing here.

**A file whose absent positions cannot be read gets no answer.** The fit needs a genotype at every site it uses,
so it needs restoration as the gnomAD mixture uses it (same gates, same hard-region rule). Where restoration is
refused for the file (no facet record, an exome, a gVCF, a file lifted from GRCh37) the gnomAD mixture falls back
to the listed markers; here only the biased estimator could run on those and the check could not run at all, so
the model is `not_assessed` with that reason. Under 50,000 sites read no mixture is given either (a floor that was
chosen, not measured: the fewest the model was measured on is about 92,000).

### `neanderthal_share`: one number and its error

How much of the genome comes from Neanderthals, by an f4 ratio over 185,779 sites with two Neanderthal genomes, the chimpanzee and
125 Yoruba people: [docs/ancestry/neanderthal_share.md](ancestry/neanderthal_share.md). Its `kind` is `share`. Europeans average
1.8 %, East Asians 1.9 %, West Africans 0.1 %. One person's error (0.33 points) is larger than the real differences within a
group, which the `reading` says and a page shows beside the number, never folded. Not assessed for an exome, a chip, a
gVCF or a file lifted from GRCh37. It needs no European gate.

**How it is shown** (the new UI's `ShareScale`, the report's `ancestry_report.share_scale`): a row per person on one scale, the
number with its range, the group means as dashed lines through every row, the `reading` above the rows. People stand in the
cohort's own order, never by share. Where every range overlaps the page says that the numbers cannot tell who has more.
The scale ends at 4 %, or at the next whole percent above the highest range.

## Measured accuracy

**`fine_population`**, on the panel's own 3,329 scorable people, held out by person in five folds, relatives to
the second degree kept in one fold, each fold's PCA built from the training people's genotypes alone and each
held-out person projected from their own genotypes (`docs/ancestry/panel_classifier.md`, round 2):

| | Today's rule (10 axes, plain vote) | This model (30 axes, weighted vote) |
|---|---|---|
| Leading population right | 0.80 | 0.87 |
| Right population among the first three | 0.98 | 0.99 |
| Broad group right | 0.99 | 0.99 |
| Calibration error of the leading probability (ECE) | 0.028 | 0.024 |
| Leading population right with 60 % of sites unknown, left out | 0.77 | 0.84 |
| The same with unknown sites set to the panel mean | 0.12 | 0.22 |

Those people were sequenced and called together with the panel. The gap to a file from another laboratory and
caller is not measured; in the one like-for-like case (one person called alone and in a joint file) the two
placements lay about as far apart as two people of one cohort. Weak labels at 30 axes (measured for a Gaussian
model, not for the vote): the Pakistani HGDP groups, the small East Asian HGDP groups (8 to 10 people each), ITU
against STU, and CHB.

A Ukrainian class trained on 97 public genomes was tried and is **not** in the model: it recognised the cohort's
processing (96 of 97 held out, but the same person called alone was called CEU).

**`european_population`** (the research run of 2026-12-25; `docs/ancestry/european_population.md`):

| Test | Result |
|---|---|
| 752 reference people, five folds by person (frequencies, prior mean and temperature from the training folds) | leading group right for 0.918 (690 of the 752, 92 of 100); log loss 0.30 |
| The same people, one left out at a time (the person out of their class's counts and of the prior mean) | 0.920 |
| By group, five folds | north-western European 210 of 210, Finnish 98 of 98, Spanish 106 of 107, Tuscan 111 of 111, Basque 22 of 22, Sardinian 26 of 26, Adygei 15 of 15, Eastern European 95 of 96 (one Tuscan); French 0 of 27 (23 north-western), Orcadian 4 of 15 (11 north-western), Russian 3 of 25 (22 Eastern European) |
| One Ukrainian genome processed alone, as a user's file is, and left out of the reference | Eastern European 0.93 on each of two sequencing platforms (the coordinate models that were tried before gave 0.24 and 0.18) |
| Calibration of the leading probability, held-out folds | error 0.017 to 0.025, by how the bins are cut |
| Positions removed at random from held-out people: 20, 40, 60 % | accuracy 0.919, 0.923, 0.923; mean change of the Eastern European probability 0.012, 0.036, 0.081, largest 0.19, 0.27, 0.53 |

**The gate by the gnomAD mixture, measured for the European model** (2026-12-26,
`scripts/ancestry/european_gates_measure.py`; three hours on 8 cores). For each person the gnomAD mixture is fitted
with the app's own fit, the gate's rule is applied (`compute.reads_as_european`: at most 13 % outside Europe, at
most 30 % Middle Eastern) and the installed model scores the person, so that the table says both whom the gate
refuses and what the model would have told them. Three sets of people:

- 824 whole genomes of the HGDP + 1000 Genomes panel: its 667 unrelated Europeans and the 157 people it labels
  Middle Eastern (Druze, Palestinian, Bedouin, Mozabite), read at the 212,552 of the 250,227 gnomAD markers and the
  168,083 of the model's 185,292 positions (91 %) the panel holds with the same alleles;
- 200 simulated children and grandchildren, 20 of each kind: one allele drawn from each parent at every position,
  the parents drawn from the panel's people (fixed seed), a grandchild from such a child and another person;
- the 170 array-genotyped people of the Estonian Biocentre's files (described below), at 16,073 or 30,205 gnomAD markers (6
  and 12 % of the table) and 29,482 or 46,285 of the model's positions.

What the numbers can and cannot carry. The genotypes are known at every position read: no variant-only file, no
restoration and no hard-region map are in this measurement. 656 of the 667 panel Europeans are the model's own
reference people, so their probabilities (1.00 for each) say nothing new and only the gate's verdict on them does;
a simulated child's parents are in the reference too, which flatters the child's probability. gnomAD's group
frequencies were computed with the panel's people among many others. The array people's mixture is fitted on a
sixteenth to an eighth of the markers a genome reads, so their shares are noisier than a genome's.

*People the gate is there to refuse* (the model's answer for them is what a reader would have been shown without it):

| Who | People | Refused: outside Europe over 13 % | Refused: Middle Eastern over 30 % | Kept | What the model says of them |
|---|---|---|---|---|---|
| Druze | 41 | 0 | 41 | 0 | Tuscan 41, at 0.96 to 0.99 |
| Palestinian | 44 | 2 | 42 | 0 | Tuscan 44, at 0.95 to 0.99 |
| Bedouin | 46 | 6 | 40 | 0 | Tuscan 45, at 0.94 to 1.00; Adygei 1, at 0.93 |
| Mozabite (Algeria) | 26 | 25 | 1 | 0 | Tuscan 21, at 0.56 to 0.81; Spanish 4, at 0.52 to 0.59; Adygei 1, at 0.56 |
| Children of a north-western European and a Han Chinese | 20 | 20 | 0 | 0 | Russian 20, at 0.52 to 0.75 |
| Children of a north-western European and a Yoruba | 20 | 20 | 0 | 0 | Spanish 17, at 0.37 to 0.65; Adygei 3, at 0.35 to 0.43 |
| Children of a Tuscan and a Punjabi | 20 | 20 | 0 | 0 | Tuscan 20, at 0.92 to 0.98 |
| Children of a north-western European and a Druze | 20 | 0 | 19 | **1** | refused: Tuscan 15, at 0.47 to 0.72, north-western European 4, at 0.48 to 0.62; kept: Tuscan, at 0.56 |
| Grandchildren with one Han Chinese grandparent, three north-western European | 20 | 20 | 0 | 0 | north-western European 20, at 0.91 to 0.98 |
| Grandchildren with one Punjabi grandparent, three Tuscan | 20 | 20 | 0 | 0 | Tuscan 20, at 1.00 |
| Grandchildren with one Druze grandparent, three north-western European | 20 | 0 | 0 | **20** | north-western European 20, at 0.92 to 0.99 |

All 157 Middle Eastern and North African people are refused, and all 100 children and grandchildren with an East
Asian, African or South Asian parent or grandparent. Without the gate nearly all of them would have read a European
group, most with a fair or strong probability: each of the 131 Levantine people "Tuscan" or "Adygei" at 0.93 or more.

*What the gate costs Europeans, and what the model says of those it keeps:*

| Who | People | Refused | Kept | Outside Europe, lowest to highest | Middle Eastern, lowest to highest | Placed in (kept people) |
|---|---|---|---|---|---|---|
| North-western European (CEU, GBR), reference | 210 | 0 | 210 | 0 to 0.03 | 0 to 0.05 | own group |
| Finnish, reference | 98 | 0 | 98 | 0 to 0.04 | 0 to 0.05 | own group |
| Spanish, reference | 107 | **1** (Middle Eastern 0.34) | 106 | 0 to 0.04 | 0 to 0.34 | own group |
| Tuscan (1000 Genomes and HGDP), reference | 111 | 0 | 111 | 0 to 0.01 | 0.10 to 0.28 | own group |
| Sardinian, reference | 26 | 0 | 26 | 0 | 0.15 to 0.27 | own group |
| French, Basque, Orcadian, reference | 64 | 0 | 64 | 0 to 0.01 | 0 to 0.14 | own group |
| Russian, reference (northern Russia) | 25 | 0 | 25 | 0.02 to 0.125 | 0 | own group |
| **Adygei, reference** | 15 | **15** (outside Europe) | 0 | 0.13 to 0.26 | 0.05 to 0.24 | none kept; each "Adygei" at 1.00 |
| Italian from Bergamo (whole genomes, in no reference group) | 11 | 0 | 11 | 0 | 0.05 to 0.20 | Tuscan 11, at 0.43 to 0.81 |
| Children of a Tuscan and a Finn | 20 | 0 | 20 | 0 to 0.03 | 0.02 to 0.11 | Finnish 16, at 0.69 to 0.99; Tuscan 4, at 0.48 to 0.85 |
| Children of a north-western European and a Spaniard | 20 | 0 | 20 | 0 to 0.01 | 0 to 0.12 | Spanish 15, at 0.54 to 0.92; north-western European 5, at 0.51 to 0.68 |
| Children of a Sardinian and a Finn | 20 | 0 | 20 | 0 | 0.04 to 0.15 | Sardinian 20, at 0.99 to 1.00 |
| Arrays: Russians of seven regions | 33 | 0 | 33 | 0 to 0.09 | 0 to 0.04 | Eastern European 33 (the table of regions below) |
| Arrays: Russian, Pinega | 4 | 0 | 4 | 0.05 to 0.115 | 0 | Finnish 4 |
| Arrays: Belarusian, Latvian, Estonian, Slovak, Slovenian | 50 | 0 | 50 | 0 to 0.04 | 0 to 0.08 | Eastern European 45, north-western European 4, Finnish 1 |
| Arrays: German | 13 | 0 | 13 | 0 to 0.11 | 0 to 0.03 | Eastern European 7, north-western European 6 |
| Arrays: Karelian, Veps | 26 | 0 | 26 | 0.01 to 0.09 | 0 | Finnish 26 |
| Arrays: Gagauz | 12 | 0 | 12 | 0 to 0.05 | 0.05 to 0.26 | Tuscan 12 |
| Arrays: Greek, Peloponnese | 9 | 0 | 9 | 0 to 0.127 | 0.19 to 0.29 | Tuscan 9 |
| **Arrays: Greek, Macedonia** | 7 | **3** (Middle Eastern, up to 0.40) | 4 | 0 to 0.08 | 0.10 to 0.40 | Tuscan 4; the refused three also Tuscan |
| **Arrays: Komi** | 16 | **16** (outside Europe) | 0 | 0.15 to 0.27 | 0 | none kept; Russian 13, Finnish 2, Eastern European 1 |

In all: 651 of the 667 panel Europeans are kept (every one but the 15 Adygei and one Spaniard), 60 of 60
children of two European groups, and 151 of the 170 array people.

Where it is weak, as plainly as where it works:

- **The gate refuses every one of the model's own 15 Adygei reference people** (13 to 26 % outside Europe; the
  limit is 13 %). The model has an Adygei group that a genome like theirs cannot reach in the app: such a person is
  told that part of the genome reads as from outside Europe and gets no answer. The ancient mixture's measurement
  already counted the Adygei with the Caucasus; here the two parts disagree, and whether to keep the group in the
  model is not decided.
- **One of 107 Spanish reference people is refused** (Middle Eastern share 0.34): a European whom the model names
  correctly gets no answer. The other 640 reference people who are not Adygei are kept.
- **All 16 Komi are refused** (15 to 27 % outside Europe: gnomAD has no group for north-eastern Europe and reads
  their ancestry as East Asian-like). They are a European people; the gate takes them for partly non-European.
  The Russians next to them come close to the limit without crossing it: the reference Russians reach 12.5 %, the
  Pinega Russians 11.5 %, the one from Arkhangelsk 9 %. Other peoples of north-eastern Europe (Saami, Mari,
  Udmurts, Chuvash, Tatars) were not measured and are likely to be refused.
- **Three of 7 Greeks from Macedonia are refused** (Middle Eastern share up to 0.40) and the 9 from the Peloponnese
  are kept at the edge of both limits (Middle Eastern up to 0.29 of 0.30, outside Europe up to 0.127 of 0.13). They
  are array people, read at a tenth of the markers, so what a Greek whole genome gets was not measured; but the
  southern reference people read from whole genomes leave little room either (Tuscans to 0.28, Sardinians to
  0.27). South-eastern Europeans are the Europeans most likely to be refused.
- **A person with one Levantine grandparent passes and gets a strong answer.** All 20 grandchildren with one Druze
  grandparent are kept (Middle Eastern share 0.10 to 0.19) and read north-western European at 0.92 to 0.99; one
  of 20 children of a Druze parent passes too (Tuscan, 0.56). Nothing in such a result says a quarter of the
  genome is from outside the model's groups.
- **A child of two European groups gets one of them, often with confidence**: a child of a Sardinian and a Finn
  reads Sardinian at 0.99 or more (20 of 20), a child of a Tuscan and a Finn mostly Finnish (16 of 20, up to
  0.99). The sentence every result carries says that one group is named; the probability does not show it.
- The grandchildren with one Punjabi grandparent are refused with little to spare (the lowest reads 15.6 % outside
  Europe against the limit of 13 %); great-grandchildren were not simulated here; in the ancient mixture's measurement 91 of 174 passed.
- One Bedouin person's fit gives 100 % to the groups outside Europe (refused either way); why that fit is so
  one-sided was not looked into.
- Real people of mixed parentage, and any of these people read from a variant-only file as a user's is, were not
  measured.

**Who else is placed where** (people in no reference group; the two tables below give the Eastern European group
in detail). This is what each group's sentence says:

| People tested | Placed in |
|---|---|
| Spanish (119) | Spanish 117, Tuscan 2 |
| French (38) | north-western European 29, Spanish 5, French 2, Basque 2 |
| Northern Italian (25) | Tuscan 25 |
| Greek (20 and 16) | Tuscan 36 of 36 |
| Albanian (6) | Tuscan 6 |
| Moldavian (10) | Tuscan 10 |
| Gagauz (9 and 12) | Tuscan 21 of 21 |
| Romanian (10), Bulgarian (10) | Tuscan 7 and 7, Eastern European 3 and 3 |
| Norwegian (11) | north-western European 11 |
| Hungarian (20) | Eastern European 11, north-western European 9 |
| German (13) | Eastern European 7, north-western European 6 |
| Russian, not the reference's (51) | Eastern European 49, Russian 2 |
| Karelian (15), Veps (11) | Finnish 26 of 26 |
| Russian, Pinega (4) | Finnish 4 of 4 |
| Komi (16) | Russian 13, Finnish 2, Eastern European 1 |

**Who else is placed in the Eastern European group** (452 people in no reference group: 451 array-genotyped
people read at the 75,898 positions their arrays share with the model, and one whole genome, the Pole):

| People tested | Placed in the Eastern European group | Of those, with a probability over 0.5 |
|---|---|---|
| Held-out north-western Europeans, Finns, Spaniards, Tuscans (526) | 0 | 0 |
| French 38, Spanish 119, northern Italian 25, Greek 20, Albanian 6, Norwegian 11 (219) | 0 | 0 |
| Ukrainian, another collection and technology (21) | 21 | 21 |
| Belarusian (10) | 10 | 10 |
| Lithuanian (10) | 10 | 10 |
| Czech (10) | 10 | 1 |
| Croatian (10) | 10 | 0 |
| Russian, not the reference's (51) | 49 | 49 |
| Mordovian (32) | 32 | 20 |
| Estonian (10) | 9 | 4 |
| Serbian (19) | 15 | 0 |
| Hungarian (20) | 11 | 0 |
| Polish (1, a whole genome) | 1 | 0 |
| Romanian (10) | 3 | 0 |
| Bulgarian (10) | 3 | 0 |
| Moldavian (10), Gagauz (9) | 0 | 0 |

So none of 745 western, southern and Finnish Europeans is placed in it, and nearly every eastern European north of
the Carpathians is. That is why its label is the wider one.

**Where these 451 people come from.** They are present-day people of the Allen Ancient DNA Resource (AADR), version
62.0 (Mallick et al. 2024, *Scientific Data* 11:182; Harvard Dataverse, doi:10.7910/DVN/FFIDCW), in the Poseidon
community archive's package `AADR_v62_HO_Modern_not_in_1240K`: people genotyped on the Human Origins array, about
600,000 positions, of which the model holds 75,898. The same package gave the Spanish, French, northern Italian,
Greek, Albanian and Norwegian people of the table "Who else is placed where". A person who is also in the model's
own reference panel was left out, and so was everyone the AADR itself sets aside. The AADR lists these people under
seven publications: Patterson et al. 2012 (*Genetics*, doi:10.1534/genetics.112.145037), Lazaridis et al. 2014
(*Nature*, doi:10.1038/nature13673) and 2016 (*Nature*, doi:10.1038/nature19310), Biagini et al. 2019 (*European
Journal of Human Genetics*, doi:10.1038/s41431-019-0361-1), Jeong et al. 2019 (*Nature Ecology & Evolution*,
doi:10.1038/s41559-019-0878-2), Reitsema et al. 2022 (*PNAS*, doi:10.1073/pnas.2205272119) and Olalde et al. 2023
(*Cell*, doi:10.1016/j.cell.2023.10.018). Which of the 451 comes from which publication was not tabulated. The one
whole genome, the Pole, is from the same release's whole-genome package.

**Russians by region, Slovaks and other neighbours** (measured 2026-12-25 with
`scripts/ancestry/european_array_people.py`; the maintainer's ruling D15 allows openly downloadable reference data,
with citation). The Estonian Biocentre's public genotype files (https://evolbio.ut.ee/, downloaded 2026-12-25): the
set of Yunusbayev et al. 2015 (*PLoS Genetics* 11:e1005068; 318,292 markers) and the set of Kushniarevich et al.
2015 (*PLoS One* 10:e0135820; 670,446 markers), both on GRCh37, carried to GRCh38 through the app's chain; 170
people of 20 groups were scored, at 29,000 to 46,000 positions. None of
these people is in the model's reference and nothing was trained on them. **They are array data: 29,482 and
46,285 of the model's 185,292 positions (16 and 25 %), far under the 75 % the app requires of a user's file**, so
every probability is flattened (none exceeds one half) and only the group a person is placed in can be read. The
files' frequencies of the model's alleles correlate with the model's at 0.97 and 0.98, the check that alleles and
strands were matched.

| People (positions read) | Placed in the Eastern European group | Its probability, lowest to highest | Others placed in |
|---|---|---|---|
| Russian, Smolensk (7; 29,000) | 7 | 0.24 to 0.30 | |
| Russian, Orjol, on the Ukrainian border (7; 29,000) | 7 | 0.22 to 0.29 | |
| Russian, Kursk, on the border (4; 29,000) | 4 | 0.20 to 0.26 | |
| Russian, Voronezh, on the border (4; 29,000) | 4 | 0.26 to 0.30 | |
| Russian, Kostroma (6; 29,000) | 6 | 0.22 to 0.28 | |
| Russian, Tver (4; 29,000) | 4 | 0.23 to 0.26 | |
| Russian, Arkhangelsk (1; 29,000) | 1 | 0.24 | |
| Russian, Pinega in the far north (4; 43,000) | 0 | 0.18 to 0.22 | Finnish 4 |
| Belarusian (8; 40,000 to 43,000) | 8 | 0.31 to 0.44 | |
| Latvian (6; 43,000) | 6 | 0.37 to 0.50 | |
| Estonian (6; 45,000) | 5 | 0.24 to 0.37 | Finnish 1 |
| Slovak (15; 43,000) | 13 | 0.20 to 0.32 | north-western European 2 |
| Slovenian (15; 43,000) | 13 | 0.17 to 0.29 | north-western European 2 |
| German (13; 29,000) | 7 | 0.10 to 0.25 | north-western European 6 |
| Gagauz of Moldova (12; 29,000) | 0 | 0.08 to 0.15 | Tuscan 12 |
| Greek, two regions (16; 43,000) | 0 | 0.02 to 0.13 | Tuscan 16 |
| Karelian (15), Veps (11; 29,000) | 0 | 0.10 to 0.18 | Finnish 26 |
| Komi (16; 29,000) | 1 | 0.14 to 0.21 | Russian 13, Finnish 2 |

What it says. **All 32 Russians of the six regions are placed in the Eastern European group, the three regions on
the Ukrainian border (15 people) no differently from Smolensk, Tver and Kostroma (17)**: the model does not tell a
Russian of the border from one of central Russia, nor either from a Ukrainian. Belarusians, Latvians, Slovaks and
Slovenians go the same way. **Seven of 13 Germans are placed in it too**, at 16 % of the positions and with
probabilities of 0.10 to 0.25: the first western or central Europeans seen there (none of the 745 above was), which
at so few positions shows where the group's edge lies and not what a German's whole genome would get; that was not
measured. Far-northern Russians, Karelians, Veps and Komi go to the Finnish or the Russian reference, Gagauz and
Greeks to the Tuscan one. No class was added from these people: whether to add array-genotyped classes is a
separate decision. Chosen on the same folds and so slightly flattering:
the prior's 60 alleles (log loss 0.58, 0.30 and 0.35 at 20, 60 and 200) and the positions (their choice and
pruning used everyone).

**Whole genomes of Central Europe, 2 January 2027: 23 Austrians** ([Genom Austria](https://www.genomaustria.at/unser-genom/),
realigned to GRCh38, about 176,000 positions read each), with the 11 British genomes realigned in the same way beside them. The
project calls all 23 European and says no more of their families, so "Austrian" is the project's label.

| | Austrian (23) | British whom the model answers for (8) |
|---|---|---|
| Continental group European | 23 | 8 |
| Placed in the north-western European group | 17 | 7 |
| Placed in the Eastern European group | 4 | 0 |
| Placed in the Tuscan group | 2 | 1 |
| The answer is worded strong / fair / weak | 4 / 10 / 9 | 8 / 0 / 0 |

The other three British people are refused by the European gate. The model has no Central European group, and it shows: 17 Austrians are nearest to the north-western
group but mostly without a strong probability, and six of the 23 give the Eastern European group between 0.24 and 0.65. This is what
the 13 sparse German arrays hinted at. **A gap in the gate:** the Austrian placed in the Tuscan group at 0.95 reads as 89 % Ashkenazi
Jewish in the gnomAD mixture. The European model has no such group, the gate does not look at that share, and so the answer is
strong and wrong in kind. Nothing was changed from these people.

Read again at the quality limit of 15 (2027-01-02), every placement is the same and the probabilities move in the third decimal.
A trial that taught a Central European group on three quarters of the Austrians placed none of the other quarter in it (0 of 22,
four folds; 0 of 11 British): 16 or 17 people are too few beside reference groups of 100 to 200, and the Austrians' Fst is 0.001 to the
north-western group and 0.0014 to the Ukrainians. No such group was added.

**`gnomad_mixture`**: no accuracy on real people of known ancestry has been measured. On simulated people who are
exactly a mixture of the groups (`docs/ancestry/gnomad_admixture.md`), a share is recovered within about one
percentage point on average and within 3.4 points for the worst of 180 people with 30 % of markers uncovered.
A real person is not such a mixture.

**`ancient_mixture`** (`docs/ancestry/ancient_mixture.md`; measured with the prototype's scripts before the model
was moved into the package):

- On simulated people who are exactly a mixture of the sources, drawn against counts with the sources' real
  numbers of alleles, a share is off by 0.003 on average at most and by 0.018 for the worst of 70 people. The
  likelihood estimator on the same people is off by up to 0.19.
- Each of the 366 source people, taken out of their source's counts, comes back as their own source at 0.98
  (Steppe), 0.99 (farmers) and 0.95 (hunter-gatherers) on average. The hunter-gatherer source is not one
  population: the Iron Gates people come back with 0.075 Steppe.
- Against Haak et al. 2015 for 21 present-day populations: the ordering is right for farmer and Steppe (rank
  correlation 0.98 and 0.88) and weak for hunter-gatherers (0.70); the scale is compressed (mean absolute
  difference 0.075, 0.053 and 0.066; largest 0.20). Why the scale differs was not established.
- Restoration reading a carried site as reference raises the distance quickly (3 % of carrier sites misread puts a
  European at 0.054), so a file with many such errors would be refused for no ancestral reason. How often that
  happens on real files is not measured beyond the two public genomes (0.021 and 0.012).

**`superpopulation`**: just-prs's consensus call was not scored in that run. The 10-axis vote it rests on names
the right broad group for 0.99 of the same held-out people.

## The two public genomes

Run on 2026-12-24 on a compute node with 4 cores; the copies normalized on 2026-12-22, which carry the facet record.

| | Anton Kulaga (Ukrainian) | Livia Zaharia (Romanian) |
|---|---|---|
| `superpopulation` | EUR, 0.98 | EUR, 0.97 |
| `fine_population` | CEU_GBR 0.92, FIN 0.01; EUR; distance 9.29, **not close to the panel** | TSI 0.89, CEU_GBR 0.06, IBS 0.01; EUR; distance 8.63, **not close to the panel** |
| `european_population` (2026-12-25, in the app) | **Eastern European 0.980**, north-western European 0.011, Russian 0.007; with the Eastern European sentence; 176,749 of 185,292 positions read | **Tuscan 0.686**, Eastern European 0.115, north-western European 0.101, Spanish 0.047, French 0.024, Adygei 0.016, Russian 0.006; no sentence; 177,595 of 185,292 |
| `gnomad_mixture` (version 3) | nfe 0.79, fin 0.16, sas 0.02, asj 0.02, mid 0.01 | nfe 0.63, asj 0.24, mid 0.09, fin 0.05 |
| `ancient_mixture` | Steppe 0.441 (0.409 to 0.479), farmers 0.400 (0.369 to 0.432), hunter-gatherers 0.159 (0.132 to 0.181); `inside`, distance 0.021 | farmers 0.499 (0.469 to 0.532), Steppe 0.418 (0.385 to 0.447), hunter-gatherers 0.084 (0.060 to 0.106); `inside`, distance 0.012 |
| Sites or markers read | 51,474 of 51,802; 240,482 of 250,292; 162,948 of 166,087 | 51,206 of 51,802; 241,804 of 250,292; 163,898 of 166,087 |

The fine model is confident for both although neither population is in the panel: the vote counts the nearest
people, and the nearest people of a Romanian are Tuscans. The "not close" mark is what tells a reader that, and a
page should show it with the list, not after it.

The European model is the default population model for both (`default_population_model`), each call being
European at 0.98 and 0.97. Its answers are the research run's within two points: that run kept the positions a
file lists inside hard-to-read regions and read 0.9815 for the first genome and Tuscan 0.7075 (Eastern European
0.109) for the second; the app leaves those 2,508 and 2,512 positions out, as the mixtures do, and reads 0.9799
and 0.6865 (0.115). The model takes 2 seconds a genome once the continental call is stored.

Leaving out the markers the file lists inside hard-to-read regions (3,246 and 3,323 of them) moved the gnomAD
shares by under a point: non-Finnish European 0.783 to 0.792 and 0.620 to 0.628, Finnish 0.168 to 0.163 and 0.050
to 0.046, Ashkenazi Jewish 0.019 to 0.018 and 0.242 to 0.238, South Asian 0.020 to 0.018 for the first genome,
Middle Eastern 0.087 to 0.088 for the second (measured 2026-12-24 on the same read of each file, without
intervals). The ancient mixture, with 495 and 542 such sites, moved by 0.0003 at most and its distance from 0.020
to 0.021 and from 0.010 to 0.012.

The ancient shares agree with array-genotyped people of the same countries in the AADR's present-day package: 13
Ukrainians average 0.166 / 0.376 / 0.459 (hunter-gatherers, farmers, Steppe) and 10 Romanians 0.089 / 0.513 /
0.398. They do not agree with the published values for Ukrainians (Haak et al.: 0.279 / 0.285 / 0.435), which is
the model's error the interval does not hold.

Time per genome, two runs: 30 to 49 seconds for the three models together (the mixture 15 to 30 s, the fine model 1 to 2 s, the
continental group already stored, else 6 to 8 s more), 1.9 GB of memory at the peak. About 14 seconds of that is the program
starting. The older copies without a facet record took 44 to 65 s (the mixture 29 to 38 s, read from listed markers only).
The ancient mixture alone, on the login node at low priority: 18 seconds from start to result for each genome, 2 to
3 seconds of it the model with its 200 bootstrap draws.

## Names, places and the one sentence that stays visible

Each group of a model carries a `short_name` for a list row ("North-western European", "Tuscan", "Ashkenazi",
"Hunter-gatherers") beside its long `name`, and each model a `headline`, one short sentence that stays in view when
its text is folded: for the continental group and the nearest populations that the answer names reference people
and not where ancestors lived, for the gnomAD mixture that a share means "like gnomAD's group", for the ancient
mixture that the shares are rough, of populations of 5,000 to 9,000 years ago, and 5 to 10 points from other
methods. The headline is a field of its own and need not be one of the caveats word for word. **A mixture's
result carries a longer `reading`, and a page shows both**: the headline once above the model's fold, the reading
beside every person's shares, whatever the headline says. Hiding the reading when it equalled the headline was
right only while the two were one sentence.

**A point is where the reference people were sampled**, not where anyone's ancestors lived; the field's
description in the API says so, and a map should too.

Only the fine model's groups are places, so they carry `lat` and `lon` (`models.FINE_COORDINATES`), and the
European model's ten groups that the fine model also has carry the same ones (its Eastern European group has none). The
numbers are the International Genome Sample Resource's population table
(https://www.internationalgenome.org/data-portal/population, read 2026-12-25), which lists the 1000 Genomes
sampling places and the HGDP panel's sampling coordinates. They are copied as given, also where the table is
coarse (it puts the Tuscans north of Rome and the Esan at Abuja). Where a label is not one row of that table as it
stands:

- a label that merges a 1000 Genomes and an HGDP sample of one people (YRI, JPT, TSI, CDX) has the mean of the two;
- `CEU_GBR` has GBR's place: the CEU people were sampled in Utah, which is not where the label's people live;
- CLM, "Colombian in Medellin", is pinned at Medellin (6.2442, −75.5812), where its people were sampled; the
  table puts it at Bogota, 240 km away;
- a sample whose collection place would read on a map as an origin has none: one collected in another country
  than its name describes (GIH in Houston, ITU and STU in the United Kingdom, MXL in Los Angeles), and the two
  diaspora samples (ACB in Barbados, ASW in the south-west of the United States).

The continental groups, gnomAD's groups and the ancient sources have no coordinates: none of them is a place.

## Files a run needs

A model's files live under `<JUST_DNA_PIPELINES_CACHE_DIR>/ancestry/<model id>/`. **Three of the six files are
published** as a public dataset, https://huggingface.co/datasets/just-dna-seq/ancestry-models (since 2026-12-24),
as `<model id>/<filename>`: `fine_population.npz`, `gnomad_aims.parquet` and `neanderthal_panel.parquet` (since 2026-12-27). **A run downloads a published file
that is missing**, so a fresh install's first run works: the command line's `run` and the worker of an `ancestry`
job fetch it before the model runs; the HTTP API's own process never downloads. `pipelines ancestry fetch` does the
same ahead of time. The ancient panel and the European model's file are not published yet and are installed
from a copy, or built.

A download reads the file at the commit the registry pins (`models.PUBLISHED_REVISION`), to a temporary name,
and moves it into place only when its size and SHA-256 are the registry's. A file that is not the registered one
is refused and removed. Without a network the model is `not_assessed` for that run with the reason, nothing is
stored for it, the other models go on, and the next run tries again.

While a file is missing, the model's state is `not_installed` everywhere (the CLI's `models`, the API's listing
and a sample's state, a run's reason). `downloadable` beside it says a run will fetch the file ("is downloaded on
its first run"), so a page can still offer the run; for a file published nowhere the reason names
`install-artefact`.

```bash
uv run pipelines ancestry models                                   # what is installed, and what a run downloads
uv run pipelines ancestry fetch [MODEL...]                         # download published files now (all by default)
uv run pipelines ancestry install-artefact gnomad_mixture PATH     # copy a file in, checked against its SHA-256
uv run pipelines ancestry build-fine-model                         # build fine_population.npz from the panel
uv run pipelines ancestry build-ancient-panel AADR_DIR             # build ancient_panel.parquet from the AADR
uv run pipelines ancestry build-european-model DATA_DIR            # build european_population.npz from reference genotypes
```

| File | Size | SHA-256 | Made by |
|---|---|---|---|
| `fine_population/fine_population.npz` | 388,907 bytes | `27283fab0b2c4fcbef1273f16da346c0bd87c8d470454ecefe73aa3b4bac6311` | `pipelines ancestry build-fine-model`, from the installed `hgdp_1kg` panel |
| `gnomad_mixture/gnomad_aims.parquet` | 9,124,367 bytes | `88fcf39eed015fe11de5de2d279af18dac353e970eaead25e77a5d169394f383` | `scripts/ancestry/gnomad_aims.py` from gnomAD v4.1's genome sites files (72 minutes of cluster time over 540 GB) |
| `ancient_mixture/ancient_panel.parquet` | 1,433,664 bytes | `fd1c98bb4c7a09aea88b8d184e57309ebd491232aa6442e2b2d07392d3feb77f` | `pipelines ancestry build-ancient-panel`, from AADR v62.0's Poseidon packages (one minute, 2.5 GB of memory) |

| `european_population/european_population.npz` | 3,502,966 bytes | `63dec5db801e154c0006e708ec00f3e2387b996e877b6d394d972a1d9c5e9e1f` | `pipelines ancestry build-european-model`, from the reference genotype matrices (a minute and a half on 4 cores, 4 GB of memory) |

`build-european-model DATA_DIR` takes a folder of genotype matrices, not raw sequence data (`sites.parquet`,
`G_panel.npy`, `G_cohort.npy`, `panel.ids`, `cohort.ids`, `unrelated.ids` and the panel's sample table, which
`--panel-sample-table` can name elsewhere); `scripts/ancestry/european_reference/prepare.sh` makes that folder with
plink2 from the HGDP + 1000 Genomes panel and the Ukrainian cohort's joint VCF. It keeps the people unrelated to
the second degree, drops 17 positions where the joint call stands apart from both a western and an eastern
comparison group, fits the model and prints the people per group, the temperature and the leave-one-out figure
(0.920), then the file's size and hash and whether they are the registry's. The file is written with fixed entry
order and dates, so one build gives one hash on one machine's numeric libraries. Its arrays are those of the
research run's `model_genome_m60.npz`, value for value (checked on 2026-12-25); the bytes differ, since that file
was written with the archive's dates in it.

`build-ancient-panel AADR_DIR` takes the folder that holds the unpacked packages
`AADR_v62_1240K_EuropeAncientNorth`, `AADR_v62_1240K_EuropeAncientSouth` and `AADR_v62_1240K_BeyondAncient` (the
Poseidon community archive's packaging of the AADR, about 4 GB of PLINK files). It carries the 1240K markers from
GRCh37 to GRCh38 through the chain `pipelines prepare-liftover` fetches and names each marker's alleles by the
GRCh38 reference base (the FASTA `pipelines predict fetch-reference` fetches; `--chain` and `--fasta` take others),
chooses the source people by the rules in `ancestry/ancient_panel.py` (`SOURCE_DEFINITIONS`), counts their alleles
(a pseudo-haploid person as one allele a site) and keeps the transversions where every source has 20 alleles. It
prints what the lift dropped, the people per source, and the file's size and hash, and says whether the file is
the registry's. The rebuild on 2026-12-24 gave the registered file byte for byte (the parquet writer's version is
part of that; another polars may write other bytes for the same table).

`install-artefact` and `fetch` accept a file only when its hash is the registry entry's (`ancestry/models.py`),
and a run checks the hash again before reading it. **A file's published bytes and the registry's must stay one**:
whoever publishes a changed or new file moves `PUBLISHED_REVISION` to the commit that holds it, with the entry's
size and hash. `gnomad_mixture` version 3 changed which markers a run reads, not the table, so the published
`gnomad_aims.parquet` is still the registered file.

`build-fine-model` writes the same bytes each time on one machine (fixed entry order and dates in the archive). It
takes its two measured constants, the temperature (0.447) and the distance threshold (7.68), from
`ancestry/fine.py`; they come from the held-out run and are not refitted by the command. Another machine's numeric
library may round a last digit differently and give another hash, which the command reports; the registered file
is the one built here.

Still to publish: the ancient panel (1.4 MB); its registry entry then gains `published` and the pinned revision
moves. **And the European model's file** (3.5 MB), after review. Publishing it changes two things in
`ancestry/models.py` and nothing else: upload the cache's `european_population/european_population.npz` to the
dataset under that path, set `PUBLISHED_REVISION` to the commit that then holds it (the two files published
before are in every later commit unchanged, so their entries stay right), and add
`published=published_as("european_population", "european_population.npz"),` to the `Artefact` of
`EUROPEAN_POPULATION` (in place of the comment that says it is not published). `size_bytes` and `sha256` stay as
they are: the published bytes must be the registered ones. The file holds allele counts of 11 groups of people
and nothing of any one person; the licence of it as a derived file has not been reviewed. The licence of the two published files as derived files has not been reviewed (the HGDP + 1000 Genomes
callset as gnomAD and the PGS Catalog release it; gnomAD's allele frequencies). The fine model's file holds each
panel person's position on 30 axes and their population, no genotypes and no identifiers.

The ancient panel holds allele counts of three groups of people and nothing of any one person. The AADR's
Dataverse release (doi:10.7910/DVN/FFIDCW) is CC0 1.0 by its DataCite record; the Dataverse page itself could not
be fetched, so any further terms on it were not read. The AADR asks for two citations (Mallick et al. 2024,
*Scientific Data* 11:182, and the Dataverse record with its version) and says that citing it is no substitute for
citing the publications that produced the data. **Before the panel is published, the list of those publications
for its 366 people has to be compiled** (each Poseidon package ships a `.bib`) and put beside the file. That is
not done.

## Command line

```bash
uv run pipelines ancestry run SAMPLE_DIR                       # every model; results kept in SAMPLE_DIR/ancestry.json
uv run pipelines ancestry run SAMPLE_DIR -m gnomad_mixture --intervals
uv run pipelines ancestry fetch                                # the published files, ahead of the first run
uv run pipelines ancestry run SAMPLE_DIR -m ancient_mixture    # always with its intervals
uv run pipelines ancestry show SAMPLE_DIR [--json]             # what is stored; computes nothing
uv run pipelines ancestry simulate-mixture --markers TABLE     # the mixture's error on simulated people
```

`run` on a sample of this app is a run of the Dagster job `compute_ancestry_job`, whose address it prints; a folder
elsewhere is computed without one.

A result is reused while the normalized file (its size and modification time) and the model's version are the
same; `--force` computes again. A model that gave a reason and no result is tried again on the next run.

## `ancestry.json`

Beside the sample, one record per model:

```json
{"version": 1, "models": {"gnomad_mixture": {
  "model": "gnomad_mixture", "model_version": 3, "status": "computed", "reason": "",
  "computed_at": "2026-12-24T13:46:10+00:00", "normalized_file": {"size": 64835967, "mtime": 1798245000000000000},
  "seconds": 30.1, "result": {}}}}
```

`status` is `computed` or `not_assessed` (with `reason`). A population model's `result`:

- `ranked`: `[{label, name, short_name, probability}]`, most probable first (`short_name` is the registry's few
  words for a list row; a result stored before 2026-12-25 has none, and a reader takes it from the listing);
- `broad_group` (and `broad_group_name`, `broad_groups: [{group, name, probability}]` for the fine model);
- `distance`, `distance_threshold`, `close_to_panel` (`null` for `superpopulation`, which measures no distance);
- `note` (the "not close" sentence when it applies), `sites` (panel, used, observed, absent read as reference,
  unusable).

The European model's `result` (and its record's `read_from`, see above) has the same `ranked` (labels are the registry's group ids, the Ukrainian-trained
class as `eastern_european`), `broad_group` (`EUR`) and `broad_group_name`, `distance` and `close_to_panel` both
`null` (it measures none), and adds `reading` (never empty: who else is placed in the leading group, that a lead
under 0.7 is weak, and that one group is named), `confidence_words` (`weak`, `fair`, `strong`) and
`confidence_reading`, `note` (set when under 90 % of the positions were read: the probabilities are then flatter
than a full reading gives), `absent_read_as` (always `restore`), `gate` (`{model, model_version, broad_group,
confidence, confidence_required, mixture}`: what the continental call it read said, and under `mixture` the
European gate's own record as the ancient mixture stores it, `null` where no mixture answer was read) and, in `sites`, `hard_region_mask`, `left_out_in_hard_regions` and `required` (the floor) beside the fine
model's five counts (`observed` the positions the file lists, `absent_read_as_reference` the restored ones). A
`not_assessed` record of it carries `{gate}` and never a `ranked` key.

A mixture's `result`:

- `shares`: `[{group, name, short_name, share, low, high}]`, largest first; `low` and `high` are `null` without
  intervals;
- `coarse_shares` (the gnomAD mixture): `[{id, name, short_name, share, low, high, members: [group ids]}]`, the
  continental view described above; absent from a result stored before it existed;
- `markers`: `in_table`, `used`, `called`, `restored`, `absent`, `unreadable`, and how the hard-to-read regions
  were handled: `hard_region_mask` (`true` the map was used, `false` it could not be loaded and `note` says so,
  `null` nothing was restored) and `left_out_in_hard_regions` (markers the file lists inside them, not used);
- `absent_read_as` (`restore` or `truncated`), `intervals`, `converged`, `note`, `reading` (the sentence above).

The ancient mixture's `result` has the same `shares` (always with `low` and `high`), `markers`, `absent_read_as`
(always `restore`), `intervals` (always `true`), `note` and `reading`, and adds `fit` (`inside` or `edge`),
`distance`, `distance_limit` (0.06), `heterozygosity_excess` and `gate` (`{model, model_version,
outside_europe_share, limit, groups, near_europe_share, near_europe_limit, near_europe_group}`: what the gnomAD
answer it read said). It has no `coarse_shares`. Two `not_assessed` records carry a `result`, neither with a
`shares` key, so a page has no number to show by mistake: a genome the gate refused (`{gate}`), and a genome
`outside` the model (`{fit: "outside", distance, distance_limit, heterozygosity_excess, markers, gate}`).

The Neanderthal share's `result` has no `shares`: `share`, `low`, `high` and `error` (fractions, never below 0),
`comparison` (`[{name, people, share}]`, the mean measured in five present-day groups), `markers`, `absent_read_as`, `intervals`
(always `true`), `note` and `reading`.

## HTTP API

| Route | Answer |
|---|---|
| `GET /api/ancestry/models` | `[{id, title, description, kind, version, groups: [{id, name, short_name, region, lat, lon}], caveats, headline, requires, installed, downloadable, reference: {name, licence, source}, artefacts: [{filename, size_bytes, sha256, description, published}], details: {method, training, validation, accuracy, fails_on}, show_populations, default_for}]` |
| `GET /api/samples/{user}/{sample}/ancestry` | `{species_refusal, default_population_model, default_population_reason, models: [{id, status, reason, computed_at, stale, stale_reason, downloadable, default_for_sample, result}]}` |
| `POST /api/samples/{user}/{sample}/ancestry` | body `{models: [id], intervals}`; 202 with a job of kind `ancestry` |
| `GET /api/users/{user}/cohorts/{cohort_id}/ancestry` | `{cohort_id, members: [{sample_id, species_refusal, models}]}`, in member order |
| `POST /api/users/{user}/cohorts/{cohort_id}/ancestry` | the same body; one job over all members |

- A model's `status` is `computed`, `not_assessed` (with the reason), `not_computed` (nothing stored; the reason
  says when the file has not been read yet) or `not_installed` (its file is not on this machine). `stale` is true
  when what is stored is of another normalized file or another version of the model; the stored result is still
  served. `stale_reason` says which: `file` (the sample was normalized again since; said first, whatever the
  model), `model` (only the model changed: "The model has changed since this was computed", never "computed
  before this file last changed"), or empty.
- `requires` (in the listing) names the models a run computes first because this one reads their answer: the
  ancient mixture requires `gnomad_mixture`. A job started for it lists both.
- `downloadable` (in the listing and in each model's state) is true when the model is not installed and every
  file it lacks is published: a run's worker downloads them first, so the run can be offered, and the
  `not_installed` reason then reads "is downloaded on its first run". It is false once the files are here, and
  for a model that lacks a file published nowhere. `installed || downloadable` is "a run can be started".
- A group's `short_name` is a few words for a list row or a map label (at most 30 characters; `name` stays the
  long one), `lat` and `lon` its sampling place in degrees or `null`, `region` its broad group or `null`.
  A point is where the group's reference people were sampled. `headline` is the one short sentence to keep
  visible when a model's text folds (at most 160 characters), a field of its own; a mixture's result carries a
  longer `reading` to show beside its shares in every case.
- **`details`** (every model; D14: "you have to provide details for each model (maybe foldable)") is five plain
  texts of one or two sentences for a fold: `method`, `training`, `validation`, `accuracy`, `fails_on`, with the
  measured numbers, and "not measured" where there is none. No internal codes; a test holds every registered model
  to that (`tests/test_ancestry_european.py`). The HTML report shows them inside each model's fold.
- **Which population model is the default for a sample**: the sample's `default_population_model` (a model id) and
  `default_for_sample: true` on that one model's state. It is `european_population` when the stored continental
  call is European with a confidence of 0.8 or more and this machine can run the model, else `fine_population`
  (another group, a call under 0.8, no call stored yet, or the model's file neither here nor published, which
  `default_population_reason` then says); empty for a species without ancestry. It is read from what is stored and computes nothing.
  In the listing, `default_for` says in a reader's words which genomes a population model is the default for
  (empty for the other models), and `show_populations` whether its leading group may head a page (true for the
  European model; false for `fine_population`, whose list stays under a fold).
- **What a page must read for the European model**: the model's `title`, `headline`, `caveats` and `details` from
  the listing; from the sample's state `default_population_model`, and for `european_population` its `status`
  and `reason` (the three gates' refusals are sentences for a reader), `stale` and `stale_reason`, and in
  `result`: `ranked[]` (`label`, `name`, `short_name`, `probability`), `reading` (always shown beside the result,
  never folded), `confidence_words`, `note`, `sites` (`used` of `panel`, `required`) and `gate`. **No group of
  this model is drawn as a dot on a map** (the groups still carry the reference people's sampling places, for a
  list). `stale_reason` may now be `inputs`. How the tab reads it is in "What the new UI's tab does with the European model". The HTML
  report already does this: a person's default model's block comes first where it has an answer for them ("Shown
  first: the default reading of populations for this genome"; `fine_population`'s block for a genome that is not
  European or has no continental call stored), and the European model's leads with "Closest reference group: …"
  and the reading. The other models follow in the registry's order.
- Reading computes nothing. A sample of another species answers 200 with `species_refusal` set and every model
  `not_assessed`; nothing stored for it is shown.
- A run with no `models` runs every model that is installed or downloadable. An unknown model id, a named model
  that is neither and a sample whose file is not on this machine are 400; a file nothing has read yet is read first; a run for a sample of another species is 409; on the public demo every
  run is 403 and only the `public` user is read.
- The job is the MCP's kind of job (`/api/jobs/{id}`, its events): one entry per sample. In a cohort's job a
  member of another species or one whose file is not on this machine is `skipped` with the reason, a member that fails says why, and
  the others go on; the job is then `partial`. A model that gave no answer for a member is named in that member's
  entry (`not assessed: model (reason)`) and also makes the job `partial`.
- The worker is `python -m just_dna_pipelines.lite_mcp.ancestry_worker`, which executes the Dagster job
  `compute_ancestry_job` once per sample (asset `user_ancestry`; the run's id is on the sample's entry); nothing is computed in the API's process,
  and nothing is downloaded there: the worker fetches a missing published file before it runs the model. A
  download that fails leaves that model unanswered for the member (`not assessed: model (reason)`, job `partial`).

## What the new UI's tab does with the European model

Built 2026-12-27 (`AncestryTab.tsx`): the points below are how the tab reads the model, kept for whoever changes it.

**The types first** (`ui/src/api/client.ts`, from line 1008; every field is served already):

- `AncestryModel`: `details: { method, training, validation, accuracy, fails_on }` (five strings), `show_populations:
  boolean`, `default_for: string`, `requires: string[]`.
- `PopulationResult`: `reading?: string`, `confidence_words?: "weak" | "fair" | "strong"`, `confidence_reading?:
  string`, `absent_read_as?: string`, `gate?` (the two gates' records), and in `sites` the fields `hard_region_mask`,
  `left_out_in_hard_regions` and `required`.
- `AncestryAnswer`: `stale_reason` gains `"inputs"`; `default_for_sample: boolean`.
- `SampleAncestry`: `default_population_model: string`, `default_population_reason: string`.

**The tab:**


1. **Do not treat `european_population` as the fine model.** The tab decides "finer than continents" from the
   groups' `region` and folds such a model's populations under *Technical details*. Read the listing's
   `show_populations`: where true, lead with the first of `ranked` ("Closest reference group: Eastern European
   (Ukrainian reference), 98 %") and keep the list open; `fine_population` stays folded.
2. **Show `result.reading` beside the lead, always, never in a fold and never shortened.** It is not empty for any
   computed result of this model. Do not hide it when it equals something else on the page.
3. **Show `result.confidence_words`** beside the probability ("a strong placement"), and `confidence_reading` on
   hover or under it. A `weak` lead should look weak (muted), not like an answer.
4. **Draw no map dot for this model's groups**, neither for the lead nor for the others, and no map for it at
   all: a Tuscan lead is where Greeks and Moldavians land, an Eastern European lead where Belarusians do. The
   groups' `lat`/`lon` (ten of eleven have them) are not to be drawn; `eastern_european` has none.
5. **Order by `default_population_model`** (the sample's state): that model's block first, the other population
   model second. Show `default_population_reason` where it is not empty (the European model would lead and
   cannot be run here).
6. **Fold each model's `details`** (listing: `method`, `training`, `validation`, `accuracy`, `fails_on`) under
   "How this model works and its limits", for all six models.
7. **Word `stale_reason: "inputs"`**: "Computed from another model's answer that has changed since: run it
   again." (`file` and `model` as before.)
8. **A `not_assessed` European record is a sentence for the reader** (`reason`), shown as it is: the continental
   group is not European, the mixture reads part of the genome as from outside Europe, the file is not a whole
   genome, the map of hard regions was missing, too few positions.
9. **`result.note`**, when not empty (under 90 % of the positions read), beside the result.
10. A run of `european_population` also runs `superpopulation` and `gnomad_mixture` first (`requires` in the
    listing); the job lists all three.
11. The `share` kind (the Neanderthal share, `ShareScale`) needs nothing for this model. Its listing now carries
    `details` like the others, so item 6 covers it.

## Not done

- The MCP server has no ancestry tools.
- The new UI (`ui/`) does not read `details`, `show_populations`, `default_for`, `default_population_model` or the
  European model's `reading` yet; until it does, its tab shows the European model as it shows `fine_population`,
  the list folded.
- `european_population`: its file is not published (built or installed by hand); its temperature does not scale
  with the positions read; no "not close to any group" mark; real people of mixed parentage were not measured
  (simulated children were), nor were exomes, chips and lifted files (all refused); its gate refuses the model's
  own Adygei reference people, the Komi and some Greeks, and lets a person with one Levantine grandparent through
  ("The gate by the gnomAD mixture, measured for the European model"); the choice of the prior and of
  the positions was not nested inside the folds; relatives between the cohort and the panel were not looked for;
  the reference-preparation scripts were not run again in their repository form.
- The European gate lets through most grandchildren of a Middle Eastern or Caucasian person and some of a Latin
  American person (see "The European gate"); its limits were measured on a sixth of the markers a genome reads,
  and on simulated children, not real ones.
- The new UI does not read `stale_reason` (a model-version bump still reads "computed before this file last
  changed" there).
- The ancient panel is not published; an install has it only after `install-artefact`.
- The fine model on a file made unlike the panel's (another caller, an exome, a chip) is not measured, nor is the
  mixture on real people of known ancestry.
- The `1000g` panel, the X chromosome and GRCh37 files are not read by these models.
- The ancient mixture: the publications its panel must cite are not compiled; the prototype's validation commands
  (leave-out, present-day groups, a variant-only file imitated) stayed on the prototype's branch and are not in
  the package, only the estimator, the panel's build and their tests are; the limit of 0.06 was not tested on
  people it was not set on; no gVCF, exome, lifted or chip file can be read by it; a fourth source (Iran and the
  Caucasus) was tried and is not offered.
- Both mixtures still read a listed marker that has no passing call within 10 kb, where an absent one would not be
  restored. That is the same kind of genotype-dependent gap as the hard regions were, and was not measured.
