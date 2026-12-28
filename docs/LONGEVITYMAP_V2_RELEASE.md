# Releasing Longevity Map 2.1.0

Longevity Map 2.1.0 (the re-curation, v2) supersedes the Generation I port (1.2.0). The authored spec is
`data/modules/longevitymap_v2/`; what it is and what it found: `docs/longevitymap_v2/recuration/README.md`. It was
curated in [dna-seq/longevity-loci](https://github.com/dna-seq/longevity-loci) and rehearsed on the polygon as
`test-longevity-loci/longevitymap@2.1.0`.

**The version is 2.1.0** (since 2026-12-08). 2.0.0 was the number of every build rehearsed up to 2026-11-30 and was
never published to prod. Two changes of the export made a new minor version of it (below, step 1), and that one is
what the polygon holds and what this directory carries. Prod's first v2 is therefore 2.1.0 and the catalog will hold
no 2.0.0; the number was kept as rehearsed, so that what is published is the build that was tested under its own name.

**Publishing is the maintainer's call and the maintainer's hands** (`CLAUDE.md`, "Building and releasing modules").
Nothing below has been run against prod or the HuggingFace collection. Steps 1 and 2 are safe to repeat; steps 4
and 5 write in public.

## 3.1.0 (2026-12-28), published on 2026-12-28

`data/modules/longevitymap_v2/` now holds **3.1.0**, built by longevity-loci (its 966e0d0) on just-dna 0.15 and
rehearsed on the polygon as `test-longevity-loci/longevitymap@3.1.0`. The public version before it was 3.0.1, published on
2026-12-16; the registry's own recompiles took 3.0.2 to 3.0.5 without changing a cell, so this is the next free number.

Against 3.0.1 no genotype row changes: `variants.csv`, the haplotypes and the diplotypes are the same bytes, so no
reading, conclusion or tier moves. What is new:

- **A README with the tier key**, in the form the report quotes ("How to read this section"); 3.0.1 has none.
- `species: 9606` in the spec.
- `studies.csv` has 703 lines, six more: Deelen 2019's look-ups at rs1556516, rs10455872 and rs142158911. Four P
  values, three design words and twelve notes were brought level with the papers' own print.

Published on the maintainer's word (Anton, 2026-12-28: "Yes, publish") to
https://module-registry.just-dna.life/ui/#/m/just-dna-seq/longevitymap; the receipt is
`data/modules/longevitymap_v2/published.json`. A fresh download matches its manifest
(`sha256:96a9c3a96c4c284aed08a474277c618037d92c7e758eacd2996021f68299179e`). The published folder also carried the
logo of 3.0.5, which this directory does not hold: copy it in again before the next publish, or the store loses it.
On the public genome of Anton Kulaga the 163 result rows are the same as under 3.0.5.

## 3.0.1 (2026-12-14), published on 2026-12-16

`data/modules/longevitymap_v2/` now holds **3.0.1**, longevity-loci's answer to the two reviewers' points on the
published 2.1.0 (longevity-loci issue 9) and to an independent review of 3.0.0 (longevity-loci issue 10). It is
rehearsed on the polygon as `test-longevity-loci/longevitymap@3.0.1` on just-dna 0.11; content signature
`sha256:23ac8e9211ee6034bb95f086f090f5cb8ce41e94f7d87c2655ec75989e1631e2`, the same from a strict validation here. 3.0.0 (db39484d) was never
published and is replaced by it. It was published on
2026-12-16 in place of 2.1.0 (344eb274). The sections below describe the 2.1.0 release and were not rerun for 3.0.1.

Against the public 2.1.0, no row is added or removed (513 variant rows, 697 studies, 6 haplotypes, 12 diplotypes):

- **Eight loci change their answer**, which is why the number is a major one: rs980183, rs2643826, rs2149954,
  rs11783562, rs4755737, rs8042849, rs9275160 and rs13141210. The heterozygote is now the `neutral` reference and
  the two homozygotes read protective and risk; before, a homozygote carried by 13 to 41 in 100 people was the
  reference. `state` and `direction` move on 16 genotype rows. In 3.0.0 these calls were derived from an allele
  frequency; in 3.0.1 each is read from observed genotype counts in two panels (1000 Genomes Europeans and gnomAD's
  non-Finnish Europeans), named in the text. Seven agree in both. **At rs9275160 the panels disagree** (gnomAD A/G
  first, 1000 Genomes G/G first): A/G is kept by the larger panel and the text says so with both shares.
- `conclusion` is reworded on 80 genotype rows: the ageing markers no longer end on "carries no score", the
  reference sentence sits on the commonest genotype, SH2B3's heterozygote names the failed replication.
- `phenotype` is a plain trait phrase on 510 rows in place of lab wording. It is one phrase per variant, the same on
  its three genotypes: a result per genotype waits on the maintainer's pick between REPORT_VOICE.md and the shared
  report standard, which disagree on a statistic in the headline.
- One study note that was cut off ("the tier is D on.") is whole.
- From the independent review, against 3.0.0: no `state` or `direction` moves; `conclusion` is reworded on 57 rows
  (the panels and shares, fourteen reference texts that no longer say lifespan is unchanged, six ageing-marker loci
  that say the tier grades the marker); a tier D variant carries no effect size or measure (93 rows emptied, the
  estimate stays on its study lines); one study line is refilled (rs9536314, PMID 29890178).
- The spec's `description` names tiers A to D, and its weighting note no longer mentions a score.

Not done here: the category slugs as section headings and where the tier legend shows are this repository's
report (asked of its lead); the report-voice review was not repeated. Open with the maintainer: a variant-only file
gives a risk or protective reading to a reference homozygote it never listed (longevity-loci issue 10, point 5).

## What stays frozen

- **1.2.0 is not rebuilt or republished.** `uv run pipelines v1-port port --all` still builds `longevitymap` from
  the Generation I SQLite into `data/interim/v1_port/` (the port code, `data/modules/just_longevitymap/` and
  `data/longevity_map.tsv` stay, as the audit in `docs/longevitymap_v2/audit/` reads them), but that build is not
  published again: from 2.1.0 on, the `longevitymap` name is published from the spec above.
- **On the registry**, `just-dna-seq/longevitymap@1.2.0` stays installable by its version; 2.1.0 is added after it.
- **On the HuggingFace collection**, `data/longevitymap/` holds one module, so step 5 replaces 1.2.0's files there;
  1.2.0 remains in the dataset's git history. If 1.2.0 should stay discoverable by default as well, publish it under
  its own folder name first (open point for the maintainer; not done here).

## 1. Compile strict (local, safe)

```bash
uv run pipelines module compile data/modules/longevitymap_v2 -o data/interim/release/longevitymap --strict
```

Expected (just-dna-compiler 0.10.0): success; 513 weights rows, 697 studies, 6 haplotypes, 12 diplotypes, 3 sources; content signature
`sha256:344eb27402465747dbd3beb6fe8c5d5aec56cb3bc89f73a8d2fbaf83f7ce9401` since 2026-12-13, when the APOE conclusions in `diplotypes.csv` were edited here on Anton's word (desk #174) without waiting for longevity-loci: the pointer to a separate APOE module, which is not published, is gone, and ε2/ε4 says the same unphased letters fit ε1/ε3. longevity-loci takes the same edits when it is back. Before that edit it was `sha256:f39fa349b193a3c9ce5292ae7d14835508392ae8c2c5319df6dcafb6d3b21770` (longevity-loci bbd614c: 172 loci with the literature
sweep's rows, the study notes worded for a reader; the same signature from longevity-loci's own build and from the
polygon's compile). Against the earlier build (997b3356, longevity-loci 9d87300) two columns differ and no row was
added or removed: `stat_significance` reads `unknown` on 54 variant rows (18 rsIDs) where the cell was empty, which
is what the registry's upgrade would have written there itself, and format 0.10's `effect_direction` is stated on 13
studies that give an allele and a direction but no effect size. The report prints nothing for
`unknown`, the format's word for not stated (main, 953411b), so those 18 variants read as before; nothing reads
`effect_direction` yet. Warnings: about 20 lines on indel VRS ids that cannot be verified without the reference
sequence, and `module_not_closed` (see "Before publishing").

## 2. Read it in the app (local, safe)

A module registered locally under a published name is shadowed by the remote one, so either annotate with the
HuggingFace source off:

```bash
cp -r data/interim/release/longevitymap data/output/modules/longevitymap
HF_HUB_OFFLINE=1 uv run annotate <a GRCh38 VCF> --user release-check -m longevitymap
```

Measured 2026-11-19 on the 164-locus build, on the public demo genome (Zenodo 18370498): 163 of the module's rows matched, 98 of them
inferred reference genotypes. The module takes the report's generic module section, not the Generation I pathway
section (`report_logic.uses_longevity_pathways`): its categories are the systems a locus acts through, not the 12
pathways, and in the pathway section every row dropped out ("0 Total variants"). Remove the local copy afterwards.

## 3. Before publishing

The report-voice rule applies (`CLAUDE.md`, "Report voice"): two independent reviewer agents, a lay reader and a
scientific reviewer, read the rendered report first. Known points for them and for the maintainer:

- **Flags render as a raw list** (`['tier:B', 'mech:cancer', ...]`) in the generic section. Owner: this repository's
  report, if it should change. **"Net weight 0.0"** came from the weight boxes not reading `manifest.weighting`; it is
  a report bug being fixed on main (review of 2026-11-19), not the module's.
- **No licence is stated** in `module_spec.yaml`; the sources' terms are in `licensing.csv`. The maintainer names
  one, or it ships without and says so.
- **APOE's ε pair is called by the engine since 2026-12-11** (RM8): a weights-led module that also carries
  `haplotypes.csv` and `diplotypes.csv` runs the phenotype caller too, and each pair's two rows (Alzheimer's
  disease and lifespan) show as one result in the report's *Combined results* section, headed `APOE <a>/<b>`. Before
  publishing, look at the rendered APOE result on the demo genome.
- **Not closed.** The module carries no `close_module` stamp; closing marks authoring finished and is done once the
  text is final. Title and weighting are the v2 requirements' recommended defaults (`provenance.json`), not yet
  confirmed by the maintainer.

## 4. Registry (public)

A token that owns `just-dna-seq` is needed (`REGISTRY_TOKEN` and `REGISTRY_TOKEN_SANDBOX` do not). The rehearsal is
the same command against the polygon (`--url` of the `polygon` store, a test namespace and its token); it was run as
`test-longevity-loci/longevitymap@2.1.0` on 2026-12-07 with this build: the registry reports content signature
f39fa349, the same as the local compile. (The 2.0.0 rehearsed there until then, and a 2.0.1 the registry's upgrade
made from it, are deleted there and are not this build.)

```bash
uv run pipelines registry publish just-dna-seq longevitymap 2.1.0 data/modules/longevitymap_v2 \
  --changelog "2.1.0: re-curated from the evidence (172 loci, tiers A-D, no summed weights); supersedes the 1.2.0 port of HAGR's LongevityMap"
```

Every file in the spec directory travels, `quote_sources.csv` (the quotes the studies rest on) included.

## 5. HuggingFace collection (public)

In the same change, the display text: `module_metadata.longevitymap` in both `modules.yaml` files (the root and
`just-dna-pipelines/src/just_dna_pipelines/modules.yaml`) overrides the module's own title and description, and still
says "from LongevityMap database". Once 2.1.0 is the default it should read, for example, "Longevity-associated variants,
re-curated from the evidence and graded by tier (2.1.0; 1.2.0 is the frozen port of HAGR's LongevityMap)". It is not
changed by this pull request, because before the publish it would describe a module users cannot get yet.

Which title a user sees: `module_metadata` wins over the module's own `module_spec.yaml`, so the catalog and report
show "Longevity Map" / "Longevity Variants" from `modules.yaml`, not the spec's "Longevity genetics", until that block
is changed. Decide which name ships and make the two agree.

The HuggingFace publisher uploads and never deletes. Files of 1.2.0 that 2.1.0 does not carry (its `logo.png`, if
present) stay in `data/longevitymap/`; discovery reads what the new `manifest.json` attests, so a leftover file is
not read as part of 2.1.0, but delete it by hand if the folder should hold 2.1.0 alone.


```bash
uv run pipelines v1-port publish longevitymap --out data/interim/release --dry-run
uv run pipelines v1-port publish longevitymap --out data/interim/release
```

**This is the step that supersedes 1.2.0 for everyone.** It replaces 1.2.0 in place under the same name, so default
discovery hands every user 2.1.0 from then on; that is the intended effect of this release, and it is a decision,
not a side effect.

The dry run (2026-11-19) lists weights, annotations, studies, haplotypes, diplotypes, sources and manifest for
`just-dna-seq/annotators` at `data/longevitymap/`. After it, CI's annotate step (`.github/workflows/nix.yml`) and
`scripts/regression_snapshot.py compare` see 2.1.0 instead of 1.2.0; update their expectations in the same change.
