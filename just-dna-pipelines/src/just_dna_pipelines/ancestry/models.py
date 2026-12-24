"""The ancestry models this app can run, as a list of entries rather than branches in code (RM23).

Each entry says what the model is, in words for a reader, what its groups are called, where its reference
data comes from, which files a run needs on this machine and what its answer does not mean. A new model is a
new entry here plus its function in ``compute.RUNNERS``.

Nothing here reads a genome.
"""

from typing import Literal

from pydantic import BaseModel, Field

ModelKind = Literal["population", "mixture"]


class Group(BaseModel):
    """One label a model can give, with the name a reader sees, and the broad group it belongs to where the model
    knows it (a fine population's, or a broad group's own id); None for a group the model places nowhere (gnomAD's,
    whose groups are not regions). The UI groups and colours a list by it."""

    id: str
    name: str
    region: str | None = None


class Reference(BaseModel):
    """The reference data a model was made from."""

    name: str
    licence: str
    source: str


class Artefact(BaseModel):
    """A file a run needs under ``<cache>/ancestry/<model>/``, with the size and hash it must have."""

    filename: str
    size_bytes: int
    sha256: str
    description: str


class AncestryModel(BaseModel):
    """One ancestry model."""

    id: str = Field(description="Stable key used in ancestry.json, the CLI and the API.")
    title: str
    description: str = Field(description="One paragraph for a reader.")
    kind: ModelKind
    version: int = Field(description="Raised when the same file would now get a different answer.")
    groups: tuple[Group, ...]
    reference: Reference
    artefacts: tuple[Artefact, ...] = ()
    caveats: tuple[str, ...] = Field(description="Plain sentences shown wherever the result is shown.")


# --- labels ------------------------------------------------------------------------------------

#: just-prs's superpopulation codes (its consensus over the 1000 Genomes and HGDP + 1000 Genomes panels).
SUPERPOPULATIONS: tuple[Group, ...] = (
    Group(id="AFR", name="African"),
    Group(id="AMR", name="American"),
    Group(id="EAS", name="East Asian"),
    Group(id="EUR", name="European"),
    Group(id="SAS", name="South Asian"),
)

#: The broad groups of the HGDP + 1000 Genomes panel.
BROAD_GROUPS: tuple[Group, ...] = (
    Group(id="AFR", name="African"),
    Group(id="AMR", name="American"),
    Group(id="CSA", name="Central and South Asian"),
    Group(id="EAS", name="East Asian"),
    Group(id="EUR", name="European"),
    Group(id="MID", name="Middle Eastern and North African"),
)

#: Panel populations reported under another label. HGDP and 1000 Genomes sampled four populations twice, and a
#: classifier tells the two projects apart instead of the people (docs/ancestry/panel_classifier.md, "A warning
#: inside the panel"); CEU and GBR cannot be told apart at the panel's sites (Fst 0.0003).
LABEL_MERGES: dict[str, str] = {
    "Yoruba": "YRI",
    "Japanese": "JPT",
    "Tuscan": "TSI",
    "Dai": "CDX",
    "CEU": "CEU_GBR",
    "GBR": "CEU_GBR",
}

#: Every label the fine model can give (after `LABEL_MERGES`), by broad group, with a reader's name. The model
#: file must hold exactly the populations these come from: `fine.fit_fine_model` refuses any other panel.
FINE_POPULATIONS: dict[str, tuple[Group, ...]] = {
    "AFR": (
        Group(id="ACB", name="African Caribbean in Barbados"),
        Group(id="ASW", name="African ancestry in the south-west of the United States"),
        Group(id="BantuKenya", name="Bantu speakers in Kenya (HGDP)"),
        Group(id="BantuSouthAfrica", name="Bantu speakers in South Africa (HGDP)"),
        Group(id="ESN", name="Esan in Nigeria"),
        Group(id="GWD", name="Gambian in the Western Division, The Gambia"),
        Group(id="LWK", name="Luhya in Webuye, Kenya"),
        Group(id="MSL", name="Mende in Sierra Leone"),
        Group(id="Mandenka", name="Mandenka in Senegal (HGDP)"),
        Group(id="YRI", name="Yoruba in Nigeria (1000 Genomes and HGDP)"),
    ),
    "AMR": (
        Group(id="CLM", name="Colombian in Medellin, Colombia"),
        Group(id="Colombian", name="Indigenous Colombian (HGDP)"),
        Group(id="Karitiana", name="Karitiana in Brazil (HGDP)"),
        Group(id="MXL", name="Mexican ancestry in Los Angeles, United States"),
        Group(id="Maya", name="Maya in Mexico (HGDP)"),
        Group(id="PEL", name="Peruvian in Lima, Peru"),
        Group(id="PUR", name="Puerto Rican in Puerto Rico"),
        Group(id="Pima", name="Pima in Mexico (HGDP)"),
        Group(id="Surui", name="Surui in Brazil (HGDP)"),
    ),
    "CSA": (
        Group(id="BEB", name="Bengali in Bangladesh"),
        Group(id="Balochi", name="Balochi in Pakistan (HGDP)"),
        Group(id="Brahui", name="Brahui in Pakistan (HGDP)"),
        Group(id="Burusho", name="Burusho in Pakistan (HGDP)"),
        Group(id="GIH", name="Gujarati Indian in Houston, United States"),
        Group(id="Hazara", name="Hazara in Pakistan (HGDP)"),
        Group(id="ITU", name="Indian Telugu in the United Kingdom"),
        Group(id="Kalash", name="Kalash in Pakistan (HGDP)"),
        Group(id="Makrani", name="Makrani in Pakistan (HGDP)"),
        Group(id="PJL", name="Punjabi in Lahore, Pakistan"),
        Group(id="Pathan", name="Pathan in Pakistan (HGDP)"),
        Group(id="STU", name="Sri Lankan Tamil in the United Kingdom"),
        Group(id="Sindhi", name="Sindhi in Pakistan (HGDP)"),
    ),
    "EAS": (
        Group(id="CDX", name="Dai in Xishuangbanna, China (1000 Genomes and HGDP)"),
        Group(id="CHB", name="Han Chinese in Beijing, China"),
        Group(id="CHS", name="Southern Han Chinese"),
        Group(id="Cambodian", name="Cambodian (HGDP)"),
        Group(id="Daur", name="Daur in China (HGDP)"),
        Group(id="Han", name="Han Chinese (HGDP)"),
        Group(id="Hezhen", name="Hezhen in China (HGDP)"),
        Group(id="JPT", name="Japanese (1000 Genomes and HGDP)"),
        Group(id="KHV", name="Kinh in Ho Chi Minh City, Vietnam"),
        Group(id="Lahu", name="Lahu in China (HGDP)"),
        Group(id="Miao", name="Miao in China (HGDP)"),
        Group(id="Mongola", name="Mongolian in China (HGDP)"),
        Group(id="Naxi", name="Naxi in China (HGDP)"),
        Group(id="Oroqen", name="Oroqen in China (HGDP)"),
        Group(id="She", name="She in China (HGDP)"),
        Group(id="Tu", name="Tu in China (HGDP)"),
        Group(id="Tujia", name="Tujia in China (HGDP)"),
        Group(id="Uygur", name="Uygur in China (HGDP)"),
        Group(id="Xibo", name="Xibo in China (HGDP)"),
        Group(id="Yakut", name="Yakut in Siberia (HGDP)"),
        Group(id="Yi", name="Yi in China (HGDP)"),
    ),
    "EUR": (
        Group(id="Adygei", name="Adygei in the Caucasus (HGDP)"),
        Group(id="Basque", name="Basque in France (HGDP)"),
        Group(id="CEU_GBR", name="North-western European (Utah residents of northern and western European "
                                 "ancestry, and British in England and Scotland)"),
        Group(id="FIN", name="Finnish in Finland"),
        Group(id="French", name="French (HGDP)"),
        Group(id="IBS", name="Iberian populations in Spain"),
        Group(id="Italian", name="Italian from Bergamo (HGDP)"),
        Group(id="Orcadian", name="Orcadian in Orkney (HGDP)"),
        Group(id="Russian", name="Russian (HGDP)"),
        Group(id="Sardinian", name="Sardinian (HGDP)"),
        Group(id="TSI", name="Tuscan in Italy (1000 Genomes and HGDP)"),
    ),
    "MID": (
        Group(id="Bedouin", name="Bedouin in the Negev (HGDP)"),
        Group(id="Druze", name="Druze (HGDP)"),
        Group(id="Mozabite", name="Mozabite in Algeria (HGDP)"),
        Group(id="Palestinian", name="Palestinian (HGDP)"),
    ),
}

#: gnomAD v4.1's genetic-ancestry groups the mixture is fitted over. A share is "like gnomAD's group", never more.
GNOMAD_GROUPS: tuple[Group, ...] = (
    Group(id="afr", name="like gnomAD's African and African American group"),
    Group(id="amr", name="like gnomAD's Admixed American group"),
    Group(id="asj", name="like gnomAD's Ashkenazi Jewish group"),
    Group(id="eas", name="like gnomAD's East Asian group"),
    Group(id="fin", name="like gnomAD's Finnish group"),
    Group(id="mid", name="like gnomAD's Middle Eastern group"),
    Group(id="nfe", name="like gnomAD's non-Finnish European group"),
    Group(id="sas", name="like gnomAD's South Asian group"),
)

#: The sentence every served mixture result carries (the maintainer's condition for showing it at all).
MIXTURE_READING = (
    "Each share says how much of this genome's allele frequencies fit gnomAD's group of that name best. It is "
    "\"like gnomAD's group\", never evidence of that ancestry: gnomAD has eight coarse groups, and a person from "
    "a population it lacks is fitted as a mixture of the nearest ones."
)

#: The sentence a population result carries when the sample lies far from every population centre.
NOT_CLOSE_READING = (
    "This genome is not close to any population in the panel: it lies further from every population's centre "
    "than 95 % of the panel's own people do when held out. Its population may not be in the panel, or the file "
    "was made differently from the panel's. The list names the nearest panel populations, not where the person "
    "is from, and its probabilities say only which of them is nearest."
)

#: The three sources of the ancient mixture, as the panel's columns name them.
ANCIENT_SOURCES: tuple[Group, ...] = (
    Group(id="whg", name="Western hunter-gatherers"),
    Group(id="farmer", name="Early farmers"),
    Group(id="steppe", name="Steppe herders"),
)

#: What a share of the ancient mixture means. Shown with every such result.
ANCIENT_READING = (
    "A share says how much of the genome resembles ancient people of that group. The shares describe "
    "populations of 5,000 to 9,000 years ago, not recent family."
)

#: Why a genome outside the model gets no shares.
ANCIENT_OUTSIDE_REASON = (
    "This model describes ancestry in Europe. Your genome is too different from any mixture of its three "
    "sources for the numbers to mean anything."
)

#: Shown with the shares when a source is at zero.
ANCIENT_EDGE_NOTE = (
    "One of the three sources is at zero, which usually means ancestry this model has no source for (for "
    "example from the Caucasus or the Near East). Read the shares with caution."
)


# --- the models --------------------------------------------------------------------------------

SUPERPOPULATION = AncestryModel(
    id="superpopulation",
    title="Continental group",
    description=(
        "Places the genome among the people of two public reference panels (1000 Genomes, and HGDP with 1000 "
        "Genomes) and names the continental group of its nearest neighbours. This is the call the reports "
        "already use to say whether a study's population includes the reader's."
    ),
    kind="population",
    version=1,
    groups=tuple(group.model_copy(update={"region": group.id}) for group in SUPERPOPULATIONS),
    reference=Reference(
        name="1000 Genomes, and HGDP + 1000 Genomes (just-prs's reference panels)",
        licence="The panels' own terms; fetched by just-prs",
        source="https://huggingface.co/datasets/just-dna-seq/pgs-catalog",
    ),
    caveats=(
        "Five continental groups only; a person of mixed or other ancestry gets the nearest one or no call.",
        "It says which reference people the genome resembles, not where anyone's ancestors lived.",
    ),
)

FINE_POPULATION = AncestryModel(
    id="fine_population",
    title="Nearest reference populations",
    description=(
        "Reads the genome at the 51,802 sites of the HGDP + 1000 Genomes panel, places it among the panel's "
        "3,330 people on 30 axes of variation and gives a probability for each of the panel's populations from "
        "the 20 nearest people, nearer ones counting more. Sites the file does not cover are left out of the "
        "placement, not guessed."
    ),
    kind="population",
    version=1,
    groups=tuple(group.model_copy(update={"region": broad}) for broad, groups in FINE_POPULATIONS.items()
                 for group in groups),
    reference=Reference(
        name="HGDP + 1000 Genomes (gnomAD v3.1.2 joint callset, as processed by the PGS Catalog: pgsc_HGDP+1kGP_v1)",
        licence="As released by gnomAD and the PGS Catalog; the licence of this derived model file has not been reviewed",
        source="https://www.pgscatalog.org/",
    ),
    artefacts=(
        Artefact(
            filename="fine_population.npz",
            size_bytes=388_907,
            sha256="27283fab0b2c4fcbef1273f16da346c0bd87c8d470454ecefe73aa3b4bac6311",
            description="The panel people's whitened coordinates on 30 axes, their populations, the population "
                        "centres, the temperature and the distance beyond which a genome is not close to the panel.",
        ),
    ),
    caveats=(
        "The answer is which of the panel's populations the genome is nearest to. A population that is not in "
        "the panel (most of the world's are not) cannot be named; such a genome is spread over its nearest "
        "panel populations and is marked as not close to any of them.",
        "Measured on 3,329 panel people held out by person: the leading population was right for 87 %, among "
        "the first three for 99 %, the broad group for 99 %. Those are people sequenced and called like the "
        "panel; a genome from another laboratory can land further away.",
        "Utah residents of north-western European ancestry and British people cannot be told apart at these "
        "sites and are one label; populations that HGDP and 1000 Genomes both sampled are one label each.",
        "It is not an estimate of mixed ancestry: the probabilities say how sure the placement is, not what "
        "share of the genome comes from where.",
    ),
)

GNOMAD_MIXTURE = AncestryModel(
    id="gnomad_mixture",
    title="Mixture over gnomAD's groups",
    description=(
        "Fits the genome as a mixture of eight of gnomAD v4.1's genetic-ancestry groups, from the allele "
        "frequencies gnomAD publishes for each group at 250,292 markers chosen to tell the groups apart. " + MIXTURE_READING
    ),
    kind="mixture",
    # 2: a file whose build nothing names reads its absent markers through the truncated likelihood, never as
    # reference (restoration's unknown-build gate, GitHub issue 54).
    # 3: a called marker inside the hard-region mask is left out, as an absent one there is.
    version=3,
    groups=GNOMAD_GROUPS,
    reference=Reference(
        name="gnomAD v4.1 genomes, allele frequencies per genetic-ancestry group",
        licence="As released by gnomAD; the licence of this derived marker table has not been reviewed",
        source="https://gnomad.broadinstitute.org/",
    ),
    artefacts=(
        Artefact(
            filename="gnomad_aims.parquet",
            size_bytes=9_124_367,
            sha256="88fcf39eed015fe11de5de2d279af18dac353e970eaead25e77a5d169394f383",
            description="250,292 autosomal markers with gnomAD v4.1's allele frequency in each of its ten groups.",
        ),
    ),
    caveats=(
        MIXTURE_READING,
        "gnomAD has no eastern or south-eastern European group. The one Romanian genome tried was fitted partly "
        "as its Ashkenazi Jewish and Middle Eastern groups, and the one Ukrainian genome partly as its Finnish "
        "group; such a share is not evidence of Ashkenazi, Middle Eastern or Finnish ancestry.",
        "gnomAD's Admixed American group is itself a mixture; a share of it is not an Indigenous American share.",
        "No accuracy on real people of known ancestry has been measured. On simulated people who are exactly a "
        "mixture of the groups a share is recovered within about one percentage point; a real person is not "
        "such a mixture, and the optional intervals (about 10 points wide for a large share) show that.",
    ),
)

ANCIENT_MIXTURE = AncestryModel(
    id="ancient_mixture",
    title="Ancient sources of European ancestry",
    description=(
        "Compares the genome with ancient people whose DNA has been read and fits it as a mixture of three "
        "groups of them: Western hunter-gatherers, early farmers and Steppe herders, from each group's allele "
        "counts at 166,087 sites. " + ANCIENT_READING
    ),
    kind="mixture",
    version=1,
    groups=ANCIENT_SOURCES,
    reference=Reference(
        name="Allen Ancient DNA Resource (AADR) v62.0: Mallick et al. 2024, Scientific Data 11:182, "
             "doi:10.1038/s41597-024-03031-7; 366 ancient people, in the Poseidon community archive's packaging",
        licence="CC0 1.0 by the DataCite record of the Dataverse release (doi:10.7910/DVN/FFIDCW). The AADR asks "
                "that the publications that produced the data be cited as well; that list has not been compiled "
                "for this table",
        source="https://doi.org/10.7910/DVN/FFIDCW",
    ),
    artefacts=(
        Artefact(
            filename="ancient_panel.parquet",
            size_bytes=1_433_664,
            sha256="fd1c98bb4c7a09aea88b8d184e57309ebd491232aa6442e2b2d07392d3feb77f",
            description="166,087 autosomal sites (transversions, GRCh38) with each source's count of the alternate "
                        "allele and of the alleles read.",
        ),
    ),
    caveats=(
        ANCIENT_READING,
        "Nearly every European has all three, so a share says nothing about a country, a people or a family.",
        "The method's own uncertainty is about 3 points, which is what the interval shows. Other published "
        "methods give shares that differ from these by 5 to 10 points, so read them as rough proportions, and "
        "do not compare two people's shares more finely than about 5 points.",
        "It is for European ancestry only. A genome too far from every mixture of the three groups gets no "
        "shares; one with a group at zero gets them with a warning.",
        "A person of mixed ancestry can pass the model's own check and be given shares that mean nothing for "
        "the rest of their ancestry: the check is necessary, not sufficient.",
        "This is a research result, not a measurement: it was compared with published values for 21 "
        "present-day populations and run on two real genomes.",
    ),
)

MODELS: dict[str, AncestryModel] = {
    m.id: m for m in (SUPERPOPULATION, FINE_POPULATION, GNOMAD_MIXTURE, ANCIENT_MIXTURE)
}


class UnknownModel(KeyError):
    """No ancestry model has this id."""


def get_model(model_id: str) -> AncestryModel:
    """The registered model with this id; an unknown id names the ones that exist."""
    if model_id not in MODELS:
        raise UnknownModel(f"Unknown ancestry model {model_id!r}. Known: {', '.join(MODELS)}")
    return MODELS[model_id]


def group_name(model: AncestryModel, group_id: str) -> str:
    """The reader's name of one of the model's groups; the id itself for one the entry does not list."""
    return next((g.name for g in model.groups if g.id == group_id), group_id)


def broad_group_of(label: str) -> str:
    """The broad group of a fine label."""
    return next(broad for broad, groups in FINE_POPULATIONS.items() if any(g.id == label for g in groups))
