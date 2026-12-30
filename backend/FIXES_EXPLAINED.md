# What changed, line by line

## app/engines/wording.py
1. `"""..."""` describes the file.
2. `from __future__ import annotations` allows newer type hints.
3. `import re` loads text pattern matching.
4. `ID_NAME = ...` recognises ID-like column names such as CustomerID, InvoiceNo and order_id.
5. `QUANTITY_NAMES = ...` lists names a quantity column may have.
6. `def is_identifier(column)` defines the ID test.
7. `return bool(ID_NAME.search(column))` answers yes or no.
8. `def rephrase(...)` rewrites everyday wording.
9. `text = f" {question} "` copies the question.
10. `def swap(...)` defines a find-and-replace helper.
11. `nonlocal text` lets the helper change that copy.
12. `text = re.sub(...)` replaces, ignoring capitals.
13. `swap(... "total")` turns "add up" and "sum up" into "total".
14. The next `swap` removes "in total" and "please".
15. `swap(r"\boverall\b", ...)` turns "overall" into "total".
16. The `typical|usual` swap asks for the median.
17. The `biggest|largest` swap becomes "highest".
18. The `smallest|fewest` swap becomes "lowest".
19. The `per (item|unit)` swap removes that phrase.
20. `quantity = next(...)` finds the quantity column, if any.
21. `if quantity:` applies the next rules only when it exists.
22. `how many units` becomes "total Quantity".
23. Other uses of "units" or "items" become the column name.
24. A question starting "Quantity by" gets "total" in front.
25. `prices = [...]` finds price columns.
26. `if len(prices) == 1:` continues only when there is no doubt.
27. "price" becomes that column's name.
28. `if not re.search(...)` checks there is no grouping word.
29. "highest" then becomes "maximum".
30. "lowest" becomes "minimum".
31. `return ...` tidies spaces and returns the text.
32. `def unknown_group(...)` looks for grouping by a missing column.
33. `"""..."""` describes it.
34. `skip = ...` lists words to ignore after "by".
35. `names = [...]` simplifies the column names.
36. `for match in re.finditer(...)` checks each "by" or "per".
37. `word = ...` takes the word after it.
38. `stem = ...` removes the plural ending.
39. `if stem and ...` checks that no column or known measure matches.
40. `return word` reports the unknown word.
41. `return None` means all is well.
42. `def measured_identifier(...)` looks for calculations on IDs.
43. `"""..."""` describes it.
44. `for column in filter(...)` checks each ID column.
45. `parts = ...` splits CustomerID into Customer and ID.
46. `name = ...` also matches "customer ID" with a space.
47. `for match in ...` finds it in the question.
48. `if not re.search(...)` allows "by CustomerID", which is grouping.
49. `return column` reports the ID being calculated.
50. `return None` means none was.

## app/engines/planning.py
1. `from . import wording` loads the new file.
2. `def _refusal_text(column)` defines the ID message, and `return` supplies it.
3. `columns = [...]` lists the column names.
4. `planning_text = wording.rephrase(...)` rewrites the question; your original text is still shown.
5. `ql`, `q_tokens`, `classification` and `intent` now use the rewritten text.
6. `if intent != "missing_values":` runs the safety checks.
7. `problem = None` starts with no problem.
8. `identifier = ...` looks for an ID calculation.
9. `unknown = ...` looks for a missing grouping column.
10. `if unknown and (...)` leaves cases to the normal follow-up question, and `unknown = None` clears them.
11. `if identifier:` and `elif unknown:` choose the message.
12. `if problem:` and `return` stop before any calculation.
13. `numeric = [...]` now leaves ID columns out of numbers.
14. In `_override_intent`, `if has(...)` recognises "count", "total", "sum" and "add", and `return` picks grouped or single calculation.

## app/engines/filters.py
1. `"total"` was added to the allowed words, so "in total" is no longer treated as a filter.

## Tests
1. `tests/test_wording.py` checks six everyday phrasings and four requests that must not run.
2. `evaluation_set/run_fresh.py` holds 24 extra questions.
