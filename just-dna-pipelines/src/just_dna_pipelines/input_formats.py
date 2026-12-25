"""The genotype files the app takes as a sample: which formats, under which file names, recognised how.

One place for every path a file enters by (the API upload, the MCP, `annotate PATH`, the Zenodo import, the
Reflex upload, discovery of the input folder). just-vcf reads the files and owns the registry of formats
(`just_vcf.formats`); this module lists the ones the app accepts, each described by just-vcf's own spec:

- every VCF layout just-vcf loads (`just_vcf.loaders.vcf.FORMATS`), kind ``sequencing``, as before;
- the genotyping-chip exports in `TESTED_CHIP_FORMATS`, kind ``chip``: only those run end to end here on real
  files. just-vcf loads more (`just_vcf.LOADABLE_FORMATS`); one of them not listed here is refused by name,
  with a sentence saying so, until it has been run.

**A file is recognised by its content, never by its name** (`recognise`, through `just_vcf.sniff`, which reads
through zip and gzip layers): the name only decides whether the file is looked at (`is_candidate_name`) and
what the sample is called (`sample_stem`). A ``.txt`` that is not a genotype file is refused with a sentence.

A chip differs from a sequenced genome in what an absent position means: the chip did not test it. A sample's
`input_kind` (the facet record beside its normalized parquet, `INPUT_KIND_KEY`) says which it is, and
`restoration.chip_refusal` reads it.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

import just_vcf
from just_vcf.formats import get_spec
from just_vcf.loaders import vcf as just_vcf_vcf
from pydantic import BaseModel, Field

InputKind = Literal["sequencing", "chip"]

#: The facet record's keys for what the file is (`normalization.normalize_vcf` writes them).
INPUT_FORMAT_KEY = "input_format"
INPUT_KIND_KEY = "input_kind"

#: The file names a VCF has had here since the first version; a sample's name is the file's without it.
VCF_SUFFIXES: tuple[str, ...] = (".vcf.gz", ".vcf")

#: The file names a chip export comes under, as the vendors write them: the text itself, gzipped, or the
#: zip a vendor's download is (one data file inside). Each is tested for both chip formats below.
CHIP_SUFFIXES: tuple[str, ...] = (".txt.gz", ".txt", ".zip")

#: Longest first, so `.vcf.gz` is tried before `.gz` could ever be, and `.txt.gz` before `.txt`.
INPUT_SUFFIXES: tuple[str, ...] = tuple(sorted((*VCF_SUFFIXES, *CHIP_SUFFIXES), key=len, reverse=True))

#: The chip formats run end to end on real exports (docs/CHIP_FILES.md), by just-vcf's format id.
TESTED_CHIP_FORMATS: tuple[str, ...] = ("23andme", "ancestrydna")

#: just-vcf's callset type for a genotyping array (`just_vcf.CallsetType.ARRAY`).
ARRAY_CALLSET = just_vcf.CallsetType.ARRAY.value

CHIP_ABSENCE_WORDS = "a genotyping chip tests a fixed list of positions: one it does not list was not tested"


class UnsupportedInputError(ValueError):
    """The file is not one the app reads as a sample; the message is the sentence a person is shown."""


class InputFormat(BaseModel):
    """One format the app accepts, as `GET /api/samples/formats` serves it."""

    id: str = Field(description="just-vcf's format id")
    label: str = Field(description="What a reader calls the file")
    kind: InputKind = Field(description="sequencing (a VCF of calls) or chip (genotypes at a chip's fixed positions)")
    vendor: Optional[str] = None
    description: str = Field(description="just-vcf's own description of the format")
    file_patterns: list[str] = Field(description="File names the app looks at for this format")
    recognised_by: str = Field(description="How the file is recognised")
    absent_position: str = Field(description="What a position the file does not list means")


def _label(format_id: str, vendor: Optional[str], kind: InputKind) -> str:
    if kind == "chip":
        return f"{vendor} export"
    return {"vcf": "VCF", "bcf": "BCF (binary VCF)", "vcf_no_meta": "VCF without header lines"}.get(
        format_id, f"VCF ({vendor})" if vendor else "VCF")


def _describe(format_id: str, kind: InputKind) -> InputFormat:
    spec = get_spec(format_id)
    vendor = None if spec.vendor in ("unknown", "generic") else spec.vendor
    suffixes = CHIP_SUFFIXES if kind == "chip" else VCF_SUFFIXES
    return InputFormat(
        id=format_id,
        label=_label(format_id, vendor, kind),
        kind=kind,
        vendor=vendor,
        description=spec.description,
        file_patterns=[f"*{suffix}" for suffix in sorted(suffixes)],
        recognised_by="by its content (just-vcf reads the head of the file, through zip and gzip), never by its name",
        absent_position=(
            "not tested: " + CHIP_ABSENCE_WORDS if kind == "chip"
            else "decided per file: a whole-genome VCF of variants usually means the reference there, a gVCF or "
                 "an exome does not"
        ),
    )


def accepted_formats() -> list[InputFormat]:
    """Every format the app accepts: just-vcf's VCF layouts, then the tested chip exports, each by id."""
    loadable = just_vcf.LOADABLE_FORMATS
    sequencing = [_describe(f, "sequencing") for f in sorted(just_vcf_vcf.FORMATS & loadable)]
    chips = [_describe(f, "chip") for f in TESTED_CHIP_FORMATS if f in loadable]
    return [*sequencing, *chips]


def format_by_id(format_id: Optional[str]) -> Optional[InputFormat]:
    return next((f for f in accepted_formats() if f.id == format_id), None)


def kind_of_format(format_id: Optional[str]) -> Optional[InputKind]:
    """``chip`` or ``sequencing`` for an accepted format id, None for any other."""
    found = format_by_id(format_id)
    return found.kind if found is not None else None


def matched_suffix(filename: str) -> Optional[str]:
    """The suffix of `INPUT_SUFFIXES` the name ends with (compared in lower case), or None."""
    lowered = filename.lower()
    return next((suffix for suffix in INPUT_SUFFIXES if lowered.endswith(suffix)), None)


def is_vcf_name(filename: str) -> bool:
    return filename.lower().endswith(VCF_SUFFIXES)


def is_candidate_name(filename: str) -> bool:
    """True for a name the app looks at as a possible sample: a VCF's, or one a chip export comes under.
    What the file is, its content says (`recognise`)."""
    return not filename.startswith(".") and matched_suffix(filename) is not None


def sample_stem(filename: str) -> str:
    """The sample a file is: its name without the suffix it was taken by (`a.vcf.gz` and `a.txt` are both `a`).
    A name with none of them keeps everything before its last dot, as `Path.stem` gives it."""
    suffix = matched_suffix(filename)
    return filename[: -len(suffix)] if suffix else Path(filename).stem


class Recognised(BaseModel):
    """What a file is, by its content: an accepted format, or the sentence that says why it is not taken."""

    format: Optional[InputFormat] = None
    refusal: str = ""
    build: Optional[str] = Field(None, description="The build the file's own header states, when it does")

    def __bool__(self) -> bool:
        return self.format is not None


def _accepted_words() -> str:
    chips = ", ".join(f.label for f in accepted_formats() if f.kind == "chip")
    return f"The app reads a VCF (.vcf, .vcf.gz) and these chip exports: {chips} (.txt, .txt.gz or the .zip as downloaded)"


def _refusal(name: str, sniffed: "just_vcf.Sniffed") -> str:
    if sniffed.outcome is just_vcf.SniffOutcome.DETECTED:
        spec = get_spec(sniffed.format or "")
        if sniffed.format in just_vcf.LOADABLE_FORMATS:
            return (
                f"{name} is a {spec.vendor} file ({sniffed.format}: {spec.description}), which the app has not "
                f"been run with yet, so it is not taken. {_accepted_words()}."
            )
        return f"{name} is recognised as {sniffed.format} ({spec.description}), which cannot be read as genotypes. {_accepted_words()}."
    if sniffed.outcome is just_vcf.SniffOutcome.NOT_VARIANT_DATA:
        return f"{name} holds no genotypes: it is {sniffed.kind or 'another kind of file'}. {_accepted_words()}."
    if sniffed.outcome is just_vcf.SniffOutcome.UNREADABLE:
        return f"{name} could not be read ({sniffed.reason or 'unreadable'}). {_accepted_words()}."
    several = f" It holds {len(sniffed.members)} files; add the one genotype file itself." if len(sniffed.members) > 1 else ""
    return f"{name} is not a genotype file in a format the app knows.{several} {_accepted_words()}."


@lru_cache(maxsize=512)
def _recognise(path_text: str, size: int, mtime_ns: int) -> Recognised:
    path = Path(path_text)
    sniffed = just_vcf.sniff(path)
    found = format_by_id(sniffed.format) if sniffed else None
    if found is None:
        return Recognised(refusal=_refusal(path.name, sniffed))
    return Recognised(format=found, build=sniffed.build)


def recognise(path: Path) -> Recognised:
    """What the file at *path* is, read from its content; remembered per file version (path, size, mtime), so a
    listing that asks for every file of a folder reads each head once."""
    stat = path.stat()
    return _recognise(str(path), stat.st_size, stat.st_mtime_ns)


def describe_unreadable(path: Path, shown_as: Optional[str] = None) -> str:
    """The sentence for a file that is not taken: what its content is, and what the app reads. *shown_as* is
    the name to say when the file lies under another (an upload's temp name)."""
    sniffed = just_vcf.sniff(path)
    found = format_by_id(sniffed.format) if sniffed else None
    name = shown_as or path.name
    if found is not None:
        return f"{name} is a {found.label}, which the app reads."
    return _refusal(name, sniffed)


def unrecognised_sample_file(path: Path) -> str:
    """`""` for a file to take as a sample, else the sentence that refuses it: a VCF by its name, as ever; a
    file under any other name only when its content is an accepted format."""
    if is_vcf_name(path.name) or recognise(path):
        return ""
    return describe_unreadable(path)


def is_sample_file(path: Path) -> bool:
    """True for a file of an input folder that is a sample: any VCF-named file, as ever (what it holds is read
    at normalization), and a chip-named file only when its content is an accepted format, so a stray
    ``notes.txt`` or an archive of something else is not listed as a genome."""
    if not path.is_file() or not is_candidate_name(path.name):
        return False
    return True if is_vcf_name(path.name) else bool(recognise(path))


def sample_files(directory: Path) -> list[Path]:
    """The sample files of an input folder, by name."""
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if is_sample_file(p))


def sample_file_for(directory: Path, sample: str) -> Optional[Path]:
    """The file of *directory* that is the sample *sample* (`sample_stem`), VCF names first; None when none is."""
    found = [p for p in sample_files(directory) if sample_stem(p.name) == sample]
    found.sort(key=lambda p: (not is_vcf_name(p.name), p.name))
    return found[0] if found else None


def input_kind_of_record(record: dict) -> Optional[InputKind]:
    """A facet record's kind: ``chip`` where just-vcf's callset type is an array, whatever the container and
    whatever the record's own key says (a chip export converted to VCF was recorded as ``sequencing`` before
    normalization version 7), else its own `input_kind`, else None."""
    if record.get("callset_type") == ARRAY_CALLSET:
        return "chip"
    kind = record.get(INPUT_KIND_KEY)
    return kind if kind in ("sequencing", "chip") else None
