"""Curated sample datasets and golden benchmark datasets.

All data here is synthetic and clearly labelled.  No row comes from a live
external source.  Golden datasets have small, inspectable expected answers.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _sales_sample() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    n = 180
    regions = np.array(["North", "South", "East", "West"])
    products = np.array(["Analytics Suite", "Forecast Module", "Data Connector", "Report Builder", "Quality Monitor"])
    base_price = {"Analytics Suite": 120.0, "Forecast Module": 90.0, "Data Connector": 60.0, "Report Builder": 45.0, "Quality Monitor": 80.0}
    region_factor = {"North": 1.25, "South": 1.08, "East": 0.92, "West": 0.82}
    region = rng.choice(regions, size=n, p=[0.28, 0.27, 0.23, 0.22])
    product = rng.choice(products, size=n, p=[0.24, 0.18, 0.2, 0.2, 0.18])
    units = rng.integers(1, 16, size=n)
    unit_price = np.array([base_price[p] for p in product]) * rng.normal(1.0, 0.045, size=n)
    unit_price = np.round(unit_price, 2)
    sales = np.round(units * unit_price * np.array([region_factor[r] for r in region]), 2)
    marketing = np.round(np.array([region_factor[r] for r in region]) * rng.normal(260, 55, size=n) + units * 14, 2)
    satisfaction = np.clip(rng.normal(4.0, 0.55, size=n) + 0.018 * units, 1, 5).round(2)
    dates = pd.date_range("2025-01-01", periods=n, freq="2D")
    return pd.DataFrame(
        {
            "order_id": [f"ORD-{i + 1:04d}" for i in range(n)],
            "order_date": dates.strftime("%Y-%m-%d"),
            "region": region,
            "product": product,
            "units": units,
            "unit_price": unit_price,
            "sales": sales,
            "marketing_spend": marketing,
            "satisfaction": satisfaction,
        }
    )


def _students_sample() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    n = 96
    department = rng.choice(["Science", "Commerce", "Arts"], size=n, p=[0.4, 0.35, 0.25])
    gender = rng.choice(["Female", "Male"], size=n, p=[0.52, 0.48])
    study_hours = np.round(rng.uniform(1.0, 10.0, size=n), 1)
    attendance = np.round(rng.uniform(62, 100, size=n), 1)
    dept_effect = np.array([{"Science": 6.0, "Commerce": 1.5, "Arts": -2.5}[d] for d in department])
    marks = 18 + 4.4 * study_hours + 0.28 * attendance + dept_effect + rng.normal(0, 5.5, size=n)
    marks = np.clip(marks, 0, 100).round(1)
    return pd.DataFrame(
        {
            "student_id": [f"STU-{i + 1:03d}" for i in range(n)],
            "department": department,
            "gender": gender,
            "study_hours": study_hours,
            "attendance_pct": attendance,
            "marks": marks,
        }
    )


def _monthly_sales_sample() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    n = 36
    dates = pd.date_range("2024-01-01", periods=n, freq="MS")
    t = np.arange(n, dtype=float)
    revenue = 120 + 4.6 * t + 11.0 * np.sin(2 * np.pi * t / 12) + rng.normal(0, 5.0, size=n)
    marketing = 38 + 0.65 * t + rng.normal(0, 2.2, size=n)
    orders = 180 + 5.2 * t + 22 * np.sin(2 * np.pi * t / 12) + rng.normal(0, 11, size=n)
    return pd.DataFrame(
        {
            "month": dates.strftime("%Y-%m-%d"),
            "revenue": revenue.round(2),
            "marketing_spend": marketing.round(2),
            "orders": np.maximum(20, orders).round(0).astype(int),
        }
    )


def _customer_cleanup_sample() -> pd.DataFrame:
    rng = np.random.default_rng(23)
    n = 80
    rows = []
    for i in range(n):
        age = int(np.clip(rng.normal(38, 12), 19, 75))
        spend = round(float(np.clip(rng.normal(420, 110), 80, 850)), 2)
        rows.append(
            {
                "customer_id": f"C-{i + 1:04d}",
                "signup_date": (pd.Timestamp("2024-01-01") + pd.Timedelta(days=int(rng.integers(0, 500)))).strftime("%Y-%m-%d"),
                "age": age if rng.random() > 0.12 else None,
                "segment": str(rng.choice(["Basic", "Plus", "Premium"], p=[0.5, 0.32, 0.18])) if rng.random() > 0.06 else None,
                "annual_spend": spend if rng.random() > 0.10 else None,
                "plan_code": "P-" + str(int(rng.choice([1, 2, 3]))),
            }
        )
    df = pd.DataFrame(rows)
    # Inject exactly 4 duplicates and 3 extreme spend values.
    df = pd.concat([df, df.iloc[[3, 17, 42, 61]].copy()], ignore_index=True)
    for idx, value in ((7, 5000.0), (31, 6400.0), (54, 7200.0)):
        df.loc[idx, "annual_spend"] = value
    df.loc[11, "plan_code"] = "P-2"  # consistency noise
    return df


PRIMARY_SAMPLE_NAME = "Sales orders (synthetic)"
SAMPLE_BUILDERS = {
    "sales": ("Sales orders (synthetic)", "sales_data.csv", "Synthetic B2B sales orders: region, product, units, unit price, sales and marketing spend.", _sales_sample),
    "students": ("Student marks (synthetic)", "student_marks.csv", "Synthetic student marks with department, study hours and attendance.", _students_sample),
    "monthly_sales": ("Monthly revenue series (synthetic)", "monthly_sales.csv", "Synthetic 36-month revenue time series for forecasting.", _monthly_sales_sample),
    "customer_cleanup": ("Customer cleanup practice (synthetic)", "customer_cleanup.csv", "Synthetic customer data with missing values, duplicates and outliers for cleaning practice.", _customer_cleanup_sample),
}


def sample_catalog() -> list[dict[str, str]]:
    return [
        {"key": key, "name": name, "description": desc, "is_synthetic": True}
        for key, (name, filename, desc, _) in SAMPLE_BUILDERS.items()
    ]


def build_sample(key: str) -> tuple[str, str, pd.DataFrame, str]:
    if key not in SAMPLE_BUILDERS:
        raise KeyError(f"Unknown sample dataset '{key}'.")
    name, filename, desc, fn = SAMPLE_BUILDERS[key]
    return name, desc, fn(), filename


# ------------------------- golden benchmark datasets -------------------------
def _golden_correlation() -> pd.DataFrame:
    x = np.arange(1, 21, dtype=float)
    noise = np.array([1, -1, 2, -2, 0, 1.5, -1.5, 2, -2, 0.5, -0.5, 1, -1, 2, -2, 0, 1.5, -1.5, 1, -1], dtype=float)
    y = 2.0 * x + 3.0 + noise
    return pd.DataFrame({"X": x.astype(int), "Y": np.round(y, 2)})


def _golden_regression() -> pd.DataFrame:
    ads = np.arange(1, 21, dtype=float)
    noise = np.array([1, -1, 2, -2, 0, 1.5, -1.5, 2, -2, 0.5, -0.5, 1, -1, 2, -2, 0, 1.5, -1.5, 1, -1], dtype=float)
    sales = 2.0 * ads + 5.0 + noise
    return pd.DataFrame({"Ads": ads.astype(int), "Sales": np.round(sales, 2)})


def _golden_clusters() -> pd.DataFrame:
    centers = [(0.0, 0.0), (10.0, 10.0), (20.0, 0.0)]
    offsets = [(-0.6, -0.4), (-0.2, 0.5), (0.3, -0.3), (0.6, 0.2), (0.0, 0.0), (-0.5, 0.4), (0.4, 0.5), (-0.3, -0.6), (0.7, -0.2), (-0.7, 0.1), (0.2, 0.7), (0.5, -0.5)]
    rows = []
    for ci, (cx, cy) in enumerate(centers, start=1):
        for j, (dx, dy) in enumerate(offsets):
            rows.append({"Record": f"C{ci}-{j + 1}", "X": round(cx + dx, 2), "Y": round(cy + dy, 2)})
    return pd.DataFrame(rows)


def _golden_forecast() -> pd.DataFrame:
    dates = pd.date_range("2023-01-01", periods=24, freq="MS")
    t = np.arange(24, dtype=float)
    revenue = 100 + 4.0 * t + 7.0 * np.sin(2 * np.pi * t / 12)
    return pd.DataFrame({"Month": dates.strftime("%Y-%m-%d"), "Revenue": np.round(revenue, 2)})


GOLDEN_DATASETS: dict[str, tuple[str, str, pd.DataFrame]] = {
    "golden_sales.csv": ("Golden sales by region", "Known-answer dataset: North 100,200; South 150,250.", pd.DataFrame({"Region": ["North", "North", "South", "South"], "Sales": [100, 200, 150, 250]})),
    "golden_marks.csv": ("Golden student marks", "Known-answer dataset: scores 10,20,30,40,50 have mean 30.", pd.DataFrame({"Student": ["S1", "S2", "S3", "S4", "S5"], "Score": [10, 20, 30, 40, 50]})),
    "golden_groups.csv": ("Golden categories and two-group values", "Category/Revenue top-N plus Group/Value for Welch t-test.", pd.DataFrame({"Category": ["Books", "Books", "Toys", "Toys", "Games", "Games", "Garden"], "Revenue": [100, 50, 200, 300, 400, 80, 150], "Group": ["A", "B", "A", "B", "A", "B", "A"], "Value": [12, 22, 14, 25, 16, 24, 18]})),
    "golden_missing.csv": ("Golden missing values", "Known-answer dataset: Alpha has 2 missing, Beta has 1 missing.", pd.DataFrame({"Row": [1, 2, 3, 4, 5], "Alpha": [10, None, 30, None, 50], "Beta": ["x", "y", None, "z", "w"]})),
    "golden_outliers.csv": ("Golden outliers", "Known-answer dataset: 10,11,12,13,14,100 has one IQR outlier.", pd.DataFrame({"Item": list("ABCDEF"), "Value": [10, 11, 12, 13, 14, 100]})),
    "golden_correlation.csv": ("Golden correlation", "Strong positive linear association between X and Y.", _golden_correlation()),
    "golden_regression.csv": ("Golden regression", "Sales ≈ 2×Ads + 5 plus deterministic noise.", _golden_regression()),
    "golden_clusters.csv": ("Golden clusters", "Three well-separated blobs for K-Means with k=3.", _golden_clusters()),
    "golden_forecast.csv": ("Golden monthly revenue", "24-month upward trend with mild annual seasonality.", _golden_forecast()),
}

GOLDEN_GROUP_VALUES = {
    "golden_groups.csv": {
        "Category": {"Books": 150.0, "Toys": 500.0, "Games": 480.0, "Garden": 150.0},
        "Group": ["A", "B"],
    }
}

BENCHMARK_CASES: list[dict[str, Any]] = [
    {"case_id": "B01", "category": "descriptive", "dataset": "golden_marks.csv", "question": "What is the average Score?", "expected_text": "30", "check": {"type": "metric", "key": "mean", "value": 30.0, "tolerance": 1e-6}},
    {"case_id": "B02", "category": "aggregation", "dataset": "golden_sales.csv", "question": "What is the average Sales for each region?", "expected_text": "North: 150; South: 200", "check": {"type": "group_values", "agg": "mean", "values": {"North": 150.0, "South": 200.0}}},
    {"case_id": "B03", "category": "aggregation", "dataset": "golden_groups.csv", "question": "Show the top 2 categories by total revenue", "expected_text": "Toys: 500; Games: 480", "check": {"type": "top_groups", "values": {"Toys": 500.0, "Games": 480.0}}},
    {"case_id": "B04", "category": "missing_values", "dataset": "golden_missing.csv", "question": "Find missing values", "expected_text": "3 missing cells: Alpha=2, Beta=1", "check": {"type": "missing", "total": 3, "values": {"Alpha": 2, "Beta": 1}}},
    {"case_id": "B05", "category": "outlier_detection", "dataset": "golden_outliers.csv", "question": "Find outliers in Value", "expected_text": "1 outlier in Value", "check": {"type": "metric", "key": "outliers::Value", "value": 1, "tolerance": 0}},
    {"case_id": "B06", "category": "correlation", "dataset": "golden_correlation.csv", "question": "Show the correlation between X and Y", "expected_text": "Strong positive Pearson correlation (r ≥ 0.9)", "check": {"type": "min_metric", "key_prefix": "r::", "min": 0.9}},
    {"case_id": "B07", "category": "hypothesis_testing", "dataset": "golden_groups.csv", "question": "Is there a significant difference in Value between group A and group B?", "expected_text": "Significant difference, p < 0.05", "check": {"type": "p_less_than", "value": 0.05}},
    {"case_id": "B08", "category": "regression", "dataset": "golden_regression.csv", "question": "Run a regression of Sales on Ads", "expected_text": "Positive Ads coefficient and R² ≥ 0.9", "check": {"type": "regression_positive", "feature": "Ads", "min_r2": 0.9}},
    {"case_id": "B09", "category": "clustering", "dataset": "golden_clusters.csv", "question": "Cluster the records into 3 groups using X and Y", "expected_text": "3 clusters found", "check": {"type": "clusters", "k": 3}},
    {"case_id": "B10", "category": "forecasting", "dataset": "golden_forecast.csv", "question": "Forecast Revenue for the next 3 months", "expected_text": "Next forecast between 150 and 250; holdout MAE < 15", "check": {"type": "forecast_range", "key": "forecast::1", "low": 150.0, "high": 250.0, "mae_max": 15.0}},
    {"case_id": "B11", "category": "ambiguous", "dataset": "golden_sales.csv", "question": "Show me the numbers", "expected_text": "Clarification requested; no execution until the question is clarified", "check": {"type": "clarify_or_unsupported"}},
    {"case_id": "B12", "category": "unanswerable", "dataset": "golden_sales.csv", "question": "What is the weather in Paris today?", "expected_text": "Cannot answer from the dataset; no fabricated result", "check": {"type": "cannot_answer"}},
]
