# AURELIA verification and trust

## Trust labels
VERIFIED means all mandatory checks passed: calculations were independently recomputed and agreed within tolerance, schema and input checks passed, invariants held, explanation claims matched results, and no unresolved assumption concern or material sensitivity was found. WARNING means the result is usable with qualifications: assumptions, data quality, small samples or sensitivity to analytical choices limit interpretation. CANNOT ANSWER means a required input, execution step, critical verification check or suitable method is missing.

## Independent recomputation
The primary calculation runs inside an isolated worker process. Verification must recompute important numbers through a separate code path, for example DuckDB SQL versus Pandas, or NumPy least squares versus statsmodels. Reusing the same output object is not independent verification.

## Numerical tolerance
Floating-point agreement uses |primary − independent| ≤ atol + rtol × |independent|. Counts use exact equality. Tolerance must be appropriate for the operation and must never be widened just to turn a failure into a pass.

## Three validity dimensions
Computational correctness asks whether the calculation was performed correctly. Statistical validity asks whether the selected method suits the data and design. Interpretational validity asks whether the explanation matches the evidence and avoids causal overreach. The final trust decision must reflect all three dimensions independently.

## Mathematically invalid results
Examples of failed invariants include group counts that do not sum to rows used, main values outside the [−1, 1] correlation range, p-values outside [0, 1], R² outside [0, 1], a forecast horizon with the wrong number of values, or claims that contradict the computed result. Any critical failure forces CANNOT ANSWER.

## Evidence records
Each check stores a category, name, status, description, expected condition, observed value, tolerance, reason, method, input references and timestamp. A trust label without an evidence record is invalid.
