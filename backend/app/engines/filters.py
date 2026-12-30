"""Include/exclude row filters read from a plain-language question."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import duckdb
import pandas as pd

MAX_DISTINCT = 10000
MAX_CATEGORIES = 200
EXCLUDE = r"(?:excluding|exclude|except(?: for)?|without|other than|not including|not in)"
INCLUDE = r"(?:only for|only in|only from|just for|just in|for|in|from|only|just)"
UNSUPPORTED = (
    r"\b(only|just|not|excluding|exclude|except|without|where|other than|greater than|less than|more than|"
    r"above|below|under|over \d+|before|after|since|during|outside|between \d+|"
    r"january|february|march|april|june|july|august|september|october|november|december|20\d\d)\b"
)
ALLOWED_AFTER_PREPOSITION = {"data", "dataset", "next", "records", "rows", "table", "file", "groups", "values",
                             "days", "weeks", "months", "years", "periods", "columns", "variables", "total"}


def _column_values(csv_path: str) -> dict[str, list[str]]:
    frame = pd.read_csv(csv_path, dtype=str, low_memory=False)
    out = {}
    for column in frame.columns:
        values = frame[column].dropna().unique()
        if not 0 < len(values) <= MAX_DISTINCT:
            continue
        words = [v for v in values if len(v.strip()) >= 3 and re.search(r"[A-Za-z]{2}", v)]
        if words:
            out[column] = words
    return out


def _find_mentions(question: str, values: dict[str, list[str]], columns: list[str]) -> list[tuple]:
    lowered = question.lower()
    reserved = {c.lower() for c in columns}
    candidates = sorted(((v, c) for c, vs in values.items() for v in vs), key=lambda x: -len(x[0]))
    found: list[tuple] = []
    for value, column in candidates:
        needle = value.strip().lower()
        if needle in reserved or needle not in lowered:
            continue
        for match in re.finditer(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", lowered):
            start, end = match.span()
            if not any(start < e and end > s for s, e, _, _ in found):
                found.append((start, end, column, value))
    return sorted(found)


def parse_filters(question: str, csv_path: str, columns: list[str]) -> tuple[list[dict], str, bool, str | None]:
    """Return (filters, question without them, has a bare data value, refusal message)."""
    values = _column_values(csv_path)
    mentions = _find_mentions(question, values, columns)
    filters: list[dict] = []
    spans: list[tuple[int, int]] = []
    bare = False
    index = 0
    while index < len(mentions):
        start, end, column, value = mentions[index]
        cue = re.search(rf"\b({EXCLUDE}|{INCLUDE})\s+(?:the\s+)?$", question[:start], re.I)
        if not cue:
            bare = bare or len(values[column]) <= MAX_CATEGORIES  # ignore words found in free-text columns
            index += 1
            continue
        operator = "not_in" if re.fullmatch(EXCLUDE, cue.group(1), re.I) else "in"
        chosen = [value]
        index += 1
        while index < len(mentions) and mentions[index][2] == column and re.fullmatch(
                r"\s*(,|and|or|&|, and)\s*(?:the\s+)?", question[end:mentions[index][0]], re.I):
            end = mentions[index][1]
            chosen.append(mentions[index][3])
            index += 1
        trailing = re.match(r"\s+only\b", question[end:], re.I)
        if trailing:
            end += trailing.end()
        filters.append({"column": column, "op": operator, "values": chosen})
        spans.append((cue.start(), end))

    cleaned = question
    for start, end in reversed(spans):
        cleaned = cleaned[:start] + " " + cleaned[end:]
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,")

    refusal = "I cannot apply that filter safely. I can only include or exclude exact values, such as 'for France' or 'excluding United Kingdom'."
    if re.search(UNSUPPORTED, cleaned, re.I):
        return filters, cleaned, bare, refusal
    names = [c.lower() for c in columns]
    for match in re.finditer(r"\b(?:for|in|from)\s+(?:(?:the|a|an|all|each|every|this|my|total)\s+)*([A-Za-z_]\w*)", cleaned, re.I):
        word = match.group(1).lower().rstrip("s")
        known = any(word in name for name in names) or match.group(1).lower() in ALLOWED_AFTER_PREPOSITION
        if not known:
            return filters, cleaned, bare, refusal
    return filters, cleaned, bare, None


def describe(filters: list[dict]) -> str:
    return "; ".join(
        f"{f['column']} {'is' if f['op'] == 'in' else 'is not'} {' or '.join(f['values'])}" for f in filters)


def filtered_copy(csv_path: str, filters: list[dict]) -> tuple[str, int]:
    """Filter with DuckDB, separately from the worker's pandas filter. Returns (temp CSV, row count)."""
    def name(text: str) -> str:
        return '"' + text.replace('"', '""') + '"'

    def literal(text: str) -> str:
        return "'" + text.replace("'", "''") + "'"

    clauses = []
    for f in filters:
        column, items = name(f["column"]), ", ".join(literal(v) for v in f["values"])
        clauses.append(f"{column} IN ({items})" if f["op"] == "in" else f"({column} IS NULL OR {column} NOT IN ({items}))")
    target = (Path(tempfile.mkdtemp(prefix="aurelia-filter-")) / "data.csv").as_posix()
    source = f"read_csv({literal(Path(csv_path).as_posix())}, header=true, all_varchar=true)"
    query = f"SELECT * FROM {source} WHERE {' AND '.join(clauses)}"
    with duckdb.connect() as con:
        con.execute(f"COPY ({query}) TO {literal(target)} (HEADER, DELIMITER ',')")
        rows = con.execute(f"SELECT count(*) FROM read_csv({literal(target)}, header=true, all_varchar=true)").fetchone()[0]
    return target, int(rows)
