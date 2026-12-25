"""Where a sample's PRS results live on disk, shared by the web UI (writer) and the report (reader).

Kept free of heavy imports: the web UI's compute workers import it, and `report_logic` runs module
discovery when it is imported.
"""

import os
import re

#: The PRS checkpoint beside each sample's normalized parquet (`webui.prs_checkpoint` writes it).
PRS_CHECKPOINT_FILENAME = "prs_results.json"

#: A PGS Catalog score id, as a run asks for one (`annotate --pgs`, the MCP's `start_annotation`).
PGS_ID_PATTERN = re.compile(r"^PGS\d{6}$")

#: The most score ids one request may name (a PRS job, or the scores of an annotation run): `JUST_DNA_PRS_MAX_IDS`.
#: The limit is about time, not memory. Measured on a whole genome (2026-12-25, 4 cores): a batch peaks near 3 GB
#: whether it holds 1 genome-wide score or 200 ids, and 200 ids took 12.7 minutes for one person. A job holds the
#: one heavy-job slot until it ends, for each person of a cohort in turn, so a request is kept to what ends within
#: minutes a person; a larger set is sent as several requests, which queue and can each be cancelled.
MAX_PGS_IDS_ENV = "JUST_DNA_PRS_MAX_IDS"
DEFAULT_MAX_PGS_IDS = 200
#: How many ids go to just-prs in one batch (`JUST_DNA_PRS_CHUNK_SIZE`): each chunk's rows are cached before the
#: next starts, and a job's progress moves once a chunk. A fixed count, since memory follows the largest score and
#: not the number of scores; 20 small scores take about 30 s, 20 genome-wide ones under 3 minutes, and the 2 to 5 s
#: each batch spends before its first score stays under a tenth of the run.
PRS_CHUNK_SIZE_ENV = "JUST_DNA_PRS_CHUNK_SIZE"
DEFAULT_PRS_CHUNK_SIZE = 20


def _positive_setting(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return max(1, int(raw)) if raw.isdigit() else default


def max_pgs_ids() -> int:
    """The most score ids one request may name (`JUST_DNA_PRS_MAX_IDS`, default 200)."""
    return _positive_setting(MAX_PGS_IDS_ENV, DEFAULT_MAX_PGS_IDS)


def prs_chunk_size() -> int:
    """How many score ids are scored in one batch (`JUST_DNA_PRS_CHUNK_SIZE`, default 20)."""
    return _positive_setting(PRS_CHUNK_SIZE_ENV, DEFAULT_PRS_CHUNK_SIZE)


def check_pgs_id_count(pgs_ids: list[str]) -> None:
    """ValueError when one request names more score ids than `max_pgs_ids()`, saying to split it."""
    limit = max_pgs_ids()
    if len(pgs_ids) > limit:
        raise ValueError(
            f"{len(pgs_ids)} polygenic scores in one request; at most {limit} are scored at once. Send them as "
            f"several requests of up to {limit}: each waits its turn and can be cancelled on its own. "
            f"({MAX_PGS_IDS_ENV} changes the limit.)")


def normalize_pgs_ids(pgs_ids: list[str]) -> list[str]:
    """PGS Catalog ids as asked for, upper-cased, de-duplicated in order; a malformed id raises ValueError."""
    out: list[str] = []
    for raw in pgs_ids:
        pgs_id = raw.strip().upper()
        if not PGS_ID_PATTERN.match(pgs_id):
            raise ValueError(f"not a PGS Catalog score id: {raw!r} (expected PGS followed by six digits)")
        if pgs_id not in out:
            out.append(pgs_id)
    return out
