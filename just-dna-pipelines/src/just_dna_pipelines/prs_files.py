"""Where a sample's PRS results live on disk, shared by the web UI (writer) and the report (reader).

Kept free of heavy imports: the web UI's compute workers import it, and `report_logic` runs module
discovery when it is imported.
"""

import re

#: The PRS checkpoint beside each sample's normalized parquet (`webui.prs_checkpoint` writes it).
PRS_CHECKPOINT_FILENAME = "prs_results.json"

#: A PGS Catalog score id, as a run asks for one (`annotate --pgs`, the MCP's `start_annotation`).
PGS_ID_PATTERN = re.compile(r"^PGS\d{6}$")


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
