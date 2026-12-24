"""Building the ancient mixture's panel from the Allen Ancient DNA Resource (roadmap RM23).

The input is AADR v62.0 in the Poseidon community archive's packaging: one folder per package, each a PLINK
``.bed``/``.bim``/``.fam`` with a ``.janno`` table, one line per person in the ``.fam``'s order. `build_panel`
does three things, and `write_panel` writes the table a run reads (`ancient.read_panel`):

**The markers go to GRCh38** (`lift_sites`). The ``.bim`` does not name its assembly; it is GRCh37 (measured:
docs/ancestry/ancient_mixture.md). Every autosomal marker is carried through the chain file, and its two
alleles are stated as ``ref`` and ``alt`` by reading the GRCh38 reference base at the new position: the
allele that equals the reference base is ``ref``. Nothing is assumed about which ``.bim`` column holds the
reference allele. A marker is kept only when it lifts to one place on the same chromosome and strand, one of
its alleles is the reference base there, and its alleles are not a strand-ambiguous pair (A/T, C/G).

**The source people are chosen by `SOURCE_DEFINITIONS`** (`choose_sources`): group label, date, the AADR's
own assessment, markers covered; one record per person where the AADR holds several.

**Alleles are counted** (`source_counts`). Most ancient genotypes are pseudo-haploid: one read was drawn per
site and written as a homozygote. Such a person carries one allele of information per site and is counted as
one allele. Whether a person is pseudo-haploid is read from the genotypes themselves (no heterozygous site at
all). The count of a site's ``alt`` is taken from whichever ``.bim`` column holds that letter.

The panel keeps transversions only (ancient-DNA damage imitates C>T and G>A) where every source has at least
`ancient.MIN_ALLELES` alleles.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl
import pyfaidx
from pydantic import BaseModel
from pyliftover import LiftOver

from just_dna_pipelines.ancestry.ancient import MIN_ALLELES, STRAND_AMBIGUOUS

AUTOSOMES: tuple[str, ...] = tuple(str(c) for c in range(1, 23))
#: Purine to purine or pyrimidine to pyrimidine: the changes ancient-DNA damage imitates (C>T, G>A).
TRANSITIONS: frozenset[frozenset[str]] = frozenset({frozenset("AG"), frozenset("CT")})
#: A PLINK .bed starts with these three bytes when it is stored marker by marker.
BED_MAGIC: bytes = bytes([0x6C, 0x1B, 0x01])
#: Two bits per person: 0 homozygous for the .bim's first allele, 1 missing, 2 heterozygous, 3 homozygous
#: for the second. As copies of the first allele, missing as -1.
FIRST_ALLELE_COPIES: np.ndarray = np.array([2, -1, 1, 0], dtype=np.int8)
#: Data-type tags the AADR appends to a person's id (.AG capture, .SG shotgun, .DG diploid, ...).
ID_TAGS = r"(\.[A-Z]{2,3})+$"
JANNO_COLUMNS: tuple[str, ...] = (
    "Poseidon_ID", "Group_Name", "Date_BC_AD_Median", "Genotype_Ploidy", "AADR_Assessment", "AADR_SNPs_1240K",
    "AADR_SNPs_HO", "Alternative_IDs",
)
#: The AADR v62.0 packages that hold the source people, as the Poseidon archive names their folders.
SOURCE_PACKAGES: tuple[str, ...] = (
    "AADR_v62_1240K_EuropeAncientNorth", "AADR_v62_1240K_EuropeAncientSouth", "AADR_v62_1240K_BeyondAncient",
)


class SourceDefinition(BaseModel):
    """Who belongs to one source: `include` matches the janno's ``Group_Name`` as a whole, and the person's
    median date (BCE negative) lies in ``[earliest, latest]``."""

    include: str
    earliest: int
    latest: int


class SourceRules(BaseModel):
    """The filters over the janno tables. A pattern ends at the data-type tag, so every group the AADR marks as
    an outlier (``_o``), contaminated, low coverage, a duplicate or a named relative is left out."""

    assessments: tuple[str, ...] = ("PASS", "MERGE_PASS", "PROVISIONAL_PASS")
    min_snps: int = 100_000
    sources: dict[str, SourceDefinition]


SOURCE_DEFINITIONS = SourceRules(sources={
    # Mesolithic western and central Europe, and the Iron Gates.
    "whg": SourceDefinition(
        include=r"(Luxembourg|Germany|France|Spain|Spain_Asturias|Belgium|Netherlands_Doggerland|England|Italy_Sicily"
                r"|Denmark_SouthScandinavia|Serbia_IronGates|Romania_IronGates)_Mesolithic\.(AG|SG|DG|TW)(\.SG)?",
        earliest=-10000, latest=-4000,
    ),
    # Neolithic north-west Anatolia and the first farmers of central Europe and the Balkans.
    "farmer": SourceDefinition(
        include=r"(Turkey_Marmara_Barcin_N|Turkey_Marmara_Mentese_N|Austria_N_LBK|Austria_EN_LBK|Germany_EN_LBK"
                r"|Germany_Saxony_LBK_N|Slovakia_N_LBK|Hungary_MN_LBK|Hungary_EN_Starcevo_1|Hungary_EN_Starcevo_2"
                r"|Hungary_EN_Koros|Serbia_EN_Starcevo|Croatia_EN_Starcevo)\.(AG|SG|DG|TW)",
        earliest=-7000, latest=-4800,
    ),
    # Yamnaya of the Pontic-Caspian steppe, Afanasievo, Poltavka.
    "steppe": SourceDefinition(
        include=r"(Russia_Samara_EBA_Yamnaya|Russia_Caucasus_EBA_Yamnaya|Russia_Kalmykia_EBA_Yamnaya"
                r"|Russia_Remontnoye_EBA_Yamnaya|Russia_Ishkinovka_EBA_Yamnaya|Ukraine_EBA_Yamnaya"
                r"|Ukraine_Ozera_EBA_Yamnaya|Kazakhstan_EBA_Yamnaya|Russia_Afanasievo|Russia_MBA_Poltavka)\.(AG|SG|DG)",
        earliest=-3500, latest=-2000,
    ),
})


# --------------------------------------------------------------------------- the markers, on GRCh38


def read_bim(path: Path) -> pl.DataFrame:
    """A PLINK ``.bim`` with the row number each marker has in the ``.bed`` (``snp_index``)."""
    return pl.read_csv(
        path, separator="\t", has_header=False, quote_char=None,
        new_columns=["chrom", "rsid", "cm", "pos", "a1", "a2"],
        schema_overrides={"chrom": pl.String, "rsid": pl.String, "cm": pl.String, "pos": pl.Int64,
                          "a1": pl.String, "a2": pl.String},
    ).with_row_index("snp_index")


def lift_sites(bim: Path, chain: Path, fasta: Path) -> tuple[pl.DataFrame, dict[str, int]]:
    """Every autosomal marker of the ``.bim`` on GRCh38, alleles stated as ref and alt by the reference base.

    Returns the sites (``chrom``, ``pos``, ``pos_grch37``, ``ref``, ``alt``, ``transversion``) and how many
    markers were dropped for each reason. `fasta` is a GRCh38 FASTA with contigs named ``1`` to ``22``.
    """
    table = read_bim(bim)
    counts: dict[str, int] = {"markers in the .bim": table.height}
    table = table.filter(pl.col("chrom").is_in(AUTOSOMES))
    counts["autosomal"] = table.height
    lifter = LiftOver(str(chain))
    reference = pyfaidx.Fasta(str(fasta), as_raw=True, sequence_always_upper=True)
    rows: list[dict[str, object]] = []
    reasons: dict[str, int] = {}
    for chrom in AUTOSOMES:
        part = table.filter(pl.col("chrom") == chrom)
        if part.is_empty():
            continue
        sequence = reference[chrom][:]
        for pos37, a1, a2 in zip(part["pos"], part["a1"], part["a2"]):
            hits = lifter.convert_coordinate(chrom, pos37 - 1)
            if not hits or len(hits) != 1:
                reason = "does not lift to one place"
            elif hits[0][0] != chrom:
                reason = "lifts to another chromosome"
            elif hits[0][2] != "+":
                reason = "lifts to the other strand"
            elif frozenset((a1, a2)) in STRAND_AMBIGUOUS:
                reason = "strand-ambiguous alleles (A/T or C/G)"
            elif not {a1, a2} <= set("ACGT") or a1 == a2:
                reason = "alleles are not two bases"
            else:
                pos38 = hits[0][1] + 1
                base = sequence[pos38 - 1] if pos38 <= len(sequence) else ""
                if base not in (a1, a2):
                    reason = "neither allele is the GRCh38 reference base"
                else:
                    rows.append({
                        "chrom": chrom, "pos": pos38, "pos_grch37": pos37, "ref": base,
                        "alt": a2 if base == a1 else a1, "transversion": frozenset((a1, a2)) not in TRANSITIONS,
                    })
                    continue
            reasons[reason] = reasons.get(reason, 0) + 1
    sites = pl.DataFrame(rows, schema={"chrom": pl.String, "pos": pl.Int64, "pos_grch37": pl.Int64, "ref": pl.String,
                                       "alt": pl.String, "transversion": pl.Boolean})
    twice = pl.struct("chrom", "pos").is_duplicated()
    reasons["two markers lift to one position"] = sites.filter(twice).height
    sites = sites.filter(~twice)
    counts.update({f"dropped: {reason}": n for reason, n in sorted(reasons.items())})
    counts["kept"] = sites.height
    counts["kept, transversions"] = int(sites["transversion"].sum())
    return sites, counts


# --------------------------------------------------------------------------- the people


def package_file(package: Path, suffix: str) -> Path:
    """The package's one file with this suffix."""
    found = sorted(package.glob(f"*{suffix}"))
    if len(found) != 1:
        raise FileNotFoundError(f"{package}: expected one {suffix} file, found {len(found)}")
    return found[0]


def read_janno(package: Path) -> pl.DataFrame:
    """The package's people in ``.fam`` order, with the row each has in the ``.bed`` (``fam_index``)."""
    janno = pl.read_csv(package_file(package, ".janno"), separator="\t", infer_schema_length=0, quote_char=None)
    fam = pl.read_csv(package_file(package, ".fam"), separator="\t", has_header=False, infer_schema_length=0,
                      quote_char=None)
    if fam.width == 1:  # a .fam may be separated by spaces
        fam = fam.select(pl.col(fam.columns[0]).str.split(" ").list.get(1).alias("column_2"))
    if janno.height != fam.height or janno["Poseidon_ID"].to_list() != fam[fam.columns[1]].to_list():
        raise ValueError(f"{package.name}: the janno table and the .fam do not list the same people in the same order")
    present = [c for c in JANNO_COLUMNS if c in janno.columns]
    return (
        janno.select(present)
        .with_columns([pl.lit(None, dtype=pl.String).alias(c) for c in JANNO_COLUMNS if c not in present])
        .with_row_index("fam_index")
        .with_columns(
            package=pl.lit(package.name),
            date=pl.col("Date_BC_AD_Median").cast(pl.Int64, strict=False),
            snps=pl.coalesce(pl.col("AADR_SNPs_1240K").cast(pl.Int64, strict=False),
                             pl.col("AADR_SNPs_HO").cast(pl.Int64, strict=False)),
            # The AADR's master id names the person whatever the record is called (Loschbour is I0001.AG,
            # Loschbour.DG and Loschbour_snpAD.DG); where it is missing, the id without its data-type tags.
            person=pl.when(pl.col("Alternative_IDs").is_null() | pl.col("Alternative_IDs").is_in(["", "n/a", ".."]))
            .then(pl.col("Poseidon_ID").str.replace(ID_TAGS, ""))
            .otherwise(pl.col("Alternative_IDs").str.split(";").list.first()),
        )
    )


def choose_sources(janno: pl.DataFrame, rules: SourceRules) -> pl.DataFrame:
    """The people of every defined source, one record per person (the one covering most markers)."""
    eligible = janno.filter(pl.col("AADR_Assessment").is_in(list(rules.assessments)) & (pl.col("snps") >= rules.min_snps))
    chosen = [
        eligible.filter(
            pl.col("Group_Name").str.contains(f"^(?:{source.include})$")
            & pl.col("date").is_between(source.earliest, source.latest)
        )
        .sort("snps", descending=True)
        .unique("person", keep="first", maintain_order=True)
        .with_columns(source=pl.lit(name))
        for name, source in rules.sources.items()
    ]
    return pl.concat(chosen).sort("source", "package", "fam_index")


# --------------------------------------------------------------------------- genotypes and counts


def site_rows(package: Path, sites: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """For each site, its row in this package's ``.bed`` (-1: not there) and whether ``alt`` is the first allele."""
    bim = read_bim(package_file(package, ".bim")).rename({"pos": "pos_grch37", "a1": "bim_a1", "a2": "bim_a2",
                                                           "snp_index": "bim_row"})
    joined = sites.select("chrom", "pos_grch37", "ref", "alt").join(
        bim.select("chrom", "pos_grch37", "bim_a1", "bim_a2", "bim_row").unique(["chrom", "pos_grch37"], keep="none"),
        on=["chrom", "pos_grch37"], how="left", maintain_order="left",
    )
    same_alleles = (
        ((pl.col("bim_a1") == pl.col("alt")) & (pl.col("bim_a2") == pl.col("ref")))
        | ((pl.col("bim_a1") == pl.col("ref")) & (pl.col("bim_a2") == pl.col("alt")))
    ).fill_null(False)
    joined = joined.with_columns(row=pl.when(same_alleles).then(pl.col("bim_row").cast(pl.Int64)).otherwise(-1))
    return joined["row"].to_numpy(), (joined["bim_a1"] == joined["alt"]).fill_null(False).to_numpy()


def read_alt_copies(package: Path, sites: pl.DataFrame, people: np.ndarray, chunk: int = 40_000) -> np.ndarray:
    """Copies of each site's ``alt`` for the people at ``.fam`` rows `people`: sites by people, -1 missing."""
    n_people = read_janno(package).height
    n_markers = read_bim(package_file(package, ".bim")).height
    bed = package_file(package, ".bed")
    row_bytes = (n_people + 3) // 4
    with bed.open("rb") as handle:
        if handle.read(3) != BED_MAGIC:
            raise ValueError(f"{bed.name} is not a marker-major PLINK .bed")
    if bed.stat().st_size != 3 + row_bytes * n_markers:
        raise ValueError(f"{bed.name}: size does not fit {n_markers} markers of {n_people} people")
    data = np.memmap(bed, dtype=np.uint8, mode="r", offset=3, shape=(n_markers, row_bytes))
    rows, alt_is_first = site_rows(package, sites)
    out = np.full((sites.height, len(people)), -1, dtype=np.int8)
    byte_of, shift_of = people // 4, (2 * (people % 4)).astype(np.uint8)
    here = np.flatnonzero(rows >= 0)
    order = here[np.argsort(rows[here], kind="stable")]
    for start in range(0, len(order), chunk):
        part = order[start:start + chunk]
        low, high = int(rows[part[0]]), int(rows[part[-1]]) + 1
        block = np.asarray(data[low:high])[rows[part] - low][:, byte_of]
        copies = FIRST_ALLELE_COPIES[(block >> shift_of) & 3]
        # The .bed counts the .bim's first allele; where that is the site's ref, the alt copies are the rest.
        flip = ~alt_is_first[part]
        copies[flip] = np.where(copies[flip] >= 0, 2 - copies[flip], -1)
        out[part] = copies
    return out


def observed_ploidy(copies: np.ndarray) -> np.ndarray:
    """1 for a person with no heterozygous site (pseudo-haploid), else 2."""
    return np.where((copies == 1).any(axis=0), 2, 1).astype(np.int8)


def source_counts(copies: np.ndarray, ploidy: np.ndarray, members: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per site the source's alternate-allele count and alleles counted; a pseudo-haploid person gives one allele."""
    part = copies[:, members]
    seen = part >= 0
    haploid = (ploidy[members] == 1)[None, :]
    alleles = np.where(haploid, 1, 2)
    alt = np.where(seen, np.where(haploid, part // 2, part), 0)
    return alt.sum(axis=1).astype(np.int32), (seen * alleles).sum(axis=1).astype(np.int32)


@dataclass
class PanelBuild:
    """The panel and what went into it."""

    panel: pl.DataFrame  # chrom, pos, ref, alt and x_<source>, n_<source> per source
    lift_counts: dict[str, int]
    people: pl.DataFrame  # the source people, with their source and observed ploidy


def build_panel(
    packages: list[Path],
    chain: Path,
    fasta: Path,
    rules: SourceRules = SOURCE_DEFINITIONS,
    min_alleles: int = MIN_ALLELES,
) -> PanelBuild:
    """The panel from unpacked Poseidon packages sharing one marker list (the first package's ``.bim`` is lifted)."""
    lifted, lift_counts = lift_sites(package_file(packages[0], ".bim"), chain, fasta)
    # Transversions only from here on. A person's ploidy is read on these sites: a diploid genome is
    # heterozygous at thousands of them.
    sites = lifted.filter(pl.col("transversion")).sort(["chrom", "pos"])
    people = choose_sources(pl.concat([read_janno(p) for p in packages]), rules).with_row_index("column")
    copies = np.full((sites.height, people.height), -1, dtype=np.int8)
    for package in packages:
        mine = people.filter(pl.col("package") == package.name)
        if mine.height:
            copies[:, mine["column"].to_numpy()] = read_alt_copies(
                package, sites, mine["fam_index"].to_numpy().astype(np.int64))
    ploidy = observed_ploidy(copies)
    people = people.with_columns(observed_ploidy=pl.Series(ploidy))
    panel = sites.select("chrom", pl.col("pos").cast(pl.UInt32), "ref", "alt")
    for name in rules.sources:
        alt, alleles = source_counts(copies, ploidy, (people["source"] == name).to_numpy())
        panel = panel.with_columns(pl.Series(f"x_{name}", alt.astype(np.uint16)),
                                   pl.Series(f"n_{name}", alleles.astype(np.uint16)))
    panel = panel.filter(pl.all_horizontal([pl.col(f"n_{name}") >= min_alleles for name in rules.sources]))
    return PanelBuild(panel, lift_counts, people.drop("column"))


def write_panel(panel: pl.DataFrame, path: Path) -> Path:
    """The panel as the file a run reads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    panel.write_parquet(path, compression="zstd", compression_level=19)
    return path
