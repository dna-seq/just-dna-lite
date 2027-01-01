"""The words and test tables of the report's Ancestry fold and of the app's Ancestry tab, so no sentence here names
either page or a table only one of them has (Anton, 2026-12-28, of a paragraph full of counts: "if it is numbers we
visualize, if it is text it should be nice and clear"). A sentence here holds one number at most; counts are rows.

The registry's longer texts (`ancestry/models.py`) stay the source: every figure in a table here stands in the model's
own details, caveats or readings, which `tests/test_ancestry_report.py` checks.
"""
from __future__ import annotations

from just_dna_pipelines.ancestry.models import (
    ANCIENT_MIXTURE,
    EUROPEAN_POPULATION,
    FINE_POPULATION,
    GNOMAD_MIXTURE,
    NEANDERTHAL_SHARE,
    SUPERPOPULATION,
)

#: The full account of every model: method, reference people, tests and failures.
FULL_ACCOUNT_URL = "https://github.com/dna-seq/just-dna-lite/blob/main/docs/ANCESTRY.md"

#: What each model does and how to read its answer.
PLAIN: dict[str, tuple[str, ...]] = {
    SUPERPOPULATION.id: (
        "Names the continent whose reference people the genome resembles most. Polygenic scores rely on this "
        "answer.",
        "It knows five continental groups. A person of mixed ancestry gets the nearest one or no answer.",
    ),
    EUROPEAN_POPULATION.id: (
        "Compares a European genome with 11 European reference groups and names the closest one. The percentage says how "
        "sure the model is of that group.",
        "Neighbouring peoples often get the same answer. A person with parents from two groups gets "
        "one of them, or a group between the two.",
    ),
    FINE_POPULATION.id: (
        "Looks for the nearest populations in a worldwide panel of reference people. The percentage says how sure the "
        "model is of each.",
        "Most of the world's peoples are missing from the panel, Ukrainians and Romanians among them. A person from a "
        "missing one gets a neighbour's name.",
    ),
    GNOMAD_MIXTURE.id: (
        "Describes the genome as a mixture of eight broad groups from the gnomAD database. A share says how much of the "
        "genome looks like that group.",
        "A share can come from a similar people the database lacks, so it does not show that anyone's ancestors belonged "
        "to the group.",
    ),
    ANCIENT_MIXTURE.id: (
        "Describes a European genome as a mixture of three ancient peoples: hunter-gatherers, early farmers and Steppe "
        "herders. They lived thousands of years ago, and nearly every European descends from all three.",
        "The shares are rough. Other published methods can differ by up to 10 points.",
    ),
    NEANDERTHAL_SHARE.id: (
        "Estimates how much of the genome comes from Neanderthals. Most people with ancestry from outside Africa have "
        "about 2 %.",
        "The error for one person is larger than the usual difference between two people.",
    ),
}

#: How each model did when tested: (what was tested, on how many people, what came out).
TESTED: dict[str, tuple[tuple[str, str, str], ...]] = {
    SUPERPOPULATION.id: (("Right continent, reference people left out in turn", "3,329", "99 %"),),
    EUROPEAN_POPULATION.id: (("Right group, reference people left out in turn", "752", "92 %"),),
    FINE_POPULATION.id: (
        ("Right population named first, reference people left out in turn", "3,329", "87 %"),
        ("Right population among the first three", "3,329", "99 %"),
    ),
    GNOMAD_MIXTURE.id: (
        ("Average error of a share, simulated people", "180", "about 1 point"),
        ("Largest error of a share, simulated people", "180", "3.4 points"),
        ("Real people of known ancestry", "", "not measured"),
    ),
    ANCIENT_MIXTURE.id: (
        ("Average error of a share, simulated people", "70", "0.3 points"),
        ("Largest error of a share, simulated people", "70", "1.8 points"),
    ),
    NEANDERTHAL_SHARE.id: (("Error of one person's number", "", "0.33 points"),),
}

#: Who else gets each answer of the European model: (people, tested, placed in that group).
PLACED: dict[str, tuple[tuple[str, int, int], ...]] = {
    "eastern_european": (
        ("Belarusians", 10, 10), ("Lithuanians", 10, 10), ("Czechs", 10, 10), ("Croatians", 10, 10),
        ("Russians", 51, 49), ("Slovaks", 15, 13), ("Hungarians", 20, 11), ("Germans", 13, 7), ("Romanians", 10, 3),
    ),
    "TSI": (
        ("Greeks", 36, 36), ("Northern Italians", 25, 25), ("Gagauz", 21, 21), ("Moldavians", 10, 10),
        ("Albanians", 6, 6), ("Romanians", 10, 7), ("Bulgarians", 10, 7),
    ),
    "CEU_GBR": (("Norwegians", 11, 11), ("French", 38, 29), ("Germans", 13, 6), ("Hungarians", 20, 9)),
    "FIN": (("Karelians and Veps", 26, 26), ("Russians of the far north", 4, 4)),
    "IBS": (("Other Spaniards", 119, 117), ("French", 38, 5)),
    "French": (("Other French", 38, 2),),
    "Russian": (("Komi", 16, 13), ("Other Russians", 51, 2)),
    "Basque": (("French", 38, 2),),
}
