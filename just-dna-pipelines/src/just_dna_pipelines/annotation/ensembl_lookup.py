"""Which rows of Ensembl's list are a sample's changes, however either side writes them.

One change has many spellings. A caller writes a one-letter deletion in a repeat as `AT>A`; Ensembl's file writes the
whole repeat, `ATTTTT>ATTTT`; a record with two alternatives pads both to one `ref` (`GAA>G,GA`). Compared as text they
never met: on one whole genome 44 % of the insertions and deletions, and no record with several alternatives, had an
Ensembl annotation (measured against VEP, 2026-12-29). So both sides are cut to the change itself: the letters shared at
the end go first, then those shared at the start, one letter always staying on each side. Two spellings that come to the
same position and letters are the same change, with no reference sequence needed. The other way round is not promised: a
change a caller did not write at its leftmost place can still be missed, never matched wrongly.

The normalized parquet joins a record's alternatives with `|`. Each alternative is looked up by itself; symbolic ones
(`<*>`, `*`) are no sequence and are left alone.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import polars as pl

#: How many letters before a change the list's own spelling of it is looked for, where only a few changes are asked
#: (`core_rows_of`). The longest padding on chromosomes 21 and 22 is 11 letters.
PADDING = 32

#: A number for each sample row (its row in the normalized parquet), its alternative (from 1), and how many of the
#: record's alternatives are sequences.
SAMPLE_ROW = "_sample_row"
ALLELE = "_allele"
SEQUENCES = "_sequences"


def trimmed(start: int, ref: str, alt: str) -> tuple[int, str, str]:
    """The change alone: shared letters cut at the end, then at the start, one letter kept on each side."""
    while len(ref) > 1 and len(alt) > 1 and ref[-1] == alt[-1]:
        ref, alt = ref[:-1], alt[:-1]
    while len(ref) > 1 and len(alt) > 1 and ref[0] == alt[0]:
        start, ref, alt = start + 1, ref[1:], alt[1:]
    return start, ref, alt


def _trimmed_sql(source: str, columns: str) -> str:
    """`trimmed` in DuckDB: *source*'s rows with `s`, `r`, `a` beside *columns*."""
    def shared(side: str, ref: str, alt: str) -> str:
        return (f"CASE WHEN length({ref}) > 1 AND length({alt}) > 1 AND {side}({ref}, 1) = {side}({alt}, 1) "
                f"THEN len(list_filter(range(1, least(length({ref}), length({alt}))), "
                f"lambda i: {side}({ref}, i) = {side}({alt}, i))) ELSE 0 END")

    return f"""
        SELECT {columns}, (start + _head)::UINTEGER AS s, substr(_r, _head + 1) AS r, substr(_a, _head + 1) AS a
        FROM (SELECT *, {shared("left", "_r", "_a")} AS _head FROM (
            SELECT *, left(ref, length(ref) - _tail) AS _r, left(alt, length(alt) - _tail) AS _a
            FROM (SELECT *, {shared("right", "ref", "alt")} AS _tail FROM {source})))
    """


def match_sample_to_core(con: duckdb.DuckDBPyConnection, sample_parquet: Path, core: str, extra: list[str]) -> None:
    """Make two temporary tables: `wanted`, a row per alternative of each sample row, and `matched`, a row per core row
    an alternative is, with the core's *extra* columns. *core* is a view of the list (chrom, start, ref, alt, ...)."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE wanted AS
        WITH written AS (
            SELECT file_row_number AS {SAMPLE_ROW}, chrom, start, ref,
                   unnest(string_split(alt, '|')) AS alt, generate_subscripts(string_split(alt, '|'), 1) AS {ALLELE}
            FROM read_parquet('{sample_parquet}', file_row_number = true)
        ), counted AS (
            SELECT *, regexp_full_match(alt, '[A-Za-z]+') AS _sequence FROM written
        ), numbered AS (
            SELECT *, (count(*) FILTER (_sequence) OVER (PARTITION BY {SAMPLE_ROW}))::INTEGER AS {SEQUENCES} FROM counted
        )
        {_trimmed_sql("numbered", f"{SAMPLE_ROW}, {ALLELE}, {SEQUENCES}, _sequence, chrom, start")}
    """)
    # The rows at the places the changes start at or one letter before (4,776 of chr22's rows are padded by one letter),
    # and every row padded by two letters or more (46 there), wherever it lies. A row is of that kind when both alleles
    # open on the same two letters and the ending they share stops short of the third. One read of the list
    # (a left join and a filter: the same with OR ... IN cannot use a hash join, and two reads take twice as long).
    kept = "".join(f", {column}" for column in extra)
    shorter = "least(length(ref), length(alt))"
    deep = (f"length(ref) > 2 AND length(alt) > 2 AND left(ref, 2) = left(alt, 2) "
            f"AND right(ref, {shorter} - 2) <> right(alt, {shorter} - 2)")
    # Named as literals, so that a sample of one chromosome opens that chromosome's file alone.
    chroms = [str(row[0]) for row in con.execute("SELECT DISTINCT chrom FROM wanted WHERE _sequence ORDER BY 1").fetchall()]
    here = "chrom IN ({})".format(", ".join("'{}'".format(c.replace("'", "''")) for c in chroms) or "NULL")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE listed AS
        SELECT chrom, start, ref, alt{kept} FROM {core}
        LEFT JOIN (
            SELECT chrom, start, true AS asked FROM (
                SELECT chrom, s AS start FROM wanted WHERE _sequence
                UNION SELECT chrom, start FROM wanted WHERE _sequence
                UNION SELECT chrom, s - 1 AS start FROM wanted WHERE _sequence AND s > 1)
        ) AS places USING (chrom, start)
        WHERE {here} AND (asked OR ({deep}))
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE matched AS
        SELECT w.{SAMPLE_ROW}, w.{ALLELE}, w.{SEQUENCES}, w.chrom{"".join(f", c.{column}" for column in extra)}
        FROM (SELECT * FROM wanted WHERE _sequence) w
        JOIN ({_trimmed_sql("listed", f"chrom{kept}")}) c USING (chrom, s, r, a)
    """)
    con.execute("DROP TABLE listed")


def core_rows_of(core_file: Path, asked: pl.DataFrame) -> pl.DataFrame:
    """The core rows (`row_idx`) of each change asked, for a few changes on one chromosome.

    *asked* has `chrom`, `start`, `ref`, `alt`; the answer keeps them as asked. An empty `ref` states none: such a row
    takes every change listed at its position with its `alt`, as written.
    """
    keys = {(int(s), r, a): trimmed(int(s), r, a) for s, r, a in asked.select("start", "ref", "alt").iter_rows()}
    starts = sorted({place for (start, _, _), (cut, _, _) in keys.items() for place in (start, *range(max(cut - PADDING, 1), cut + 1))})
    listed = (pl.scan_parquet(core_file)
              .filter(pl.col("start").is_between(starts[0], starts[-1]) & pl.col("start").is_in(starts))
              .select("start", "ref", "alt", "row_idx").collect())
    by_change: dict[tuple[int, str, str], list[int]] = {}
    by_letter: dict[tuple[int, str], list[int]] = {}
    for start, ref, alt, row in listed.iter_rows():
        by_change.setdefault(trimmed(start, ref, alt), []).append(row)
        by_letter.setdefault((start, alt), []).append(row)
    chrom = asked["chrom"][0]
    rows = [(chrom, start, ref, alt, row) for (start, ref, alt), cut in keys.items()
            for row in (by_change.get(cut, []) if ref else by_letter.get((start, alt), []))]
    return pl.DataFrame(rows, orient="row", schema={**{c: asked.schema[c] for c in ("chrom", "start", "ref", "alt")},
                                                    "row_idx": listed.schema["row_idx"]})
