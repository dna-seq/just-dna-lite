"""Row filters of the paged table routes: ``filter=<column>:<op>[:<value>]``, repeated, joined with AND.

The grammar, as the routes of `sample_files` take it:

- ``<column>`` is one of the table's columns. It is found by matching the text against the table's own column
  names, the longest that the text starts with followed by ``:``, so a column name may itself hold a colon
  and needs no escape.
- ``<op>`` is one of `OPS`: ``contains``, ``eq``, ``gt``, ``lt``, ``ge``, ``le``, ``null``, ``notnull``.
- ``<value>`` is everything after the second separator, colons included (``variant_key:eq:1:100:A``). ``null``
  and ``notnull`` take none.

The value is read by the column's type: a whole number for an integer column, a number for a float column,
``true`` or ``false`` for a boolean one, an ISO date or time for a temporal one, the text as it is for a text
column. A value the type cannot read is refused (`BadFilter`), never compared as text. ``contains`` is a
case-insensitive substring on a text column; on a list column it matches a row any of whose elements matches
(a substring for a list of text, equality for a list of numbers). The comparisons are of the column's own
type: text compares as text (``chrom:gt:1`` is not numeric). A null cell matches ``null`` alone.
"""

from __future__ import annotations

from datetime import date, datetime, time

import polars as pl

OPS: tuple[str, ...] = ("contains", "eq", "gt", "lt", "ge", "le", "null", "notnull")
_VALUELESS = frozenset({"null", "notnull"})
_COMPARISONS = frozenset({"eq", "gt", "lt", "ge", "le"})
_TRUE = frozenset({"true", "1", "yes"})
_FALSE = frozenset({"false", "0", "no"})
#: Filters one request may carry: each is one more predicate on every row read.
MAX_FILTERS = 16


class BadFilter(ValueError):
    """A filter the table cannot apply; the message names the column, the operator or the value at fault."""


def _is_text(dtype: pl.DataType) -> bool:
    return dtype in (pl.String, pl.Categorical) or isinstance(dtype, pl.Enum)


def _split(text: str, schema: pl.Schema) -> tuple[str, str, str | None]:
    """``(column, op, value)`` of one filter; the column is the longest of the table's that the text opens with."""
    names = sorted((name for name in schema.names() if text.startswith(f"{name}:")), key=len, reverse=True)
    if not names:
        head = text.split(":", 1)[0]
        raise BadFilter(
            f"filter {text!r}: the table has no column {head!r}; write a filter as column:op:value, "
            f"with op one of {', '.join(OPS)}"
        )
    column = names[0]
    rest = text[len(column) + 1:]
    op, separator, value = rest.partition(":")
    if op not in OPS:
        raise BadFilter(f"filter {text!r}: unknown operator {op!r}; the operators are {', '.join(OPS)}")
    if op in _VALUELESS:
        if separator and value:
            raise BadFilter(f"filter {text!r}: {op} takes no value")
        return column, op, None
    if not separator:
        raise BadFilter(f"filter {text!r}: {op} needs a value, as {column}:{op}:value")
    return column, op, value


def _typed(column: str, dtype: pl.DataType, value: str) -> object:
    """*value* as a Python value of the column's type; `BadFilter` where the type cannot read it."""
    if dtype.is_integer():
        try:
            return int(value)
        except ValueError:
            raise BadFilter(
                f"column {column!r} holds whole numbers ({dtype}), and {value!r} is not one") from None
    if dtype.is_float() or dtype.is_decimal():
        try:
            return float(value)
        except ValueError:
            raise BadFilter(f"column {column!r} holds numbers ({dtype}), and {value!r} is not one") from None
    if dtype == pl.Boolean:
        lowered = value.lower()
        if lowered not in _TRUE | _FALSE:
            raise BadFilter(f"column {column!r} holds true or false, and {value!r} is neither")
        return lowered in _TRUE
    if dtype.is_temporal():
        parser = {pl.Date: date.fromisoformat, pl.Time: time.fromisoformat}.get(dtype.base_type(), datetime.fromisoformat)
        try:
            return parser(value)
        except ValueError:
            raise BadFilter(
                f"column {column!r} holds {dtype} values, and {value!r} is not an ISO date or time") from None
    if _is_text(dtype):
        return value
    raise BadFilter(f"column {column!r} holds {dtype} values, which only null and notnull can filter")


def _compare(expr: pl.Expr, op: str, value: object) -> pl.Expr:
    if op == "eq":
        return expr == value
    if op == "gt":
        return expr > value
    if op == "lt":
        return expr < value
    if op == "ge":
        return expr >= value
    return expr <= value


def _text_contains(expr: pl.Expr, value: str) -> pl.Expr:
    return expr.cast(pl.String).str.to_lowercase().str.contains(value.lower(), literal=True)


def _one(text: str, schema: pl.Schema) -> pl.Expr:
    column, op, value = _split(text, schema)
    dtype = schema[column]
    cell = pl.col(column)
    if op == "null":
        return cell.is_null()
    if op == "notnull":
        return cell.is_not_null()
    assert value is not None
    if isinstance(dtype, (pl.List, pl.Array)):
        if op != "contains":
            raise BadFilter(
                f"column {column!r} holds lists ({dtype}); contains, null and notnull filter it, {op} does not")
        inner = dtype.inner
        if _is_text(inner):
            return cell.list.eval(_text_contains(pl.element(), value)).list.any()
        element = _typed(column, inner, value)
        return cell.list.eval(pl.element() == element).list.any()
    if op == "contains":
        if not _is_text(dtype):
            raise BadFilter(
                f"column {column!r} holds {dtype} values; contains is for text and lists, "
                f"use eq, gt, lt, ge or le")
        return _text_contains(cell, value)
    typed = _typed(column, dtype, value)
    if _is_text(dtype):
        cell = cell.cast(pl.String)
    return _compare(cell, op, typed)


def filter_expr(filters: list[str], schema: pl.Schema) -> pl.Expr | None:
    """The predicate *filters* state together (AND), or None for none; `BadFilter` names the first at fault.

    A null verdict (a null cell under any operator but ``null``) is a row left out.
    """
    if not filters:
        return None
    if len(filters) > MAX_FILTERS:
        raise BadFilter(f"{len(filters)} filters given; a request takes at most {MAX_FILTERS}")
    combined: pl.Expr | None = None
    for text in filters:
        one = _one(text, schema).fill_null(False)
        combined = one if combined is None else combined & one
    return combined
