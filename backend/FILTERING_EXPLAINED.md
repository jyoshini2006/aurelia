# How filtering works

## app/engines/filters.py, line by line

1. `"""Include/exclude row filters read from a plain-language question."""`
   Describes the file.
2. `from __future__ import annotations`
   Lets newer type hints work.
3. `import re`
   Text pattern matching, used to read the question.
4. `import tempfile`
   Creates temporary folders.
5. `from pathlib import Path`
   Handles file paths.
6. `import duckdb`
   DuckDB, the independent filtering engine.
7. `import pandas as pd`
   pandas, to read the data values.
8. `MAX_DISTINCT = 10000`
   Columns with more different values than this are not searched.
9. `MAX_CATEGORIES = 200`
   Only columns up to this size count when a value appears without 'for' or 'excluding'.
10. `EXCLUDE = r"(?:excluding|exclude|except(?: for)?|without|other than|not including|not in)"`
   Words that mean 'leave these out'.
11. `INCLUDE = r"(?:only for|only in|only from|just for|just in|for|in|from|only|just)"`
   Words that mean 'keep only these'.
12. `UNSUPPORTED = (`
   Start of the list of filter words that are not supported.
13. `r"\b(only|just|not|excluding|exclude|except|without|where|other than|greater than|less than|more than|"`
   Words such as above, below and only.
14. `r"above|below|under|over \d+|before|after|since|during|outside|between \d+|"`
   More such words: ranges and time.
15. `r"january|february|march|april|june|july|august|september|october|november|december|20\d\d)\b"`
   Month names and years (dates are not supported yet).
16. `)`
   End of that list.
17. `ALLOWED_AFTER_PREPOSITION = {"data", "dataset", "next", "records", "rows", "table", "file", "groups", "values",`
   Ordinary words allowed after 'for', 'in' or 'from'.
18. `"days", "weeks", "months", "years", "periods", "columns", "variables"}`
   Rest of that list.
19. `def _column_values(csv_path: str) -> dict[str, list[str]]:`
   Function that collects the values found in each column.
20. `frame = pd.read_csv(csv_path, dtype=str, low_memory=False)`
   Reads every cell as text so values stay exactly as written.
21. `out = {}`
   Empty result to fill.
22. `for column in frame.columns:`
   Goes through each column.
23. `values = frame[column].dropna().unique()`
   Gets its different values, ignoring blanks.
24. `if not 0 < len(values) <= MAX_DISTINCT:`
   Checks whether the column is empty or too large.
25. `continue`
   Skips it if so.
26. `words = [v for v in values if len(v.strip()) >= 3 and re.search(r"[A-Za-z]{2}", v)]`
   Keeps values of 3+ characters containing letters, so numbers and codes are not mistaken for filters.
27. `if words:`
   Checks that something is left.
28. `out[column] = words`
   Stores those values under the column name.
29. `return out`
   Returns the result.
30. `def _find_mentions(question: str, values: dict[str, list[str]], columns: list[str]) -> list[tuple]:`
   Function that finds data values named in the question.
31. `lowered = question.lower()`
   Lower-cases the question so capitals do not matter.
32. `reserved = {c.lower() for c in columns}`
   Column names, which are never treated as values.
33. `candidates = sorted(((v, c) for c, vs in values.items() for v in vs), key=lambda x: -len(x[0]))`
   Lists every value, longest first, so 'United Kingdom' beats a shorter match.
34. `found: list[tuple] = []`
   Matches found so far.
35. `for value, column in candidates:`
   Tries each value.
36. `needle = value.strip().lower()`
   Normalises its spacing and capitals.
37. `if needle in reserved or needle not in lowered:`
   Skips column names and values not in the question.
38. `continue`
   Continues the skip.
39. `for match in re.finditer(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", lowered):`
   Looks for whole-word matches only.
40. `start, end = match.span()`
   Notes where the match starts and ends.
41. `if not any(start < e and end > s for s, e, _, _ in found):`
   Ignores it if it overlaps a longer match.
42. `found.append((start, end, column, value))`
   Saves the match.
43. `return sorted(found)`
   Returns matches in question order.
44. `def parse_filters(question: str, csv_path: str, columns: list[str]) -> tuple[list[dict], str, bool, str | None]:`
   The main function that reads filters from a question.
45. `"""Return (filters, question without them, has a bare data value, refusal message)."""`
   Says what it returns.
46. `values = _column_values(csv_path)`
   Loads the values.
47. `mentions = _find_mentions(question, values, columns)`
   Finds the ones named in the question.
48. `filters: list[dict] = []`
   The filters understood.
49. `spans: list[tuple[int, int]] = []`
   The parts of the question to remove.
50. `bare = False`
   Becomes true if a value has no include or exclude word.
51. `index = 0`
   Position in the list of matches.
52. `while index < len(mentions):`
   Handles each match.
53. `start, end, column, value = mentions[index]`
   Unpacks it.
54. `cue = re.search(rf"\b({EXCLUDE}|{INCLUDE})\s+(?:the\s+)?$", question[:start], re.I)`
   Looks for a cue such as 'for' or 'excluding' just before the value.
55. `if not cue:`
   Checks whether there is none.
56. `bare = bare or len(values[column]) <= MAX_CATEGORIES  # ignore words found in free-text columns`
   Flags it, but only for category columns, not free text.
57. `index += 1`
   Moves on.
58. `continue`
   Skips to the next match.
59. `operator = "not_in" if re.fullmatch(EXCLUDE, cue.group(1), re.I) else "in"`
   Decides between include and exclude.
60. `chosen = [value]`
   Starts the list of values for this filter.
61. `index += 1`
   Moves to the next match.
62. `while index < len(mentions) and mentions[index][2] == column and re.fullmatch(`
   Checks for more values of the same column.
63. `r"\s*(,|and|or|&|, and)\s*(?:the\s+)?", question[end:mentions[index][0]], re.I):`
   joined by commas, 'and' or 'or'.
64. `end = mentions[index][1]`
   Extends the end of the filter.
65. `chosen.append(mentions[index][3])`
   Adds the value.
66. `index += 1`
   Moves on.
67. `trailing = re.match(r"\s+only\b", question[end:], re.I)`
   Notices a trailing 'only'.
68. `if trailing:`
   If present,
69. `end += trailing.end()`
   includes it in the removed text.
70. `filters.append({"column": column, "op": operator, "values": chosen})`
   Records the filter.
71. `spans.append((cue.start(), end))`
   Records the text to remove.
72. `cleaned = question`
   Starts from the original question.
73. `for start, end in reversed(spans):`
   Removes from the end, so earlier positions stay correct.
74. `cleaned = cleaned[:start] + " " + cleaned[end:]`
   Cuts out the filter phrase.
75. `cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,")`
   Tidies spaces and commas.
76. `refusal = "I cannot apply that filter safely. I can only include or exclude exact values, such as 'for France' or 'excluding United Kingdom'."`
   The message shown when a filter cannot be handled.
77. `if re.search(UNSUPPORTED, cleaned, re.I):`
   Checks for unsupported filter words left over.
78. `return filters, cleaned, bare, refusal`
   Refuses if found.
79. `names = [c.lower() for c in columns]`
   Lower-case column names.
80. `for match in re.finditer(r"\b(?:for|in|from)\s+(?:(?:the|a|an|all|each|every|this|my|total)\s+)*([A-Za-z_]\w*)", cleaned, re.I):`
   Looks for anything else after 'for', 'in' or 'from'.
81. `word = match.group(1).lower().rstrip("s")`
   Takes that word, without a plural 's'.
82. `known = any(word in name for name in names) or match.group(1).lower() in ALLOWED_AFTER_PREPOSITION`
   Checks it is a column or an ordinary word.
83. `if not known:`
   If it is neither,
84. `return filters, cleaned, bare, refusal`
   refuses, so 'for Narnia' never returns an overall total.
85. `return filters, cleaned, bare, None`
   Returns the accepted filters and the shortened question.
86. `def describe(filters: list[dict]) -> str:`
   Function that writes the filter in plain words.
87. `return "; ".join(`
   Joins the filters into one sentence.
88. `f"{f['column']} {'is' if f['op'] == 'in' else 'is not'} {' or '.join(f['values'])}" for f in filters)`
   Continues that sentence.
89. `def filtered_copy(csv_path: str, filters: list[dict]) -> tuple[str, int]:`
   Function for the independent filter.
90. `"""Filter with DuckDB, separately from the worker's pandas filter. Returns (temp CSV, row count)."""`
   Says what it does.
91. `def name(text: str) -> str:`
   Helper that safely quotes a column name.
92. `return '"' + text.replace('"', '""') + '"'`
   Returns the quoted name.
93. `def literal(text: str) -> str:`
   Helper that safely quotes a value.
94. `return "'" + text.replace("'", "''") + "'"`
   Returns the quoted value, preventing broken SQL.
95. `clauses = []`
   Conditions to apply.
96. `for f in filters:`
   One condition per filter.
97. `column, items = name(f["column"]), ", ".join(literal(v) for v in f["values"])`
   Quotes the column and values.
98. `clauses.append(f"{column} IN ({items})" if f["op"] == "in" else f"({column} IS NULL OR {column} NOT IN ({items}))")`
   Builds include or exclude; blank cells stay when excluding.
99. `target = (Path(tempfile.mkdtemp(prefix="aurelia-filter-")) / "data.csv").as_posix()`
   Chooses a temporary output file.
100. `source = f"read_csv({literal(Path(csv_path).as_posix())}, header=true, all_varchar=true)"`
   Reads the original data as text.
101. `query = f"SELECT * FROM {source} WHERE {' AND '.join(clauses)}"`
   Selects rows meeting every condition.
102. `with duckdb.connect() as con:`
   Opens a DuckDB connection.
103. `con.execute(f"COPY ({query}) TO {literal(target)} (HEADER, DELIMITER ',')")`
   Writes the filtered rows to the temporary file.
104. `rows = con.execute(f"SELECT count(*) FROM read_csv({literal(target)}, header=true, all_varchar=true)").fetchone()[0]`
   Counts them.
105. `return target, int(rows)`
   Returns the file and row count.

## Changes in the other files, line by line

### orchestrator.py
1. `from .engines import filters as row_filters` loads the new module.
2. `_prepare_plan(..., csv_path)` now receives the data file.
3. `columns = [...]` lists the column names.
4. `found, cleaned, bare, refusal = row_filters.parse_filters(...)` reads the filters.
5. `get_planner().create_plan(cleaned, profile)` plans the question without the filter words.
6. `if not refusal and bare ...` catches a value with no include or exclude word (comparisons are allowed).
7. `refusal = ...` sets that message.
8. `if refusal and ...` checks for a refusal, and `plan.update(...)` marks it Cannot answer.
9. `elif found:` handles accepted filters.
10. `text = ...`, `plan["filters"]`, `plan["summary"]` and `plan["assumptions"]` store the filter and show it in the plan.
11. The two `_prepare_plan` calls now pass the dataset version's CSV path.

### planning.py
1. The old `_asks_for_filter` guard is removed.
2. `rebuilt = self._finish(...)` rebuilds an edited plan.
3. `if rebuilt.get("filters"):` checks for filters.
4. `text = ...` writes them in words.
5. `rebuilt["summary"] = ...` keeps them visible after an edit.
6. `return rebuilt` returns the plan.

### worker_runtime.py
1. `filters = plan.get("filters") or []` reads the filters.
2. `df = pd.read_csv(..., dtype=...)` reads filtered columns as text.
3. `for f in filters:` handles each one.
4. `matches = df[...].isin(...)` marks matching rows.
5. `df = df[matches if ... else ~matches]` keeps or removes them.
6. `df = df.reset_index(drop=True)` renumbers the rows.
7. `if filters and df.empty:` and `raise ValueError(...)` stop if nothing matches.
8. `if filters:` and `text = ...` describe the filter.
9. `result["summary"] = ...` puts it at the start of the answer.
10. `result.setdefault(...)["filtered_rows"] = len(df)` records the row count for checking.

### verification.py
1. `import shutil` and `row_filters` load cleanup and the DuckDB filter.
2. The new `verify` reads the plan's filters.
3. `if not filters:` runs the normal checks unchanged.
4. `path, rows = row_filters.filtered_copy(...)` filters independently.
5. `try:` begins the checks on that file.
6. `worker_rows = ...` reads the worker's row count.
7. `evidence = ...` records both counts.
8. `check = _check(...)` fails the result if the counts differ.
9. `return self._verify_rows(...)` runs all other checks on the filtered rows.
10. `finally:` and `shutil.rmtree(...)` delete the temporary file.
11. `_verify_rows` is the old `verify`, and `checks = list(extra_checks or [])` includes the new row check.

### codegen.py
1. `if plan.get("filters"):` checks for filters.
2. `inner = build_sql_artifact(...)` builds the usual SQL.
3. `note = ...` describes the filter.
4. `return ... + inner` adds that note as a comment above the SQL. It is a note, not an executable filter.

### tests/test_filters.py
These 14 tests check filtered totals, refusals, and that free-text values such as "missing" do not block ordinary questions.
