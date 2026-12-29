"""The ancestry models this app can run, as a list of entries rather than branches in code (RM23).

Each entry says what the model is, in words for a reader, what its groups are called, where its reference
data comes from, which files a run needs on this machine and what its answer does not mean. A new model is a
new entry here plus its function in ``compute.RUNNERS``.

Nothing here reads a genome.
"""

from typing import Literal, Optional, Self

from pydantic import BaseModel, Field, model_validator

#: `share` is one number with its interval (the Neanderthal share), not a set of shares that sum to one.
ModelKind = Literal["population", "mixture", "share"]

#: A headline is one sentence that stays visible while the rest of a model's text is folded.
MAX_HEADLINE_CHARS = 160
#: A group's short name fits a list row or a map label.
MAX_SHORT_NAME_CHARS = 30


class Group(BaseModel):
    """One label a model can give, with the name a reader sees, and the broad group it belongs to where the model
    knows it (a fine population's, or a broad group's own id); None for a group the model places nowhere (gnomAD's,
    whose groups are not regions). The UI groups and colours a list by it.

    `short_name` is the few words a list row or a map label shows (the long `name` stays for hover and detail);
    left out, it is the name itself. `lat` and `lon` say **where the reference people of this group were
    sampled**, in degrees, for a marker on a map: a collection place, not where a reader's ancestors lived. None
    for a group that is not a place (a continental group, gnomAD's groups, the ancient sources) and for a sample
    whose collection place would read as an origin it is not (`FINE_COORDINATES`).
    """

    id: str
    name: str
    short_name: str = ""
    region: str | None = None
    lat: Optional[float] = Field(None, ge=-90, le=90, description="Latitude of the place where the group's reference "
                                 "people were sampled, in degrees; null when the group is not a place or its "
                                 "collection place would mislead on a map")
    lon: Optional[float] = Field(None, ge=-180, le=180, description="Longitude of that sampling place; null with `lat`")

    @model_validator(mode="after")
    def _short_name_defaults_to_the_name(self) -> Self:
        if not self.short_name:
            self.short_name = self.name
        return self


class Reference(BaseModel):
    """The reference data a model was made from."""

    name: str
    licence: str
    source: str


class Published(BaseModel):
    """Where an artefact can be downloaded from: a file of a HuggingFace dataset at one pinned revision."""

    repo_id: str = Field(description="The dataset's id, `organisation/name`")
    revision: str = Field(description="The commit the file is read at, so the bytes are the registered ones")
    path: str = Field(description="The file's path in the dataset, `<model id>/<filename>`")


class Artefact(BaseModel):
    """A file a run needs under ``<cache>/ancestry/<model>/``, with the size and hash it must have, and where it
    is published (None: nowhere yet, so it is installed from a local copy)."""

    filename: str
    size_bytes: int
    sha256: str
    description: str
    published: Optional[Published] = None


class ModelDetails(BaseModel):
    """What a reader may unfold about a model: how it works, what it was made from, how it was tested, how well
    it did and where it goes wrong. Each is one or two plain sentences with the numbers that were measured;
    where none was, it says "not measured". No internal codes and no unexplained abbreviations
    (`tests/test_ancestry_european.py` fences that for every registered model)."""

    method: str = Field(description="How the model reads a genome and reaches its answer")
    training: str = Field(description="The reference people or data it was made from, with their numbers")
    validation: str = Field(description="How it was tested, and on whom")
    accuracy: str = Field(description="What the tests measured")
    fails_on: str = Field(description="Where it is known to give a wrong or misleading answer")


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
    headline: str = Field(description="The one short sentence that stays visible when the model's text folds. A "
                                      "field of its own: it says a caveat in fewer words and need not be one "
                                      "word for word. A mixture's result carries a longer `reading` beside it.")
    requires: tuple[str, ...] = Field((), description="Models whose current answer for the sample this one reads; "
                                                      "a run computes them first.")
    details: ModelDetails = Field(description="Method, training, validation, accuracy and failures, for a fold.")
    show_populations: bool = Field(False, description="A population model whose leading group may head a page: its "
                                                      "labels were measured on genomes processed as a user's file "
                                                      "is. False for one whose list belongs under a fold.")
    default_for: str = Field("", description="In a reader's words, the genomes this population model is the "
                                             "default reading for; empty for a model that is no default.")

    @model_validator(mode="after")
    def _the_headline_is_short(self) -> Self:
        if not self.headline or len(self.headline) > MAX_HEADLINE_CHARS:
            raise ValueError(f"{self.id}: a headline of 1 to {MAX_HEADLINE_CHARS} characters is needed")
        return self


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
    Group(id="MID", name="Middle Eastern and North African", short_name="Middle Eastern, North African"),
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

#: What a list row or a map label calls each fine label (`Group.short_name`); the long name stays for hover.
FINE_SHORT_NAMES: dict[str, str] = {
    "ACB": "African Caribbean (Barbados)", "ASW": "African ancestry (SW USA)", "BantuKenya": "Bantu (Kenya)",
    "BantuSouthAfrica": "Bantu (South Africa)", "ESN": "Esan", "GWD": "Gambian", "LWK": "Luhya", "MSL": "Mende",
    "Mandenka": "Mandenka", "YRI": "Yoruba",
    "CLM": "Colombian (Medellin)", "Colombian": "Indigenous Colombian", "Karitiana": "Karitiana",
    "MXL": "Mexican (Los Angeles)", "Maya": "Maya", "PEL": "Peruvian (Lima)", "PUR": "Puerto Rican", "Pima": "Pima",
    "Surui": "Surui",
    "BEB": "Bengali", "Balochi": "Balochi", "Brahui": "Brahui", "Burusho": "Burusho", "GIH": "Gujarati",
    "Hazara": "Hazara", "ITU": "Telugu", "Kalash": "Kalash", "Makrani": "Makrani", "PJL": "Punjabi",
    "Pathan": "Pathan", "STU": "Sri Lankan Tamil", "Sindhi": "Sindhi",
    "CDX": "Dai", "CHB": "Han Chinese (Beijing)", "CHS": "Southern Han Chinese", "Cambodian": "Cambodian",
    "Daur": "Daur", "Han": "Han Chinese (HGDP)", "Hezhen": "Hezhen", "JPT": "Japanese", "KHV": "Kinh Vietnamese",
    "Lahu": "Lahu", "Miao": "Miao", "Mongola": "Mongolian", "Naxi": "Naxi", "Oroqen": "Oroqen", "She": "She",
    "Tu": "Tu", "Tujia": "Tujia", "Uygur": "Uygur", "Xibo": "Xibo", "Yakut": "Yakut", "Yi": "Yi",
    "Adygei": "Adygei", "Basque": "Basque", "CEU_GBR": "North-western European", "FIN": "Finnish",
    "French": "French", "IBS": "Iberian", "Italian": "Italian (Bergamo)", "Orcadian": "Orcadian",
    "Russian": "Russian", "Sardinian": "Sardinian", "TSI": "Tuscan",
    "Bedouin": "Bedouin", "Druze": "Druze", "Mozabite": "Mozabite", "Palestinian": "Palestinian",
}

#: Where each fine label's people were sampled, as (latitude, longitude) in degrees, or None. The numbers are
#: the International Genome Sample Resource's population table (https://www.internationalgenome.org/data-portal/population,
#: its `latitude` and `longitude`, read 2026-12-25), which lists the 1000 Genomes sampling places and the HGDP
#: panel's sampling coordinates; they are copied as the table gives them, also where it is coarse (it puts CLM
#: the Esan at Abuja and the Tuscans north of Rome). Where a label is not one row of that table as it stands:
#: - a label merging a 1000 Genomes and an HGDP sample of one people (YRI, JPT, TSI, CDX) is the mean of the two;
#: - CEU_GBR is GBR's place: the CEU people were sampled in Utah, which is not where the label's people live;
#: - CLM is Medellin (6.2442, -75.5812), where the people were sampled and which the label names; the table
#:   puts them at Bogota;
#: - a sample whose collection place would read on a map as an origin has None: one collected in another
#:   country than its name describes (GIH in Houston, ITU and STU in the United Kingdom, MXL in Los Angeles),
#:   and the two diaspora samples (ACB in Barbados, ASW in the south-west of the United States).
FINE_COORDINATES: dict[str, Optional[tuple[float, float]]] = {
    "ACB": None, "ASW": None, "BantuKenya": (-3.0, 37.0),
    "BantuSouthAfrica": (-25.6, 24.25), "ESN": (9.06666, 7.483333), "GWD": (13.454876, -16.579032),
    "LWK": (-1.27, 36.61), "MSL": (8.48, -13.23), "Mandenka": (12.0, -12.0), "YRI": (7.7, 4.46),
    "CLM": (6.2442, -75.5812), "Colombian": (3.0, -68.0), "Karitiana": (-10.0, -63.0), "MXL": None,
    "Maya": (19.0, -91.0), "PEL": (-12.04, -77.03), "PUR": (18.4, -66.1), "Pima": (29.0, -108.0),
    "Surui": (-11.0, -62.0),
    "BEB": (23.7, 90.35), "Balochi": (30.5, 66.5), "Brahui": (30.5, 66.5), "Burusho": (36.5, 74.0), "GIH": None,
    "Hazara": (33.5, 70.0), "ITU": None, "Kalash": (36.0, 71.5), "Makrani": (26.0, 64.0),
    "PJL": (31.554606, 74.357158), "Pathan": (33.5, 70.5), "STU": None, "Sindhi": (25.5, 69.0),
    "CDX": (21.5, 100.39), "CHB": (39.916666, 116.383333), "CHS": (23.13333, 113.266667),
    "Cambodian": (12.0, 105.0), "Daur": (48.5, 124.0), "Han": (32.3, 114.0), "Hezhen": (47.5, 133.5),
    "JPT": (36.84, 138.84), "KHV": (10.78, 106.68), "Lahu": (22.0, 100.0), "Miao": (28.0, 109.0),
    "Mongola": (48.5, 119.0), "Naxi": (26.0, 100.0), "Oroqen": (50.4, 126.5), "She": (27.0, 119.0),
    "Tu": (36.0, 101.0), "Tujia": (29.0, 109.0), "Uygur": (44.0, 81.0), "Xibo": (43.5, 81.5),
    "Yakut": (63.0, 129.5), "Yi": (28.0, 103.0),
    "Adygei": (44.0, 39.0), "Basque": (43.0, 0.0), "CEU_GBR": (52.486243, -1.890401), "FIN": (60.17, 24.93),
    "French": (46.0, 2.0), "IBS": (40.38, -3.72), "Italian": (46.0, 10.0), "Orcadian": (59.0, -3.0),
    "Russian": (61.0, 40.0), "Sardinian": (40.0, 9.0), "TSI": (42.55, 11.5),
    "Bedouin": (31.0, 35.0), "Druze": (32.0, 35.0), "Mozabite": (32.0, 3.0), "Palestinian": (32.0, 35.0),
}


def _placed(group: Group) -> Group:
    """A fine label with its short name and sampling place."""
    place = FINE_COORDINATES[group.id]
    return group.model_copy(update={
        "short_name": FINE_SHORT_NAMES[group.id],
        "lat": None if place is None else place[0], "lon": None if place is None else place[1],
    })


FINE_POPULATIONS = {broad: tuple(_placed(group) for group in groups) for broad, groups in FINE_POPULATIONS.items()}

#: gnomAD v4.1's genetic-ancestry groups the mixture is fitted over. A share is "like gnomAD's group", never more.
#: None of them is a place, so none has coordinates.
#: `region` is set only for the three that gnomAD drew from people of European ancestry (non-Finnish European,
#: Finnish, Ashkenazi Jewish): a result adds them into one continental entry (`coarse_shares`), because a
#: European from a population gnomAD lacks is spread over the three and the split reads as nonsense (the
#: maintainer, 2026-12-25: 24 % Ashkenazi, 17 % Finnish). Every other group is a continental group by itself.
GNOMAD_GROUPS: tuple[Group, ...] = (
    Group(id="afr", name="like gnomAD's African and African American group", short_name="African / African American"),
    Group(id="amr", name="like gnomAD's Admixed American group", short_name="Admixed American"),
    Group(id="asj", name="like gnomAD's Ashkenazi Jewish group", short_name="Ashkenazi", region="EUR"),
    Group(id="eas", name="like gnomAD's East Asian group", short_name="East Asian"),
    Group(id="fin", name="like gnomAD's Finnish group", short_name="Finnish", region="EUR"),
    Group(id="mid", name="like gnomAD's Middle Eastern group", short_name="Middle Eastern"),
    Group(id="nfe", name="like gnomAD's non-Finnish European group", short_name="Non-Finnish European", region="EUR"),
    Group(id="sas", name="like gnomAD's South Asian group", short_name="South Asian"),
)

#: What a mixture's continental entry is called when it adds several groups of one `region`.
GNOMAD_REGIONS: tuple[Group, ...] = (
    Group(id="EUR", name="like gnomAD's three European groups together (non-Finnish European, Finnish and "
                         "Ashkenazi Jewish)", short_name="European", region="EUR"),
)

#: The sentence every served mixture result carries, always in sight (the maintainer's condition for showing a
#: mixture at all): what a share is, that it is no evidence of that ancestry, and why. A reader from a population
#: gnomAD lacks needs the reason beside the share, so it is never folded and never shortened.
MIXTURE_READING = (
    "Each share says how much of this genome's allele frequencies fit gnomAD's group of that name best. It is "
    "\"like gnomAD's group\", never evidence of that ancestry: gnomAD has eight coarse groups, and a person from "
    "a population it lacks is fitted as a mixture of the nearest ones."
)
#: The model's headline: the reading in fewer words.
MIXTURE_HEADLINE = "A share means \"like gnomAD's group\", never evidence of ancestors from that group."

#: The sentence a population result carries when the sample lies far from every population centre.
NOT_CLOSE_READING = (
    "This genome is not close to any population in the panel: it lies further from every population's centre "
    "than 95 % of the panel's own people do when held out. Its population may not be in the panel, or the file "
    "was made differently from the panel's. The list names the nearest panel populations, not where the person "
    "is from, and its probabilities say only which of them is nearest."
)

#: The three sources of the ancient mixture, as the panel's columns name them.
#: They are peoples of the past, not places: no coordinates.
ANCIENT_SOURCES: tuple[Group, ...] = (
    Group(id="whg", name="Western hunter-gatherers", short_name="Hunter-gatherers"),
    Group(id="farmer", name="Early farmers"),
    Group(id="steppe", name="Steppe herders"),
)

#: What the shares of the ancient mixture are about and how far to trust them. Shown with every such result,
#: always in sight: the interval beside a share is only this method's own error, so the larger uncertainty is
#: said here and not in a folded caveat.
ANCIENT_READING = (
    "The shares describe populations of 5,000 to 9,000 years ago, not recent family. They are rough proportions: "
    "other published methods give shares 5 to 10 points away from these. The interval beside each share is only "
    "this method's own error, about 3 points, and does not cover that difference."
)
#: The model's headline: the reading in fewer words.
ANCIENT_HEADLINE = (
    "Rough shares of populations of 5,000 to 9,000 years ago, not recent family; other methods differ by 5 to 10 points."
)

#: Why a genome outside the model gets no shares. It says what is known, the misfit, and not a cause: a
#: European whose parents are related, or whose file misses one heterozygous position in twenty, lands outside
#: too (measured by the independent review, 2026-12-25).
ANCIENT_OUTSIDE_REASON = (
    "This file does not fit the model, so no shares are given. That can mean ancestry from outside Europe, "
    "parents who are related, or a file with many missed positions; the model cannot tell which."
)

#: Shown with the shares when a source is at zero.
ANCIENT_EDGE_NOTE = (
    "One of the three sources is at zero, which usually means ancestry this model has no source for (for "
    "example from the Caucasus or the Near East). Read the shares with caution."
)


#: What the Neanderthal share is about and how far to trust it. Shown with every such result, always in sight.
NEANDERTHAL_READING = (
    "Most people with ancestry from outside Africa have about 2 %. The error for one genome is larger than the "
    "real differences between most people, so a higher or lower number than someone else's usually means nothing."
)
NEANDERTHAL_HEADLINE = (
    "Nearly everyone with ancestry from outside Africa has about 2 %; small differences between people mean nothing."
)

#: The mean share measured with this panel on present-day people read from whole genomes, for a reader to
#: compare with (docs/ancestry/neanderthal_share.md): the groups, how many people, and their mean.
NEANDERTHAL_COMPARISON: tuple[tuple[str, int, float], ...] = (
    ("Europeans (Utah, Britain, Finland, Spain and Tuscany)", 497, 0.0177),
    ("East Asians (China, Japan and Vietnam)", 498, 0.0191),
    ("South Asians (Pakistan, India, Bangladesh and Sri Lanka)", 483, 0.0162),
    ("West Africans (Nigeria, Gambia and Sierra Leone)", 298, 0.0009),
    ("African Americans (south-west of the United States)", 55, 0.0040),
)


# --- where the files are published ---------------------------------------------------------------

#: The public dataset holding the models' files, as ``<model id>/<filename>`` (the cache's own layout), and the
#: commit they are read at. A file's bytes are the registry's only at a revision that holds that file: after
#: publishing a new or changed file, move this to the new commit.
PUBLISHED_REPO_ID = "just-dna-seq/ancestry-models"
PUBLISHED_REVISION = "f67d4c475551267d0eb225587ff0e951b1282b90"


def published_as(model_id: str, filename: str) -> Published:
    """Where a published artefact of `model_id` lies in the dataset."""
    return Published(repo_id=PUBLISHED_REPO_ID, revision=PUBLISHED_REVISION, path=f"{model_id}/{filename}")


# --- the models --------------------------------------------------------------------------------

SUPERPOPULATION_HEADLINE = (
    "It names the continental group of the nearest reference people, not where anyone's ancestors lived."
)
FINE_HEADLINE = "These are the nearest populations in the panel, not where anyone's ancestors lived."

SUPERPOPULATION = AncestryModel(
    id="superpopulation",
    title="Continental group",
    description=(
        "Places the genome among the people of two public reference panels (1000 Genomes, and HGDP with 1000 "
        "Genomes) and names the continental group of its nearest neighbours. This is the call the reports "
        "already use to say whether a study's population includes the reader's."
    ),
    kind="population",
    # 2: no answer from a file that leaves out its reference calls (just-prs 0.12.11, issue 72).
    version=2,
    groups=tuple(group.model_copy(update={"region": group.id}) for group in SUPERPOPULATIONS),
    reference=Reference(
        name="1000 Genomes, and HGDP + 1000 Genomes (just-prs's reference panels)",
        licence="The panels' own terms; fetched by just-prs",
        source="https://huggingface.co/datasets/just-dna-seq/pgs-catalog",
    ),
    caveats=(
        SUPERPOPULATION_HEADLINE,
        "Five continental groups only; a person of mixed or other ancestry gets the nearest one or no call.",
    ),
    headline=SUPERPOPULATION_HEADLINE,
    details=ModelDetails(
        method=(
            "The genome is placed among the people of two public reference panels on their main axes of genetic "
            "variation, and takes the continental group of its nearest neighbours there. The two panels' answers "
            "are combined into one call with a confidence between 0 and 1."
        ),
        training=(
            "Two public reference panels: 1000 Genomes, and the Human Genome Diversity Project joined with 1000 "
            "Genomes (3,330 people in the second). No model was trained beyond the panels themselves."
        ),
        validation=(
            "The combined call itself has not been scored. The vote of nearest neighbours that it rests on was "
            "tested on 3,329 people of the second panel, each held out of the panel in one of five rounds."
        ),
        accuracy=(
            "That vote named the right continental group for 99 of 100 held-out people. For the combined call "
            "and for genomes from another laboratory: not measured."
        ),
        fails_on=(
            "It has five groups and nothing between them, so a person of mixed ancestry, or from the Middle East, "
            "Central Asia or Oceania, gets the nearest group or no call. How often that happens is not measured."
        ),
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
    # 2: no answer from a file that shows almost only sites differing from the reference (issue 72).
    version=2,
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
            published=published_as("fine_population", "fine_population.npz"),
        ),
    ),
    caveats=(
        FINE_HEADLINE,
        "A population that is not in the panel (most of the world's are not) cannot be named; such a genome is "
        "spread over its nearest panel populations and is marked as not close to any of them.",
        "Measured on 3,329 panel people held out by person: the leading population was right for 87 %, among "
        "the first three for 99 %, the broad group for 99 %. Those are people sequenced and called like the "
        "panel; a genome from another laboratory can land further away.",
        "Utah residents of north-western European ancestry and British people cannot be told apart at these "
        "sites and are one label; populations that HGDP and 1000 Genomes both sampled are one label each.",
        "It is not an estimate of mixed ancestry: the probabilities say how sure the placement is, not what "
        "share of the genome comes from where.",
    ),
    headline=FINE_HEADLINE,
    default_for="A genome whose continental group is not European, or is not known.",
    details=ModelDetails(
        method=(
            "The genome is read at 51,802 positions, placed among the reference people on 30 axes of genetic "
            "variation, and each population gets a probability from a vote of the 20 nearest people, nearer "
            "ones counting more. A distance to the nearest population's centre says whether the genome is close "
            "to any of them."
        ),
        training=(
            "3,330 people of 68 populations from the Human Genome Diversity Project and 1000 Genomes, sequenced "
            "and processed together."
        ),
        validation=(
            "3,329 of those people, each held out in one of five rounds with their close relatives, the axes "
            "rebuilt without them each time. It was also run on two public genomes from populations the panel "
            "lacks, a Ukrainian and a Romanian."
        ),
        accuracy=(
            "The leading population was right for 87 of 100 held-out people, among the first three for 99 and "
            "the continental group for 99; with 60 % of the positions unknown the leading one was right for 84. "
            "For genomes from another laboratory: not measured."
        ),
        fails_on=(
            "A person from a population that is not in the panel gets the nearest one that is: the Ukrainian "
            "genome was called north-western European at 0.92 and the Romanian one Tuscan at 0.89, both marked "
            "as not close to the panel. That mark is also given to 5 of 100 people whose population is in the "
            "panel, and the Pakistani and the small East Asian groups are told apart poorly."
        ),
    ),
)

#: The class of the European model learned from the public Ukrainian genomes. Its label is the wider one the
#: validation supports (D14): people of neighbouring countries get the same answer.
EASTERN_EUROPEAN = "eastern_european"
#: The model file's own class names that are served under another label.
EUROPEAN_CLASS_LABELS: dict[str, str] = {"Ukrainian": EASTERN_EUROPEAN}
#: How often a leading probability was right, measured on the 752 reference people held out in five folds:
#: (words, from this probability, up to this one, leads that were the person's own group, leads in the band).
#: A lead under one half is counted with the weak ones (5 of 14 right; 16 of 37 from 0.5 to 0.7).
EUROPEAN_CONFIDENCE: tuple[tuple[str, float, float, int, int], ...] = (
    ("weak", 0.0, 0.7, 21, 51),
    ("fair", 0.7, 0.9, 134, 151),
    ("strong", 0.9, 1.0, 535, 550),
)


def _confidence_band(probability: float) -> tuple[str, float, float, int, int]:
    return next(band for band in reversed(EUROPEAN_CONFIDENCE) if probability >= band[1])


def european_confidence_words(probability: float) -> str:
    """`weak`, `fair` or `strong` for a leading probability of the European model (`EUROPEAN_CONFIDENCE`)."""
    return _confidence_band(probability)[0]


def european_confidence_reading(probability: float) -> str:
    """What the words rest on, as one sentence for a reader."""
    words, low, high, right, leads = _confidence_band(probability)
    span = f"under {high}" if low == 0 else f"of {low} or more" if high == 1 else f"from {low} to {high}"
    return (f"A {words} placement: of {leads} reference people who were held out and got a leading probability "
            f"{span}, {right} were placed in their own group ({right / leads:.0%}).")


#: Said with every result, always in sight: the model names one group, whatever the person's parents are.
SINGLE_GROUP_READING = (
    "The model names the single nearest reference group and does not report a mixture: a person with parents "
    "from two groups gets one of them, or a group between the two."
)

#: Who else is placed in each group, by the measurements in docs/ANCESTRY.md ("Who else is placed where"): the
#: sentence that stands in sight beside a result that leads with the group, never folded and never shortened.
#: Without it "Eastern European" reads as Ukrainian and "Tuscan" as Italian. The counts are people who are in no
#: reference group, most of them read from genotyping arrays.
EUROPEAN_GROUP_READINGS: dict[str, str] = {
    EASTERN_EUROPEAN: (
        "Closest to our Eastern European reference, 96 people from Ukraine. People with roots in neighbouring "
        "countries get the same answer (every Belarusian, Lithuanian, Latvian, Czech and Croatian tested, and "
        "nearly every Russian and Slovak), and so did 7 of 13 Germans read from few positions; this reading "
        "cannot tell them apart."
    ),
    "TSI": (
        "Closest to our Tuscan reference, 111 people from central Italy. Northern Italians (25 of 25 tested), "
        "Greeks (36 of 36), Albanians (6 of 6), Moldavians (10 of 10) and the Gagauz (21 of 21) are placed here "
        "too, and most Romanians and Bulgarians (7 of 10 each): south-eastern Europe has no reference group of "
        "its own."
    ),
    "CEU_GBR": (
        "Closest to our north-western European reference, 210 people from Britain and of north-western European "
        "ancestry in Utah. Norwegians (11 of 11 tested), most French people (29 of 38) and about half of the "
        "Hungarians and Germans (9 of 20, 6 of 13) are placed here too."
    ),
    "FIN": (
        "Closest to our Finnish reference, 98 people. Karelians and Veps (26 of 26 tested) and Russians of the "
        "far north (4 of 4) are placed here too."
    ),
    "IBS": (
        "Closest to our Spanish reference, 107 people. Of 119 other Spaniards tested 117 were placed here, and "
        "so were 5 of 38 French people."
    ),
    "French": (
        "Closest to our French reference, 27 people. This group is rarely told from its neighbours: none of the "
        "27 was named French when held out, and 2 of 38 other French people tested were."
    ),
    "Russian": (
        "Closest to our Russian reference, 25 people from northern Russia. It is a narrow group: of 51 other "
        "Russians tested 2 were placed here and 49 in the Eastern European group, while 13 of 16 Komi were "
        "placed here."
    ),
    "Basque": (
        "Closest to our Basque reference, 22 people, each named Basque when held out. Of 38 French people "
        "tested 2 were placed here; who else would be was not measured."
    ),
    "Sardinian": (
        "Closest to our Sardinian reference, 26 people, each named Sardinian when held out. No other people "
        "tested were placed here; who else would be was not measured."
    ),
    "Orcadian": (
        "Closest to our Orcadian reference, 15 people from Orkney. Only 4 of the 15 were named Orcadian when "
        "held out; the others were placed in the north-western European group."
    ),
    "Adygei": (
        "Closest to our Adygei reference, 15 people of the north-west Caucasus, each named Adygei when held "
        "out. No other people tested were placed here, and people of the Caucasus were not tested."
    ),
}
#: The Eastern European sentence by its own name (D14 asked for it; the review of 2026-12-26 reworded it: central
#: Europeans named, Poland no longer, since that rested on one genome).
EASTERN_EUROPEAN_READING = EUROPEAN_GROUP_READINGS[EASTERN_EUROPEAN]


def european_reading(label: str, probability: float) -> str:
    """The sentences a page shows beside a European result, never folded: who else is placed in the leading
    group, that the placement is weak where it is, and that one group is named, never a mixture."""
    parts = [EUROPEAN_GROUP_READINGS.get(label, "")]
    if european_confidence_words(probability) == "weak":
        parts.append(european_confidence_reading(probability))
    return " ".join(part for part in (*parts, SINGLE_GROUP_READING) if part)


EUROPEAN_HEADLINE = (
    "The nearest of 11 European reference groups, not where anyone's ancestors lived; neighbouring peoples often "
    "share one answer."
)

#: The European model's groups. Those the fine model also has keep its ids and sampling places; the names are
#: plain ones. The Eastern European group has no place on a map: its reference people were sampled across
#: Ukraine, and a point there would read as an origin for people of seven countries who get the same answer.
EUROPEAN_GROUPS: tuple[Group, ...] = tuple(
    Group(id=group_id, name=name, short_name=short, region="EUR",
          lat=None if FINE_COORDINATES.get(group_id) is None else FINE_COORDINATES[group_id][0],
          lon=None if FINE_COORDINATES.get(group_id) is None else FINE_COORDINATES[group_id][1])
    for group_id, name, short in (
        ("CEU_GBR", "North-western European (reference people from Britain, and Utah residents of north-western "
                    "European ancestry)", "North-western European"),
        ("FIN", "Finnish", "Finnish"),
        ("IBS", "Spanish", "Spanish"),
        ("TSI", "Tuscan (Italy)", "Tuscan"),
        ("French", "French", "French"),
        ("Russian", "Russian (reference people from northern Russia)", "Russian"),
        ("Basque", "Basque", "Basque"),
        ("Sardinian", "Sardinian", "Sardinian"),
        ("Orcadian", "Orcadian (Orkney, Scotland)", "Orcadian"),
        ("Adygei", "Adygei (north-west Caucasus)", "Adygei"),
        (EASTERN_EUROPEAN, "Eastern European (Ukrainian reference)", "Eastern European"),
    )
)

EUROPEAN_POPULATION = AncestryModel(
    id="european_population",
    title="Nearest European reference group",
    description=(
        "For a genome whose continental group is European: compares it with 11 European reference groups at "
        "185,292 positions and gives a probability for each group, from how likely the genome's genotypes are "
        "under each group's allele frequencies. One of the groups was learned from 96 public genomes from "
        "Ukraine and stands for eastern Europe as a whole."
    ),
    kind="population",
    version=1,
    # It reads the continental call and, as the ancient mixture does, the gnomAD mixture (`compute.european_gate`).
    requires=("superpopulation", "gnomad_mixture"),
    groups=EUROPEAN_GROUPS,
    reference=Reference(
        name="HGDP + 1000 Genomes (656 unrelated Europeans, the PGS Catalog's pgsc_HGDP+1kGP_v1) and 96 unrelated "
             "people of \"Genome diversity in Ukraine\" (Oleksyk et al. 2021, GigaScience 10:giaa159; GigaDB "
             "dataset 100835)",
        licence="The panel as released by gnomAD and the PGS Catalog; the GigaDB dataset is CC0. The licence of "
                "this derived model file has not been reviewed",
        source="https://doi.org/10.5524/100835",
    ),
    artefacts=(
        Artefact(
            filename="european_population.npz",
            size_bytes=3_502_966,
            sha256="63dec5db801e154c0006e708ec00f3e2387b996e877b6d394d972a1d9c5e9e1f",
            description="185,292 autosomal positions (GRCh38) with each of the 11 reference groups' count of the "
                        "alternate allele and of the alleles read, the prior and the temperature. Allele counts "
                        "of groups; nothing of any one person.",
            # Not published yet (published=None): built with `pipelines ancestry build-european-model`, or
            # installed from a copy with `pipelines ancestry install-artefact`.
        ),
    ),
    caveats=(
        EUROPEAN_HEADLINE,
        "The Eastern European group was learned from 96 people from Ukraine. People with roots in Belarus, "
        "Russia, Lithuania, Poland, Czechia or Croatia get the same answer: of people from those countries "
        "tested, all 10 Belarusians, 10 Lithuanians, 10 Czechs and 10 Croatians and 49 of 51 Russians were "
        "placed in it, and so were 11 of 20 Hungarians and 3 of 10 Romanians.",
        "It does tell that group from north-western, southern and Finnish Europeans: none of 745 such people "
        "tested was placed in it. Central Europe is less clear: 7 of 13 Germans read at a sixth of the positions "
        "were placed in it, each with a probability under 0.26.",
        "French and Orcadian people are mostly placed in the north-western European group, and the Russian "
        "reference people, who are from northern Russia, mostly in the Eastern European one.",
        "It is for European ancestry only. It answers only when the continental group is European and the "
        "mixture over gnomAD's groups reads the genome as European too, because the continental call has no "
        "Middle Eastern group and reads a Levantine genome as European.",
        SINGLE_GROUP_READING,
        "It needs a whole genome on GRCh38. An exome, a genotyping-chip file, a genome lifted from GRCh37 and a "
        "file with reference blocks get no answer, because the positions such a file does not list cannot be "
        "read as matching the reference.",
        "A probability says how sure the model is among its 11 groups, not what share of the genome comes from "
        "where. Fewer positions read flatten it: with a fifth of the positions taken away, a leading 0.98 read "
        "0.94 to 0.95 and a leading 0.69 read 0.53 to 0.60.",
    ),
    headline=EUROPEAN_HEADLINE,
    show_populations=True,
    default_for="A genome whose continental group is European.",
    details=ModelDetails(
        method=(
            "For each of 11 European reference groups it works out how likely the genome's genotypes are at "
            "185,292 positions chosen to be nearly independent of one another, with a small group's allele "
            "frequencies pulled toward the average of all groups, and turns the 11 scores into probabilities "
            "with one scaling constant fitted on held-out people. A position a whole-genome file does not list "
            "is read as matching the reference only where the app's rule for that allows it."
        ),
        training=(
            "752 whole genomes: 210 north-western Europeans, 98 Finns, 107 Spaniards, 111 Tuscans, 27 French, "
            "25 Russians, 22 Basques, 26 Sardinians, 15 Orcadians and 15 Adygei from the Human Genome Diversity "
            "Project and 1000 Genomes, and 96 unrelated people from Ukraine (GigaDB dataset 100835)."
        ),
        validation=(
            "Each of the 752 people held out, in five rounds and one at a time; one Ukrainian genome processed "
            "alone, as a user's file is, and left out of the reference; 452 people who are in no reference "
            "group, from 21 European populations (451 read at the 75,898 positions their genotyping arrays "
            "share with the model, and one whole genome); positions taken away at random; and two public genomes. Also 170 people of the "
            "Estonian Biocentre's public genotype files (downloaded 2026-12-25; Yunusbayev and others 2015, "
            "PLoS Genetics 11:e1005068, and Kushniarevich and others 2015, PLoS One 10:e0135820), in no "
            "reference group, read at the 29,000 to 46,000 positions their arrays share with the model."
        ),
        accuracy=(
            "The leading group was right for 92 of 100 held-out people (0.918 in five rounds, 0.920 one at a "
            "time): for 21 of 51 leads with a probability under 0.7 (41 %), 134 of 151 from 0.7 to 0.9 (89 %) "
            "and 535 of 550 above (97 %). The Ukrainian genome processed alone got 0.93 for the Eastern European "
            "group, where 95 of the 96 Ukrainians were placed and none of 745 western, southern and Finnish "
            "Europeans."
        ),
        fails_on=(
            "It cannot tell Ukrainians from their neighbours: all 10 Belarusians, 10 Lithuanians, 10 Czechs and "
            "10 Croatians, 49 of 51 Russians, 11 of 20 Hungarians and 3 of 10 Romanians tested were placed in "
            "the Eastern European group, as were all 32 Russians from six regions, 13 of 15 Slovaks and 7 of 13 "
            "Germans read at a sixth to a quarter of the positions. None of 27 French and 4 of 15 Orcadians "
            "were named correctly (most were called north-western European), a simulated child of a Sardinian and a "
            "Finn was called Sardinian at 0.99 or more (real people of mixed parentage were not measured), and the "
            "check that the genome reads as European refused all 15 Adygei reference people, all 16 Komi and 3 of "
            "7 Greeks from Macedonia, while it let through 20 of 20 simulated people with one Druze grandparent."
        ),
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
            # The table's bytes are the published ones: version 3 changed which markers a run reads, not the file.
            published=published_as("gnomad_mixture", "gnomad_aims.parquet"),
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
    headline=MIXTURE_HEADLINE,
    details=ModelDetails(
        method=(
            "The genome is fitted as a mixture of eight reference groups: the shares are the ones under which "
            "its genotypes at 250,292 positions are most likely, given each group's published allele "
            "frequencies. A position a whole-genome file does not list is read as matching the reference only "
            "where the app's rule for that allows it."
        ),
        training=(
            "The allele frequencies that the Genome Aggregation Database (gnomAD), version 4.1, publishes for "
            "each of its groups. No individual people's data is used, and the number of people behind each "
            "group is not stated here."
        ),
        validation=(
            "Simulated people drawn from those same frequencies as exact mixtures of the groups, 180 of them "
            "with 30 % of the positions left out, and two public genomes. It was not tested on real people of "
            "known ancestry."
        ),
        accuracy=(
            "On the simulated people a share came back within about one percentage point on average and within "
            "3.4 points for the worst of 180. On real people: not measured."
        ),
        fails_on=(
            "A person from a population the database has no group for is fitted as a mixture of the nearest "
            "groups: the public Romanian genome came out 24 % like its Ashkenazi Jewish group and 9 % like its "
            "Middle Eastern group, the public Ukrainian one 16 % like its Finnish group. None of that is "
            "evidence of such ancestry."
        ),
    ),
)

ANCIENT_MIXTURE = AncestryModel(
    id="ancient_mixture",
    title="Ancient sources of European ancestry",
    description=(
        "Compares the genome with ancient people whose DNA has been read and fits it as a mixture of three "
        "groups of them: Western hunter-gatherers, early farmers and Steppe herders, from each group's allele "
        "counts at 166,087 sites. A share says how much of the genome resembles ancient people of that group. "
        + ANCIENT_READING
    ),
    kind="mixture",
    # 2: it answers only for a genome the gnomAD mixture reads as European (`compute.european_gate`).
    version=2,
    requires=("gnomad_mixture",),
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
            # Not published yet (published=None): installed with `pipelines ancestry install-artefact`.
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
        "The model's own check does not notice a person whose parents have different ancestries, so it answers "
        "only for a genome that the mixture over gnomAD's groups reads as European. That second check refused "
        "every simulated child and grandchild of a European and an African, East Asian or South Asian person, "
        "but it lets through most people with one Middle Eastern or Caucasian grandparent and some with one "
        "Latin American grandparent: for them the shares mean nothing for that part of their ancestry.",
        "This is a research result, not a measurement: it was compared with published values for 21 "
        "present-day populations and run on two real genomes.",
    ),
    headline=ANCIENT_HEADLINE,
    details=ModelDetails(
        method=(
            "The genome's genotypes at 166,087 positions are fitted by least squares as a mixture of three "
            "groups of ancient people, with the uncertainty of each group's few samples taken off. It answers "
            "only for a genome that the mixture over modern reference groups reads as European and that lies "
            "close enough to some mixture of the three."
        ),
        training=(
            "366 ancient people of the Allen Ancient DNA Resource, version 62.0: 84 Western hunter-gatherers, "
            "230 early farmers and 52 Steppe herders, who lived between about 8900 and 2350 BCE."
        ),
        validation=(
            "Simulated mixtures of the three groups (70 people), each of the 366 ancient people held out of "
            "their group, published shares for 21 present-day populations, and 254 present-day Europeans with "
            "simulated children of a European and a non-European parent for the two checks. Two public genomes "
            "were run."
        ),
        accuracy=(
            "On simulated mixtures a share was off by 0.3 points on average at most and 1.8 for the worst of 70; "
            "held-out ancient people came back as their own group at 95 to 99 %. Against the published shares "
            "for present-day populations it differs by 5 to 8 points on average and up to 20."
        ),
        fails_on=(
            "The hunter-gatherer share is the weakest. The European check let through 14 of 18 simulated people "
            "with one Middle Eastern or Caucasian grandparent, and 15 of 20 simulated Europeans whose parents "
            "are first cousins were refused although they are European."
        ),
    ),
)

NEANDERTHAL_SHARE = AncestryModel(
    id="neanderthal_share",
    title="Neanderthal share",
    description=(
        "Estimates how much of the genome comes from Neanderthals. It counts, at 185,779 sites where a Neanderthal "
        "from the Altai differs from the chimpanzee, how much closer the genome is to that Neanderthal than African "
        "reference people are, and sets that against a second Neanderthal, from Vindija cave in Croatia. "
        + NEANDERTHAL_READING
    ),
    kind="share",
    version=1,
    groups=(Group(id="neanderthal", name="Neanderthals"),),
    reference=Reference(
        name="Allen Ancient DNA Resource (AADR) v62.0: Mallick et al. 2024, Scientific Data 11:182, "
             "doi:10.1038/s41597-024-03031-7; the Altai and Vindija 33.19 Neanderthals (Prüfer et al. 2014 and 2017), "
             "the chimpanzee and 125 Yoruba people, in the Poseidon community archive's packaging",
        licence="CC0 1.0 by the DataCite record of the Dataverse release (doi:10.7910/DVN/FFIDCW). The AADR asks "
                "that the publications that produced the data be cited as well",
        source="https://doi.org/10.7910/DVN/FFIDCW",
    ),
    artefacts=(
        Artefact(
            filename="neanderthal_panel.parquet",
            size_bytes=1_053_046,
            sha256="e82418c728ff91aad9d13e9b4ce1d8992a91e487cd4346430d1cb5d45c655684",
            description="185,779 autosomal sites (GRCh38) with the alleles of two Neanderthals and the chimpanzee, and "
                        "the allele counts of 125 Yoruba people.",
            published=published_as("neanderthal_share", "neanderthal_panel.parquet"),
        ),
    ),
    caveats=(
        NEANDERTHAL_READING,
        "The share is measured against African reference people, who are set to 0 %. They carry a little Neanderthal "
        "DNA themselves, so the true share is slightly higher for everyone.",
        "It says nothing about which genes came from Neanderthals, about health or about a recent ancestor.",
        "People of Papuan and Aboriginal Australian ancestry also descend from Denisovans, relatives of the "
        "Neanderthals. The method counts part of that, so their number is too high.",
        "People of southern African Khoe-San ancestry differ strongly from the African reference people, which "
        "raises their number: nine Ju/'hoan people measured 1.3 %, probably too high.",
        "Other choices of sites give about 1 percentage point more, so the number should be compared only with "
        "numbers from this same method.",
    ),
    headline=NEANDERTHAL_HEADLINE,
    details=ModelDetails(
        method=(
            "At 185,779 positions where a Neanderthal from the Altai differs from the chimpanzee, it measures how "
            "much closer the genome is to that Neanderthal than 125 African reference people are, and divides that "
            "by the same measure for a second Neanderthal, from Vindija cave in Croatia. The error comes from "
            "repeating the estimate with each stretch of 5 million bases left out in turn."
        ),
        training=(
            "Nothing is fitted to people: the reference is the genomes of two Neanderthals, the chimpanzee and 125 "
            "Yoruba people from the Allen Ancient DNA Resource, version 62.0."
        ),
        validation=(
            "3,816 present-day people read from whole genomes, two other Neanderthals, a man of about 40,000 years "
            "ago with a recent Neanderthal ancestor, four people of Bacho Kiro cave, and 20 African genomes with "
            "stretches of Neanderthal sequence put in. Two public genomes were run."
        ),
        accuracy=(
            "Two Neanderthals outside the panel scored 100.0 and 99.7 %, and African genomes with 2, 5 and 20 % of "
            "Neanderthal sequence put in scored 2.0, 4.9 and 18.8 %. The error of one person's number is about "
            "0.33 percentage points, larger than the spread between people of one group (0.25 among 497 Europeans)."
        ),
        fails_on=(
            "People of Papuan ancestry read too high (2.85 % on average, because they also descend from "
            "Denisovans), and so probably do people of southern African Khoe-San ancestry (1.27 % for nine "
            "Ju/'hoan people). Reading other positions gives people from outside Africa 0.7 to 1.4 points more, so "
            "the number compares only with numbers of this same method."
        ),
    ),
)

MODELS: dict[str, AncestryModel] = {
    m.id: m for m in (SUPERPOPULATION, EUROPEAN_POPULATION, FINE_POPULATION, GNOMAD_MIXTURE, ANCIENT_MIXTURE,
                      NEANDERTHAL_SHARE)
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


def group_short_name(model: AncestryModel, group_id: str) -> str:
    """The short name of one of the model's groups; the id itself for one the entry does not list."""
    return next((g.short_name for g in model.groups if g.id == group_id), group_id)


def broad_group_of(label: str) -> str:
    """The broad group of a fine label."""
    return next(broad for broad, groups in FINE_POPULATIONS.items() if any(g.id == label for g in groups))
