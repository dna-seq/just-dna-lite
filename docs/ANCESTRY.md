# Ancestry models

Three models read a sample's ancestry (roadmap RM23). Each reads the sample's normalized parquet, never the raw
VCF, and each answers either with a result or with the reason it has none. They run from the command line
(`pipelines ancestry`), through the HTTP API (a job of kind `ancestry`) and from Python
(`just_dna_pipelines.ancestry.run_models`). The report shows the answers already computed for a sample in a tab of
its own (`annotation/ancestry_report.py`), with the people side by side in a report for several; it computes none.

All three are for human samples on GRCh38. A sample of another species, or on a build the app does not analyse,
gets no result and is told why.

| Model | What it gives | Reference | Needs on this machine |
|---|---|---|---|
| `superpopulation` | One of five continental groups | 1000 Genomes; HGDP + 1000 Genomes | the panels just-prs fetches itself |
| `fine_population` | Probabilities over 68 reference populations | HGDP + 1000 Genomes, 3,330 people | `fine_population.npz` (0.4 MB), and the `hgdp_1kg` panel just-prs fetches (18 MB) |
| `gnomad_mixture` | Shares of eight of gnomAD's groups | gnomAD v4.1 allele frequencies | `gnomad_aims.parquet` (9.1 MB) |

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
placement is made.

How a file's absent sites are read: as just-prs reads them for its own call. In a variant-only file that lists
at least 40 % of the panel's sites, a site with no record is the reference genotype; in any other file it is
unknown and left out. This is the reading the accuracy below was measured with on the two public genomes; it is
not the restoration rule the mixture uses.

### `gnomad_mixture`: a mixture over gnomAD's groups

The genome is fitted as a mixture of eight of gnomAD v4.1's genetic-ancestry groups (African and African American,
Admixed American, Ashkenazi Jewish, East Asian, Finnish, Middle Eastern, non-Finnish European, South Asian), from
the allele frequency gnomAD publishes for each group at 250,292 markers. A result lists the groups by share.

**A share is "like gnomAD's group X", never evidence of that ancestry.** This sentence is in the model's
`caveats`, in every group's name ("like gnomAD's Finnish group") and in every result (`reading`), and has to be
shown wherever a mixture is shown. The reasons:

- gnomAD has eight coarse groups and no finer ones. Ukrainians and Romanians are both inside its non-Finnish
  European group.
- A person from a population gnomAD lacks is fitted as a mixture of the nearest groups. gnomAD has no eastern or
  south-eastern European group: the Romanian public genome is fitted as 62 % non-Finnish European, 24 % Ashkenazi
  Jewish, 9 % Middle Eastern and 5 % Finnish, and the Ukrainian one as 78 % non-Finnish European and 17 %
  Finnish. Neither is evidence of Ashkenazi, Middle Eastern or Finnish ancestry. Whether such shares are the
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

Intervals are optional (`intervals: true`, `--intervals`): a block bootstrap over 5 Mb stretches, 100 draws, 8 to
17 minutes a genome. They are about 10 points wide for a large share.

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

**`gnomad_mixture`**: no accuracy on real people of known ancestry has been measured. On simulated people who are
exactly a mixture of the groups (`docs/ancestry/gnomad_admixture.md`), a share is recovered within about one
percentage point on average and within 3.4 points for the worst of 180 people with 30 % of markers uncovered.
A real person is not such a mixture.

**`superpopulation`**: just-prs's consensus call was not scored in that run. The 10-axis vote it rests on names
the right broad group for 0.99 of the same held-out people.

## The two public genomes

Run on 2026-12-24 on a compute node with 4 cores; the copies normalized on 2026-12-22, which carry the facet record.

| | Anton Kulaga (Ukrainian) | Livia Zaharia (Romanian) |
|---|---|---|
| `superpopulation` | EUR, 0.98 | EUR, 0.97 |
| `fine_population` | CEU_GBR 0.92, FIN 0.01; EUR; distance 9.29, **not close to the panel** | TSI 0.89, CEU_GBR 0.06, IBS 0.01; EUR; distance 8.63, **not close to the panel** |
| `gnomad_mixture` | nfe 0.78, fin 0.17, sas 0.02, asj 0.02, mid 0.01 | nfe 0.62, asj 0.24, mid 0.09, fin 0.05 |
| Sites or markers read | 51,474 of 51,802; 243,728 of 250,292 | 51,206 of 51,802; 245,127 of 250,292 |

The fine model is confident for both although neither population is in the panel: the vote counts the nearest
people, and the nearest people of a Romanian are Tuscans. The "not close" mark is what tells a reader that, and a
page should show it with the list, not after it.

Time per genome, two runs: 30 to 49 seconds for the three models together (the mixture 15 to 30 s, the fine model 1 to 2 s, the
continental group already stored, else 6 to 8 s more), 1.9 GB of memory at the peak. About 14 seconds of that is the program
starting. The older copies without a facet record took 44 to 65 s (the mixture 29 to 38 s, read from listed markers only).

## Files a run needs

A model's files live under `<JUST_DNA_PIPELINES_CACHE_DIR>/ancestry/<model id>/`. **The two files are published** as a public dataset, https://huggingface.co/datasets/just-dna-seq/ancestry-models
(since 2026-12-24), **but the app does not download them yet**: until it does, an install adds each by hand with
`pipelines ancestry install-artefact`, and a model whose file is missing is "not installed on this machine"
everywhere (the CLI's `models`, the API's `installed` and `not_installed` status, a run's reason).

```bash
uv run pipelines ancestry models                                   # what is installed
uv run pipelines ancestry install-artefact gnomad_mixture PATH     # copy a file in, checked against its SHA-256
uv run pipelines ancestry build-fine-model                         # build fine_population.npz from the panel
```

| File | Size | SHA-256 | Made by |
|---|---|---|---|
| `fine_population/fine_population.npz` | 388,907 bytes | `27283fab0b2c4fcbef1273f16da346c0bd87c8d470454ecefe73aa3b4bac6311` | `pipelines ancestry build-fine-model`, from the installed `hgdp_1kg` panel |
| `gnomad_mixture/gnomad_aims.parquet` | 9,124,367 bytes | `88fcf39eed015fe11de5de2d279af18dac353e970eaead25e77a5d169394f383` | `scripts/ancestry/gnomad_aims.py` from gnomAD v4.1's genome sites files (72 minutes of cluster time over 540 GB) |

`install-artefact` accepts a file only when its hash is the registry entry's (`ancestry/models.py`), and a run
checks the hash again before reading it.

`build-fine-model` writes the same bytes each time on one machine (fixed entry order and dates in the archive). It
takes its two measured constants, the temperature (0.447) and the distance threshold (7.68), from
`ancestry/fine.py`; they come from the held-out run and are not refitted by the command. Another machine's numeric
library may round a last digit differently and give another hash, which the command reports; the registered file
is the one built here.

To publish: these two files, 9.5 MB together. Before that, the licence of each as a derived file needs a look
(the HGDP + 1000 Genomes callset as gnomAD and the PGS Catalog release it; gnomAD's allele frequencies). The fine
model's file holds each panel person's position on 30 axes and their population, no genotypes and no identifiers.

## Command line

```bash
uv run pipelines ancestry run SAMPLE_DIR                       # every model; results kept in SAMPLE_DIR/ancestry.json
uv run pipelines ancestry run SAMPLE_DIR -m gnomad_mixture --intervals
uv run pipelines ancestry show SAMPLE_DIR [--json]             # what is stored; computes nothing
uv run pipelines ancestry simulate-mixture --markers TABLE     # the mixture's error on simulated people
```

A result is reused while the normalized file (its size and modification time) and the model's version are the
same; `--force` computes again. A model that gave a reason and no result is tried again on the next run.

## `ancestry.json`

Beside the sample, one record per model:

```json
{"version": 1, "models": {"gnomad_mixture": {
  "model": "gnomad_mixture", "model_version": 1, "status": "computed", "reason": "",
  "computed_at": "2026-12-24T13:46:10+00:00", "normalized_file": {"size": 64835967, "mtime": 1798245000000000000},
  "seconds": 30.1, "result": {}}}}
```

`status` is `computed` or `not_assessed` (with `reason`). A population model's `result`:

- `ranked`: `[{label, name, probability}]`, most probable first;
- `broad_group` (and `broad_group_name`, `broad_groups: [{group, name, probability}]` for the fine model);
- `distance`, `distance_threshold`, `close_to_panel` (`null` for `superpopulation`, which measures no distance);
- `note` (the "not close" sentence when it applies), `sites` (panel, used, observed, absent read as reference,
  unusable).

A mixture's `result`:

- `shares`: `[{group, name, share, low, high}]`, largest first; `low` and `high` are `null` without intervals;
- `markers`: in the table, used, called, restored, absent, unreadable;
- `absent_read_as` (`restore` or `truncated`), `intervals`, `converged`, `note`, `reading` (the sentence above).

## HTTP API

| Route | Answer |
|---|---|
| `GET /api/ancestry/models` | `[{id, title, description, kind, version, groups: [{id, name}], caveats, installed, reference: {name, licence, source}, artefacts}]` |
| `GET /api/samples/{user}/{sample}/ancestry` | `{species_refusal, models: [{id, status, reason, computed_at, stale, result}]}` |
| `POST /api/samples/{user}/{sample}/ancestry` | body `{models: [id], intervals}`; 202 with a job of kind `ancestry` |
| `GET /api/users/{user}/cohorts/{cohort_id}/ancestry` | `{cohort_id, members: [{sample_id, species_refusal, models}]}`, in member order |
| `POST /api/users/{user}/cohorts/{cohort_id}/ancestry` | the same body; one job over all members |

- A model's `status` is `computed`, `not_assessed` (with the reason), `not_computed` (nothing stored; the reason
  says when the sample is not prepared yet) or `not_installed` (its file is not on this machine). `stale` is true
  when what is stored is of another normalized file or another version of the model; the stored result is still
  served.
- Reading computes nothing. A sample of another species answers 200 with `species_refusal` set and every model
  `not_assessed`; nothing stored for it is shown.
- A run with no `models` runs every installed model. An unknown model id, a named model that is not installed and
  a sample that is not prepared are 400; a run for a sample of another species is 409; on the public demo every
  run is 403 and only the `public` user is read.
- The job is the MCP's kind of job (`/api/jobs/{id}`, its events): one entry per sample. In a cohort's job a
  member of another species or one not prepared is `skipped` with the reason, a member that fails says why, and
  the others go on; the job is then `partial`. A model that gave no answer for a member is named in that member's
  entry (`not assessed: model (reason)`) and also makes the job `partial`.
- The worker is `python -m just_dna_pipelines.lite_mcp.ancestry_worker`; nothing is computed in the API's process.

## Not done

- The MCP server has no ancestry tools.
- The published files are not fetched by the app yet; an install has them only after `install-artefact`.
- The fine model on a file made unlike the panel's (another caller, an exome, a chip) is not measured, nor is the
  mixture on real people of known ancestry.
- The `1000g` panel, the X chromosome and GRCh37 files are not read by these models.
