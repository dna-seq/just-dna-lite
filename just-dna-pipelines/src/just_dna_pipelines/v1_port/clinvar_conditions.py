"""
MONDO ids for the conditions a ClinVar module names, from ClinVar's own release file.

ClinVar's VCF states each condition twice in one record: its name (`CLNDN`) and, in the same order, its database
ids (`CLNDISDB`, `MONDO:MONDO:0008647,MedGen:C3495498,OMIM:192600`). The enricher's snapshot keeps the name alone, so
a module's row could be set beside a gene-validity table by the condition's words only. The pairing here is
ClinVar's, read from the release the snapshot was built from and from no other: the file is taken by the release's
date and refused unless its SHA-256 is the one the snapshot records.
"""

import csv
import gzip
import hashlib
from collections import defaultdict
from pathlib import Path

import requests
from pydantic import BaseModel

ARCHIVE = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38"
_MONDO = "MONDO:MONDO:"


class ClinVarReleaseUnavailable(RuntimeError):
    """The release file could not be fetched, or what came is another file."""


class ConditionIds(BaseModel):
    """What `write_condition_ids` wrote."""

    rows: int = 0
    rows_with_ids: int = 0
    names: int = 0
    names_with_id: int = 0
    names_with_several_ids: list[str] = []


def release_vcf(release: dict[str, object], cache_dir: Path) -> Path:
    """The ClinVar VCF of the snapshot's release, from `cache_dir` or ClinVar's archive, its checksum verified."""
    date, expected = str(release.get("clinvar_file_date") or ""), str(release.get("source_sha256") or "")
    if not date or not expected:
        raise ClinVarReleaseUnavailable("the snapshot does not name its ClinVar release and checksum")
    name = f"clinvar_{date.replace('-', '')}.vcf.gz"
    path = cache_dir / name
    if path.exists() and _sha256(path) == expected:
        return path
    cache_dir.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{name}.partial")
    tried: list[str] = []
    for url in (f"{ARCHIVE}/weekly/{name}", f"{ARCHIVE}/archive_2.0/{date[:4]}/{name}"):
        try:
            with requests.get(url, stream=True, timeout=120) as answer:
                answer.raise_for_status()
                with partial.open("wb") as out:
                    for block in answer.iter_content(1 << 20):
                        out.write(block)
        except requests.RequestException as failed:
            tried.append(f"{url}: {failed}")
            continue
        if _sha256(partial) == expected:
            partial.replace(path)
            return path
        tried.append(f"{url}: another file than the snapshot was built from")
    partial.unlink(missing_ok=True)
    raise ClinVarReleaseUnavailable("; ".join(tried))


def mondo_ids(vcf: Path, wanted: set[str]) -> dict[str, set[str]]:
    """Each wanted condition name with every MONDO id ClinVar pairs it with (`MONDO_0008647`, the app's spelling)."""
    found: dict[str, set[str]] = defaultdict(set)
    with gzip.open(vcf, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("#") or _MONDO not in line:
                continue
            info = dict(part.partition("=")[::2] for part in line.rstrip("\n").split("\t")[7].split(";"))
            names, ids = info.get("CLNDN", "").split("|"), info.get("CLNDISDB", "").split("|")
            if len(names) != len(ids):
                continue
            for name, listed in zip(names, ids):
                name = name.replace("_", " ").strip()
                if name in wanted:
                    found[name].update("MONDO_" + i.removeprefix(_MONDO) for i in listed.split(",") if i.startswith(_MONDO))
    return found


def write_condition_ids(spec_dir: Path, vcf: Path) -> ConditionIds:
    """Fill the empty `trait_efo_id` cells of `variants.csv` with the MONDO ids of the row's conditions.

    A name ClinVar pairs with several MONDO ids gets none and is reported: choosing one would be ours, not ClinVar's.
    """
    path = spec_dir / "variants.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns, rows = list(reader.fieldnames or []), list(reader)
    names = {n for row in rows for n in _names(row)}
    ids = mondo_ids(vcf, names)
    result = ConditionIds(
        rows=len(rows), names=len(names), names_with_id=sum(len(i) == 1 for i in ids.values()),
        names_with_several_ids=sorted(n for n, i in ids.items() if len(i) > 1),
    )
    for row in rows:
        if not row.get("trait_efo_id"):
            row["trait_efo_id"] = ";".join(sorted({i for n in _names(row) if len(ids.get(n, ())) == 1 for i in ids[n]}))
        result.rows_with_ids += bool(row["trait_efo_id"])
    if "trait_efo_id" not in columns:
        columns.append("trait_efo_id")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return result


def _names(row: dict[str, str]) -> list[str]:
    return [name.strip() for name in (row.get("phenotype") or "").split("|") if name.strip()]


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
