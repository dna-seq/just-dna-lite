"""Which assembly a non-human sample's file is on, and how its chromosomes are named.

just-vcf names a file's assembly from its `##contig` lengths, and knows the human assemblies only
(`just_vcf.assembly.ASSEMBLY_LENGTHS`, just-vcf 0.1.0). Its authors do not plan to read other species
(their answer, 2026-12-24): a dog's file keeps loading there with its build unknown. Normalization read a
file without a label as GRCh38, so the app names the build itself, here, for the other species of
`species.SPECIES`, and for normalization alone (`normalization.normalize_vcf`):

- `decide_build`: the assembly of a file of a known non-human species, and how it is known
  (`BuildDecision.known_from`): from its header's chromosome lengths, else from the reference file its own
  header names, else from the assembly the sample's details state; else none, with the reason. Never a
  guess, never GRCh38.
- `conflated_contigs` and `rewrite_contigs`: just-vcf reads the bare names `23`, `24`, `25` and `26` as
  PLINK's codes for X, Y, the pseudo-autosomal region and the mitochondrion. A dog, a cow and a horse have
  chromosomes of those names, so a file that names chromosomes by bare numbers has its chromosome 23 merged
  into X. Such a file is read again from a copy that writes those four with a `chr` prefix.
- `chrom_renames`: what the normalized parquet writes as the species' own chromosome name: a name just-vcf
  left its `chr` on (`chr23`, `chrA1`), and a sequence accession of the file's assembly (`NC_058368.1`,
  `CM000001.3`), which just-vcf keeps as written.
- `unmapped_contigs`: the file's contigs that are no chromosome of the species (scaffolds, and names this
  module cannot read), so a file none of whose contigs can be read is refused by name.
- `species_of_header`: the species whose assembly a header's lengths name, so a dog's file saved without a
  species is not read as a person's.

**If just-vcf comes to name these assemblies and keep these contigs**, this file, its calls in
`normalization.py` and `tests/test_species_assemblies.py` go.

The lengths and the accessions are NCBI's, the assembled molecules of each assembly's sequence report
(Datasets API, `https://api.ncbi.nlm.nih.gov/datasets/v2/genome/accession/<accession>/sequence_reports`, read
2026-12-24), autosomes in order, then X, then Y where the assembly has one. Five were compared with UCSC's
`chrom.sizes` (canFam3, canFam4, felCat9, bosTau6, mm10) and agree. The mitochondrion has no length here: its
length says little (CanFam3.1's is 16,727 and UU_Cfam_GSD_1.0's 16,728 in UCSC's copy, absent from NCBI's),
and no label rests on it. Builds are spelled as `species.SPECIES` and the module format spell them.

Two assemblies can share every length a header gives: ARS-UCD2.0 kept ARS-UCD1.2's autosomes and X, sequence
for sequence (the same accessions), and added a Y, so a cow's header without a Y fits both. Then a statement
decides, when it names one of them.
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path
from typing import BinaryIO, Literal, Mapping, Optional, Sequence

from pydantic import BaseModel, ConfigDict

from just_dna_pipelines.species import SPECIES_BY_ID

_DOG = [*(str(n) for n in range(1, 39)), "X", "Y"]
_CAT = ["A1", "A2", "A3", "B1", "B2", "B3", "B4", "C1", "C2", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "F1", "F2",
        "X", "Y"]
_COW = [*(str(n) for n in range(1, 30)), "X", "Y"]
_HORSE = [*(str(n) for n in range(1, 32)), "X", "Y"]
_MOUSE = [*(str(n) for n in range(1, 20)), "X", "Y"]

#: Every chromosome name of a species, bare, autosomes first. The mitochondrion is `MT`, as just-vcf writes it.
CHROMOSOMES: dict[str, tuple[str, ...]] = {
    "canis_lupus_familiaris": tuple(_DOG),
    "felis_catus": tuple(_CAT),
    "bos_taurus": tuple(_COW),
    "equus_caballus": tuple(_HORSE),
    "mus_musculus": tuple(_MOUSE),
}


def _table(names: list[str], lengths: tuple[int, ...]) -> dict[str, int]:
    """Lengths in `names`' order; an assembly without a Y gives one length fewer."""
    return dict(zip(names[: len(lengths)], lengths, strict=True))


#: Species id → assembly → chromosome → length. The accession each was read from is beside it.
ASSEMBLY_LENGTHS: dict[str, dict[str, dict[str, int]]] = {
    "canis_lupus_familiaris": {
        # GCF_014441545.1
        "ROS_Cfam_1.0": _table(_DOG, (
            123313939, 86187811, 92870237, 89007665, 89573405, 78268176, 81039452, 75260524, 62002293, 70361000,
            75541347, 73497294, 64037277, 61043064, 65200600, 62021213, 65471548, 56883407, 55265241, 58896461,
            52140716, 62106979, 53282923, 48838997, 51941001, 40674351, 46248802, 41862212, 42049852, 40414903,
            39518933, 39023732, 31649084, 42263871, 26942268, 31065185, 30932408, 24102048, 127069619, 3937623,
        )),
        # GCF_011100685.1 (UCSC canFam4); no Y
        "UU_Cfam_GSD_1.0": _table(_DOG, (
            123556469, 84979418, 92479059, 89535178, 89562946, 78113029, 81081596, 76405709, 61171909, 70643054,
            74805798, 72970719, 64299765, 61112200, 64676183, 60362399, 65088165, 56472973, 55516201, 58627490,
            51742555, 61573679, 53134997, 48566227, 51730745, 39257614, 46662488, 41733330, 42517134, 40643782,
            39901454, 40225481, 32139216, 42397973, 28051305, 31223415, 30785915, 24803098, 124992030,
        )),
        # GCF_000002285.3 (UCSC canFam3); no Y
        "CanFam3.1": _table(_DOG, (
            122678785, 85426708, 91889043, 88276631, 88915250, 77573801, 80974532, 74330416, 61074082, 69331447,
            74389097, 72498081, 63241923, 60966679, 64190966, 59632846, 64289059, 55844845, 53741614, 58134056,
            50858623, 61439934, 52294480, 47698779, 51628933, 38964690, 45876710, 41182112, 41845238, 40214260,
            39895921, 38810281, 31377067, 42124431, 26524999, 30810995, 30902991, 23914537, 123869142,
        )),
    },
    "felis_catus": {
        # GCF_018350175.1; no Y
        "F.catus_Fca126_mat1.0": _table(_CAT, (
            239367248, 169388855, 140443288, 205367284, 151959158, 148491486, 142168536, 221611373, 158578461,
            115366950, 88083857, 94435393, 95154158, 61876196, 61988844, 41437797, 69239673, 83466477, 127842892,
        )),
        # GCF_000181335.3 (UCSC felCat9); no Y
        "Felis_catus_9.0": _table(_CAT, (
            242100913, 171471747, 143202405, 208212889, 155302638, 149751809, 144528695, 222790142, 161193150,
            117648028, 90186660, 96884206, 96521652, 63494689, 64340295, 44648284, 71664243, 85752456, 130557009,
        )),
    },
    "bos_taurus": {
        # GCF_002263795.3
        "ARS-UCD2.0": _table(_COW, (
            158534110, 136231102, 121005158, 120000601, 120089316, 117806340, 110682743, 113319770, 105454467,
            103308737, 106982474, 87216183, 83472345, 82403003, 85007780, 81013979, 73167244, 65820629, 63449741,
            71974595, 69862954, 60773035, 52498615, 62317253, 42350435, 51992305, 45612108, 45940150, 51098607,
            139009144, 59476289,
        )),
        # GCF_002263795.1 (UCSC bosTau9); no Y. Every length is ARS-UCD2.0's.
        "ARS-UCD1.2": _table(_COW, (
            158534110, 136231102, 121005158, 120000601, 120089316, 117806340, 110682743, 113319770, 105454467,
            103308737, 106982474, 87216183, 83472345, 82403003, 85007780, 81013979, 73167244, 65820629, 63449741,
            71974595, 69862954, 60773035, 52498615, 62317253, 42350435, 51992305, 45612108, 45940150, 51098607,
            139009144,
        )),
        # GCF_000003055.4 (UCSC bosTau6; UMD_3.1.1, GCF_000003055.6, has the same lengths); no Y
        "UMD3.1": _table(_COW, (
            158337067, 137060424, 121430405, 120829699, 121191424, 119458736, 112638659, 113384836, 105708250,
            104305016, 107310763, 91163125, 84240350, 84648390, 85296676, 81724687, 75158596, 66004023, 64057457,
            72042655, 71599096, 61435874, 52530062, 62714930, 42904170, 51681464, 45407902, 46312546, 51505224,
            148823899,
        )),
    },
    "equus_caballus": {
        # GCF_002863925.1; no Y
        "EquCab3.0": _table(_HORSE, (
            188260577, 121350024, 121351753, 109462549, 96759418, 87230776, 100787686, 97563019, 85793548,
            85155674, 61676917, 36992759, 43784481, 94600235, 92851403, 88962352, 80722430, 82641348, 62681739,
            65343332, 58984458, 50928189, 55556184, 48288683, 40282968, 43147642, 40254690, 47348498, 34776120,
            31395959, 26001039, 128206784,
        )),
        # GCF_000002305.2; no Y
        "EquCab2.0": _table(_HORSE, (
            185838109, 120857687, 119479920, 108569075, 99680356, 84719076, 98542428, 94057673, 83561422,
            83980604, 61308211, 33091231, 42578167, 93904894, 91571448, 87365405, 80757907, 82527541, 59975221,
            64166202, 57723302, 49946797, 55726280, 46749900, 39536964, 41866177, 39960074, 46177339, 33672925,
            30062385, 24984650, 124114077,
        )),
    },
    "mus_musculus": {
        # GCF_000001635.27
        "GRCm39": _table(_MOUSE, (
            195154279, 181755017, 159745316, 156860686, 151758149, 149588044, 144995196, 130127694, 124359700,
            130530862, 121973369, 120092757, 120883175, 125139656, 104073951, 98008968, 95294699, 90720763,
            61420004, 169476592, 91455967,
        )),
        # GCF_000001635.20 (UCSC mm10; GRCm38.p6, GCF_000001635.26, has the same lengths)
        "GRCm38": _table(_MOUSE, (
            195471971, 182113224, 160039680, 156508116, 151834684, 149736546, 145441459, 129401213, 124595110,
            130694993, 122082543, 120129022, 120421639, 124902244, 104043685, 98207768, 94987271, 90702639,
            61431566, 171031299, 91744698,
        )),
    },
}

#: Chromosomes whose length must match an assembly, and none contradict it, before it is named: just-vcf's
#: own floor (`just_vcf.assembly.MIN_MATCHING_CONTIGS`), for the same reason.
MIN_MATCHING_CONTIGS = 3

#: The bare names just-vcf maps to another chromosome (`just_vcf.schema.CONTIG_ALIASES`, PLINK's codes).
PLINK_CODES: dict[str, str] = {"23": "X", "24": "Y", "25": "XY", "26": "MT"}

MITOCHONDRION = "MT"

# Each assembly's sequence accessions, GenBank then RefSeq, as runs in the order of its chromosomes (the
# table's, then the mitochondrion where the report lists one): `CM000001.3x39` is CM000001.3 to CM000039.3.
# From the same NCBI sequence reports as the lengths. A file aligned to NCBI's FASTA names its contigs so
# (`NC_058368.1` is the cat's A1 on F.catus_Fca126_mat1.0), in the header, on the rows, or both.
_ACCESSION_RUNS: dict[str, dict[str, tuple[str, ...]]] = {
    "canis_lupus_familiaris": {
        "ROS_Cfam_1.0": ("CM025100.1x40", "NC_051805.1x40"),
        "UU_Cfam_GSD_1.0": ("CM021962.1x39", "NC_049222.1x39"),
        "CanFam3.1": ("CM000001.3x39 U96639.2x1", "NC_006583.3x39 NC_002008.4x1"),
    },
    "felis_catus": {
        "F.catus_Fca126_mat1.0": ("CM031412.1x18 CM031411.1x1 U20753.1x1", "NC_058368.1x19 NC_001700.1x1"),
        "Felis_catus_9.0": ("CM001378.3x19 U20753.1x1", "NC_018723.3x19 NC_001700.1x1"),
    },
    "bos_taurus": {
        "ARS-UCD2.0": ("CM008168.2x30 CP128563.1x1 AY526085.1x1", "NC_037328.1x30 NC_082638.1x1 NC_006853.1x1"),
        "ARS-UCD1.2": ("CM008168.2x30 AY526085.1x1", "NC_037328.1x30 NC_006853.1x1"),
        "UMD3.1": ("GK000001.2x30 AY526085.1x1", "AC_000158.1x30 NC_006853.1x1"),
    },
    "equus_caballus": {
        "EquCab3.0": ("CM009148.1x32 X79547.1x1", "NC_009144.3x32 NC_001640.1x1"),
        "EquCab2.0": ("CM000377.2x32 X79547.1x1", "NC_009144.2x32 NC_001640.1x1"),
    },
    "mus_musculus": {
        "GRCm39": ("CM000994.3x21 AY172335.1x1",
                   "NC_000067.7x1 NC_000068.8x1 NC_000069.7x17 NC_000086.8x2 NC_005089.1x1"),
        "GRCm38": ("CM000994.2x21 AY172335.1x1",
                   "NC_000067.6x1 NC_000068.7x1 NC_000069.6x17 NC_000086.7x2 NC_005089.1x1"),
    },
}

# NCBI's assembly accession numbers (GCA_ and GCF_ share them), for a reference file named after one.
_ASSEMBLY_ACCESSIONS: dict[str, str] = {
    "014441545": "ROS_Cfam_1.0", "011100685": "UU_Cfam_GSD_1.0", "000002285": "CanFam3.1",
    "018350175": "F.catus_Fca126_mat1.0", "000181335": "Felis_catus_9.0",
    "000003055": "UMD3.1", "002863925": "EquCab3.0", "000002305": "EquCab2.0",
}

# UCSC's names for the same assemblies, as a reference file is often called (`canFam3.fa`). bosTau6 and bosTau8
# (UMD3.1 and 3.1.1) have UMD3.1's chromosome lengths.
_UCSC_NAMES: dict[str, str] = {
    "canfam3": "CanFam3.1", "canfam4": "UU_Cfam_GSD_1.0",
    "felcat9": "Felis_catus_9.0",
    "bostau9": "ARS-UCD1.2", "bostau8": "UMD3.1", "bostau6": "UMD3.1",
    "equcab3": "EquCab3.0", "equcab2": "EquCab2.0",
    "mm39": "GRCm39", "mm10": "GRCm38",
}

_RUN = re.compile(r"^([A-Z]+_?)(\d+)\.(\d+)x(\d+)$")


def _expand(runs: str) -> list[str]:
    found: list[str] = []
    for token in runs.split():
        prefix, first, version, count = _RUN.match(token).groups()  # type: ignore[union-attr]
        found.extend(f"{prefix}{int(first) + step:0{len(first)}d}.{version}" for step in range(int(count)))
    return found


def _accessions() -> dict[str, dict[str, dict[str, str]]]:
    table: dict[str, dict[str, dict[str, str]]] = {}
    for species_id, builds in _ACCESSION_RUNS.items():
        for build, kinds in builds.items():
            order = [*ASSEMBLY_LENGTHS[species_id][build], MITOCHONDRION]
            names: dict[str, str] = {}
            for runs in kinds:
                names.update(zip(_expand(runs), order))
            table.setdefault(species_id, {})[build] = names
    return table


#: Species id → assembly → sequence accession (with its version) → chromosome.
ACCESSIONS: dict[str, dict[str, dict[str, str]]] = _accessions()

Outcome = Literal["inferred", "stated", "ambiguous", "no_contig_lengths", "too_few", "conflicting",
                  "statements_disagree", "not_a_table_species"]
#: How a file's assembly came to be known: from its header's chromosome lengths; from the reference file its
#: caller's command line or `##reference` line names; or from the sample's details alone, the user's word.
KnownFrom = Literal["contig_lengths", "caller_reference", "declared"]

KNOWN_FROM_WORDS: dict[str, str] = {
    "contig_lengths": "detected from the file's chromosome lengths",
    "caller_reference": "read from the reference file the file's own header names",
    "declared": "declared in the sample's details, not detected from the file",
}


class BuildDecision(BaseModel):
    """The assembly a non-human file is on, or why none is named. Truthy only with a label."""

    model_config = ConfigDict(frozen=True)

    label: Optional[str]
    known_from: Optional[KnownFrom] = None
    outcome: Outcome
    reason: str
    fitting: tuple[str, ...] = ()
    """The assemblies no header length contradicts, where there are several."""

    def __bool__(self) -> bool:
        return self.label is not None


def bare_name(name: str) -> str:
    """A contig name without a `chr` prefix, whatever its case; `M` is `MT`."""
    bare = name[3:] if name[:3].lower() == "chr" else name
    return MITOCHONDRION if bare in ("M", MITOCHONDRION) else bare


def has_table(species_id: Optional[str]) -> bool:
    """Whether this module knows the species' assemblies (a known non-human species)."""
    return species_id in ASSEMBLY_LENGTHS


def chromosome_of(species_id: str, name: str, build: Optional[str] = None) -> Optional[str]:
    """The chromosome of the species a contig name means (`MT` for its mitochondrion), or None.

    By its own name, with or without `chr`, or by a sequence accession with its version, of `build` when given
    and else of any assembly of the species (one accession never names two chromosomes). A scaffold, a name
    of another species and an accession of another version name nothing.
    """
    bare = bare_name(name)
    if bare == MITOCHONDRION or bare in CHROMOSOMES[species_id]:
        return bare
    tables = ACCESSIONS[species_id]
    for names in ([tables[build]] if build in tables else tables.values()):
        if name in names:
            return names[name]
    return None


def _header_lengths(species_id: str, header_contigs: Sequence[Mapping]) -> dict[str, set[int]]:
    lengths: dict[str, set[int]] = {}
    for contig in header_contigs:
        chrom = chromosome_of(species_id, str(contig["name"]))
        if chrom is not None and chrom != MITOCHONDRION and contig.get("length") is not None:
            lengths.setdefault(chrom, set()).add(int(contig["length"]))
    return lengths


def _fit(table: Mapping[str, int], lengths: Mapping[str, set[int]]) -> Optional[int]:
    """How many of the header's chromosomes have this assembly's length, or None when one contradicts it.

    A header chromosome the assembly does not have (a Y beside an assembly without one) says nothing of it.
    """
    matched = 0
    for chrom, seen in lengths.items():
        if chrom not in table:
            continue
        if seen != {table[chrom]}:
            return None
        matched += 1
    return matched


def build_named_in(species_id: str, text: Optional[str]) -> Optional[str]:
    """The one assembly of the species that `text` names (a reference file's path), or None.

    By the assembly's own label, whatever its case, by NCBI's assembly accession (`GCA_000002285.2`), or by
    UCSC's name for it (`canFam3`, `mm10`). A text that names two assemblies names none; ARS-UCD1.2 and
    ARS-UCD2.0 share an accession number, so only their labels tell them apart.
    """
    if not text or not has_table(species_id):
        return None
    lowered = text.lower()
    tables = ASSEMBLY_LENGTHS[species_id]
    found = {build for build in tables if build.lower() in lowered}
    found |= {build for number, build in _ASSEMBLY_ACCESSIONS.items()
              if build in tables and re.search(rf"gc[af]_{number}\b", lowered)}
    found |= {build for name, build in _UCSC_NAMES.items()
              if build in tables and re.search(rf"(?<![a-z0-9]){name}(?![0-9])", lowered)}
    return next(iter(found)) if len(found) == 1 else None


def decide_build(
    species_id: str,
    header_contigs: Sequence[Mapping],
    stated: Optional[str] = None,
    caller_reference: Optional[str] = None,
) -> BuildDecision:
    """The assembly of a file of `species_id` (one `has_table` knows), and how it is known.

    `header_contigs` is just-vcf's facet field (`name`, `length`, `md5`); `stated` the assembly the sample's
    details give; `caller_reference` the header's own words about its reference (`reference_statements`).

    The header's lengths decide where they can (`contig_lengths`): one assembly whose lengths match at least
    `MIN_MATCHING_CONTIGS` chromosomes and none contradicts, or, of several such, the one that matches the
    most chromosomes. Lengths that fit no assembly are refused whatever else is said: never the stated
    assembly, nor the nearest.

    Where the lengths cannot decide (none in the header, too few, or assemblies that match equally, a cow's
    header without a Y), the two statements do, each only as one of the candidates the lengths leave: the
    assembly the reference file's name gives (`caller_reference`), and the one the details state (`declared`).
    Where both speak and disagree the file is refused, naming both.
    """
    if not has_table(species_id):
        return BuildDecision(label=None, outcome="not_a_table_species", reason=f"no assembly table for {species_id}")
    tables = ASSEMBLY_LENGTHS[species_id]
    known = ", ".join(tables)
    lengths = _header_lengths(species_id, header_contigs)
    candidates: tuple[str, ...] = tuple(tables)
    why_open = "the header gives no chromosome length"
    if lengths:
        fits = {build: count for build, table in tables.items() if (count := _fit(table, lengths)) is not None and count}
        if not fits and len(lengths) < MIN_MATCHING_CONTIGS:
            # One or two lengths that match nothing are too little to say the file is on no assembly we know,
            # and too little to name one; no statement is taken against a length that contradicts it.
            return BuildDecision(
                label=None, outcome="too_few",
                reason=f"the header gives the length of only {len(lengths)} chromosome(s) "
                       f"({', '.join(sorted(lengths))}), too few to tell the assembly ({MIN_MATCHING_CONTIGS} are "
                       f"needed), and no assembly of {known} has a chromosome of that length",
            )
        if not fits:
            return BuildDecision(
                label=None, outcome="conflicting", reason=f"the header's chromosome lengths fit none of {known}",
            )
        best = max(fits.values())
        leading = tuple(build for build, count in fits.items() if count == best)
        if best >= MIN_MATCHING_CONTIGS and len(leading) == 1:
            overruled = [
                f"{said} {other}" for said, other in (
                    ("the sample's details state", stated if stated in tables else None),
                    ("the reference file the header names is", build_named_in(species_id, caller_reference)),
                ) if other is not None and other != leading[0]
            ]
            return BuildDecision(
                label=leading[0], known_from="contig_lengths", outcome="inferred",
                reason=f"{best} chromosome length(s) match {leading[0]} and none contradicts it"
                       + (f"; {' and '.join(overruled)}, which the file's own lengths overrule" if overruled else ""),
            )
        candidates = leading
        why_open = (
            f"the header's chromosome lengths fit {' and '.join(leading)} alike" if best >= MIN_MATCHING_CONTIGS
            else f"only {best} chromosome length(s) match an assembly ({MIN_MATCHING_CONTIGS} are needed)"
        )
    from_reference = build_named_in(species_id, caller_reference)
    declared = stated if stated in tables else None
    if from_reference and declared and from_reference != declared:
        return BuildDecision(
            label=None, outcome="statements_disagree", fitting=candidates if lengths else (),
            reason=f"{why_open}; the file's header names the reference {from_reference} and the sample's "
                   f"details state {declared}",
        )
    for label, known_from, said in (
        (from_reference, "caller_reference", "the reference file the header names is"),
        (declared, "declared", "the sample's details state"),
    ):
        if label is not None and label in candidates:
            return BuildDecision(
                label=label, known_from=known_from, outcome="stated", fitting=candidates if lengths else (),
                reason=f"{why_open}; {said} {label}",
            )
    outcome: Outcome = "no_contig_lengths" if not lengths else ("ambiguous" if len(candidates) > 1 and best >= MIN_MATCHING_CONTIGS else "too_few")
    return BuildDecision(
        label=None, outcome=outcome, fitting=candidates if lengths else (),
        reason=f"{why_open}, the header names no reference file by an assembly's name, and the sample's "
               f"details state none of {', '.join(candidates)}",
    )


def species_of_header(header_contigs: Sequence[Mapping]) -> Optional[tuple[str, str]]:
    """The non-human species and assembly a header's lengths name, or None: `(species id, assembly)`.

    Asked of a file whose sample is human or of no stated species and whose header just-vcf could not label.
    Only lengths count; a header that fits two assemblies of one species names the species with the first.
    """
    for species_id in ASSEMBLY_LENGTHS:
        decision = decide_build(species_id, header_contigs)
        if decision.outcome == "inferred" and decision.label:
            return species_id, decision.label
        if decision.outcome == "ambiguous":
            return species_id, decision.fitting[0]
    return None


def conflated_contigs(species_id: str, contig_map: Sequence[Mapping]) -> dict[str, str]:
    """The file's contig names that just-vcf gave another chromosome's name: source name → the name it got.

    `contig_map` is just-vcf's facet field (every source name seen on a row, with its canonical `chrom`). A
    source name is conflated when it is a chromosome of the species and its `chrom` is neither that name nor
    the source's own spelling: `23` read as `X`. Its rows cannot be told from the real X's afterwards, so the
    file is read again from a copy that names them apart (`rewrite_contigs`).
    """
    if not has_table(species_id):
        return {}
    known = set(CHROMOSOMES[species_id])
    return {
        str(entry["source"]): str(entry["chrom"])
        for entry in contig_map
        if (bare := bare_name(str(entry["source"]))) in known and entry["chrom"] not in (bare, entry["source"])
    }


def contigs_to_rewrite(species_id: str, contig_map: Sequence[Mapping]) -> list[str]:
    """The file's contig names to write with `chr` before it is read for the species.

    Those just-vcf merges into another chromosome (`conflated_contigs`), and every bare number past the human ones: it
    keeps a dog's `27` as `27` and the reference's `chr27` as `chr27`, so the lift found no such chromosome and left all
    its rows behind (a public dog file, 2026-12-29: chromosomes 27 to 38, with SOD1 and VWF on them).
    """
    if not has_table(species_id):
        return []
    known = set(CHROMOSOMES[species_id])
    sources = {str(entry["source"]) for entry in contig_map}
    past_human = {name for name in sources if name in known and name.isdigit() and int(name) > 22}
    return sorted(past_human | set(conflated_contigs(species_id, contig_map)))


class NotATextVcf(ValueError):
    """The file is a BCF: binary, so its header and contig names cannot be read or rewritten as text."""


def _open_text(vcf_path: Path) -> BinaryIO:
    """The file's lines, unpacked where it is gzip or BGZF; raises `NotATextVcf` for a BCF.

    A BCF is BGZF-wrapped, so on disk it starts with gzip's magic like a `.vcf.gz`: what tells them apart is
    the first bytes of the unpacked stream (`BCF`), read here before anything is copied.
    """
    with vcf_path.open("rb") as probe:
        packed = probe.read(2) == b"\x1f\x8b"
    handle: BinaryIO = gzip.open(vcf_path, "rb") if packed else vcf_path.open("rb")  # type: ignore[assignment]
    if handle.read(3) == b"BCF":
        handle.close()
        raise NotATextVcf(
            f"{vcf_path.name} is a BCF, a binary file: its header and chromosome names cannot be read or "
            f"rewritten as text. Convert it first (`bcftools view -Oz`) and add the VCF"
        )
    handle.seek(0)
    return handle


def rewrite_contigs(vcf_path: Path, out_path: Path, names: Sequence[str]) -> Path:
    """Copy a VCF to `out_path` (plain text) with each contig of `names` prefixed `chr`, header and rows.

    just-vcf leaves `chr23` alone where it reads a bare `23` as X, so the copy's chromosomes stay apart and
    `chrom_renames` cuts the prefix again. One pass, line by line; the copy is as large as the file unpacked.
    A BCF is refused (`NotATextVcf`), before anything is written.
    """
    wanted = {name.encode() for name in names}
    with _open_text(vcf_path) as source:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("wb") as copy:
            for line in source:
                if line.startswith(b"##contig=<ID="):
                    name = re.split(rb"[,>]", line[13:], maxsplit=1)[0]
                    if name in wanted:
                        line = b"##contig=<ID=chr" + line[13:]
                elif not line.startswith(b"#") and line.split(b"\t", 1)[0] in wanted:
                    line = b"chr" + line
                copy.write(line)
    return out_path


# Where a variant caller's own header line names the reference it called against: which lines are a caller's,
# and which of its arguments is the reference. Only these are read. A line of any other tool (an annotation
# against `CanFam3.1_dbsnp.vcf.gz`, a liftover's chain) says nothing of the assembly the calls are on.
_VALUE = r"""(?:\s+|=)["']?([^\s"'>,]+)"""
_CALLER_REFERENCE: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    # GATK 4 (`--reference`, `-R`) and GATK 3 (`reference_sequence=`).
    (re.compile(r"^##GATKCommandLine", re.IGNORECASE),
     re.compile(rf"(?:--reference|(?<![\w-])-R|reference_sequence){_VALUE}")),
    # bcftools and samtools, their calling commands only: `mpileup -f`, `call` (which takes no reference).
    (re.compile(r"^##(?:bcftools|samtools)\w*Command=\s*(?:mpileup|call)\b", re.IGNORECASE),
     re.compile(rf"(?:--fasta-ref|(?<![\w-])-f){_VALUE}")),
    (re.compile(r"^##commandline=.*\bfreebayes\b", re.IGNORECASE),
     re.compile(rf"(?:--fasta-reference|(?<![\w-])-f){_VALUE}")),
    (re.compile(r"^##\w*commandline\w*=.*\bdeepvariant\b|^##DeepVariant\w*Command", re.IGNORECASE),
     re.compile(rf"--ref{_VALUE}")),
    (re.compile(r"^##DRAGENCommandLine", re.IGNORECASE),
     re.compile(rf"(?:--ref-dir|(?<![\w-])-r){_VALUE}")),
)
_CONTIG_ID = re.compile(r"[<,]ID=([^,>]+)")
_CONTIG_LENGTH = re.compile(r"[<,]length=(\d+)", re.IGNORECASE)
_REFERENCE_LINE = re.compile(r"^##reference=(.+)$", re.IGNORECASE)


def reference_arguments(header_lines: Sequence[str]) -> list[str]:
    """The reference each header line names, for the lines that can: `##reference=`, and the reference argument
    of a known caller's command line (`_CALLER_REFERENCE`). Every other line gives nothing."""
    found: list[str] = []
    for line in header_lines:
        stated = _REFERENCE_LINE.match(line.strip())
        if stated:
            found.append(stated.group(1).strip())
            continue
        for is_caller, argument in _CALLER_REFERENCE:
            if is_caller.search(line):
                found.extend(argument.findall(line))
                break
    return found


def reference_statements(vcf_path: Path, limit: int = 200_000) -> str:
    """The references a text VCF's header names (`reference_arguments`), one per line. just-vcf's facet
    withholds these paths (`<file>`), so the header is read here; it ends at the first record or after
    `limit` lines. `""` for a BCF or a header that names none.
    """
    return "\n".join(reference_arguments(_header_lines(vcf_path, limit)))


def _header_lines(vcf_path: Path, limit: int) -> list[str]:
    """The `##` lines a text VCF opens with; none for a BCF, or a file that is no VCF."""
    lines: list[str] = []
    try:
        source = _open_text(vcf_path)
    except NotATextVcf:
        return lines
    with source:
        for count, line in enumerate(source):
            if not line.startswith(b"##") or count >= limit:
                break
            lines.append(line.decode("utf-8", "replace"))
    return lines


def species_in_file(vcf_path: Path, limit: int = 200_000) -> Optional[str]:
    """The id of the species, other than human, whose assembly the file's header names by its chromosomes' lengths
    (`species_of_header`); None when it names none of them. Read from the header alone, before the file is normalized."""
    contigs = []
    for line in _header_lines(vcf_path, limit):
        name, length = _CONTIG_ID.search(line), _CONTIG_LENGTH.search(line)
        if line.startswith("##contig=<") and name and length:
            contigs.append({"name": name.group(1), "length": int(length.group(1))})
    named = species_of_header(contigs)
    return named[0] if named else None


def chrom_renames(species_id: str, chroms: Sequence[str], build: Optional[str] = None) -> dict[str, str]:
    """The parquet `chrom` values to write as the species' chromosome: a name just-vcf left its prefix on
    (`chr23`, `chrA1`), and a sequence accession of `build` (`NC_058368.1`)."""
    if not has_table(species_id):
        return {}
    return {
        chrom: found for chrom in chroms
        if (found := chromosome_of(species_id, chrom, build)) is not None and found != chrom
    }


def unmapped_contigs(species_id: str, chroms: Sequence[str], build: Optional[str] = None) -> list[str]:
    """The file's contigs that are no chromosome of the species on `build`, sorted: scaffolds, and the names
    this module cannot read (an accession of another version, another naming scheme)."""
    return sorted(chrom for chrom in chroms if chromosome_of(species_id, chrom, build) is None)


def analysis_build(species_id: Optional[str]) -> Optional[str]:
    """The one build a species is analysed on: its newest, the first of `species.SPECIES`' assemblies (Anton,
    2026-12-24: one build per species, older files converted to it). None for a species without a table."""
    return SPECIES_BY_ID[species_id].assemblies[0] if species_id is not None and has_table(species_id) else None


def same_sequences(species_id: str, build: str) -> bool:
    """Whether every chromosome of `build` is, sequence for sequence, a chromosome of the species' analysis
    build: the same GenBank and RefSeq accessions, version included. ARS-UCD1.2 is so within ARS-UCD2.0 (which
    added a Y), and no other pair. A file on such a build is on the analysis build's coordinates already."""
    target = analysis_build(species_id)
    if target is None or build == target or build not in ACCESSIONS[species_id]:
        return False
    newer = ACCESSIONS[species_id][target]
    return all(newer.get(accession) == chrom
               for accession, chrom in ACCESSIONS[species_id][build].items() if chrom != MITOCHONDRION)


def known_builds(species_id: Optional[str]) -> tuple[str, ...]:
    """The assemblies a sample of this species can be analysed on: the table's, which are `species.SPECIES`'."""
    return tuple(ASSEMBLY_LENGTHS.get(species_id or "", {}))


def vocabulary_gaps() -> dict[str, set[str]]:
    """Per species, the assemblies `species.SPECIES` lists and this table lacks, or the reverse; empty when the
    two agree. A test holds it empty for every species with a table, so neither list drifts."""
    gaps: dict[str, set[str]] = {}
    for species_id, tables in ASSEMBLY_LENGTHS.items():
        listed = set(SPECIES_BY_ID[species_id].assemblies)
        if listed != set(tables):
            gaps[species_id] = listed ^ set(tables)
    return gaps
