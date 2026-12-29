# Data quality

## Missing values
Missing cells are counted per column. For inferential analyses, rows with missing values in required columns are excluded listwise unless an approved imputation was applied to the dataset version. High missingness threatens representativeness even when the calculation is numerically correct.

## Duplicate rows
Exact duplicates are rows whose values match in every column. Duplicates can inflate counts and distort averages. Removing duplicates is a cleaning operation that must be previewed and approved, and it creates a new dataset version instead of overwriting the original upload.

## Outliers: IQR and MAD
The 1.5 × IQR rule flags values below Q1 − 1.5 × IQR or above Q3 + 1.5 × IQR. The modified z-score uses 0.6745 × (x − median) / MAD and flags absolute scores above 3.5. A flagged value is a review prompt, not proof of an error. Winsorizing changes data and therefore requires approval.

## Data-quality score
The AURELIA quality score combines completeness, uniqueness, validity, consistency and type conformity into a 0–100 summary. It is a navigation aid, not a statistical guarantee. Always inspect the underlying issue list.

## Dataset versioning
The original uploaded file is immutable. Cleaning operations create a new immutable version with its own profile. Every analysis records the version it used so results remain reproducible.
