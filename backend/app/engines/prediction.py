"""Engine 7 — Prediction Intelligence.

A catalogue of local, deterministic machine-learning and time-series routines.
Ask V1 uses the sandbox worker for OLS/Ridge/Lasso regression, K-Means and the
local trend forecast.  The helpers below extend the engine for future routes and
are used by tests; no cloud model or external API is called.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering, DBSCAN, KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import (
    GradientBoostingClassifier,
    GradientBoostingRegressor,
    IsolationForest,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import Lasso, LinearRegression, LogisticRegression, Ridge
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, mean_squared_error, precision_score, r2_score, recall_score, roc_auc_score, silhouette_score
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor, LocalOutlierFactor
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC, SVR
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

REGRESSION_MODELS = {
    "linear_regression": LinearRegression,
    "ridge": Ridge,
    "lasso": Lasso,
    "decision_tree": DecisionTreeRegressor,
    "random_forest": RandomForestRegressor,
    "gradient_boosting": GradientBoostingRegressor,
    "svm": SVR,
    "knn": KNeighborsRegressor,
}
CLASSIFICATION_MODELS = {
    "logistic_regression": LogisticRegression,
    "decision_tree": DecisionTreeClassifier,
    "random_forest": RandomForestClassifier,
    "gradient_boosting": GradientBoostingClassifier,
    "svm": SVC,
    "knn": KNeighborsClassifier,
    "naive_bayes": GaussianNB,
}

ALGORITHM_REGISTRY = {
    "descriptive": ["mean", "median", "mode", "variance", "standard_deviation", "quantiles", "skewness", "kurtosis"],
    "hypothesis_testing": ["welch_ttest", "paired_ttest", "anova", "welch_anova", "mann_whitney", "wilcoxon", "kruskal_wallis", "chi_square", "fisher_exact"],
    "correlation": ["pearson", "spearman", "kendall", "cramers_v"],
    "regression": list(REGRESSION_MODELS.keys()),
    "classification": list(CLASSIFICATION_MODELS.keys()),
    "clustering": ["kmeans", "hierarchical", "dbscan"],
    "dimensionality_reduction": ["pca"],
    "anomaly_detection": ["iqr", "mad", "zscore", "isolation_forest", "lof"],
    "forecasting": ["naive", "seasonal_naive", "local_linear_trend", "exp_smoothing", "arima", "sarima", "sarimax"],
}


def chronological_split(n: int, test_fraction: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    n_test = max(1, int(round(n * test_fraction)))
    n_train = n - n_test
    if n_train < 1:
        n_train = max(1, n - 1)
    return np.arange(n_train), np.arange(n_train, n)


def train_regression(X: np.ndarray, y: np.ndarray, model_name: str = "linear_regression", test_fraction: float = 0.2, random_state: int = 42) -> dict[str, Any]:
    if model_name not in REGRESSION_MODELS:
        raise ValueError(f"Unknown regression model '{model_name}'.")
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    train_idx, test_idx = chronological_split(len(y), test_fraction)
    model = REGRESSION_MODELS[model_name](random_state=random_state) if model_name in ("decision_tree", "random_forest", "gradient_boosting") else REGRESSION_MODELS[model_name]()
    model.fit(X[train_idx], y[train_idx])
    pred = model.predict(X[test_idx])
    baseline_pred = np.full(len(test_idx), float(y[train_idx[-1]]))
    return {
        "task": "regression", "model": model_name, "train_size": int(len(train_idx)), "test_size": int(len(test_idx)),
        "rmse": float(math.sqrt(mean_squared_error(y[test_idx], pred))),
        "mae": float(mean_absolute_error(y[test_idx], pred)),
        "r2": float(r2_score(y[test_idx], pred)) if len(test_idx) > 1 else None,
        "baseline_rmse": float(math.sqrt(mean_squared_error(y[test_idx], baseline_pred))),
        "split": "chronological holdout (no shuffling)",
    }


def train_classifier(X: np.ndarray, y: np.ndarray, model_name: str = "logistic_regression", test_fraction: float = 0.25, random_state: int = 42) -> dict[str, Any]:
    if model_name not in CLASSIFICATION_MODELS:
        raise ValueError(f"Unknown classification model '{model_name}'.")
    X = np.asarray(X, dtype=float)
    y = np.asarray(y)
    labels = np.unique(y)
    if len(labels) < 2:
        raise ValueError("Classification needs at least two classes.")
    # Stratified deterministic split without leakage from the same row.
    rng = np.random.default_rng(random_state)
    train_parts, test_parts = [], []
    for label in labels:
        idx = np.flatnonzero(y == label)
        rng.shuffle(idx)
        n_test = max(1, int(round(len(idx) * test_fraction)))
        if len(idx) - n_test < 1:
            n_test = 0
        test_parts.append(idx[:n_test])
        train_parts.append(idx[n_test:])
    train_idx = np.concatenate(train_parts)
    test_idx = np.concatenate(test_parts)
    scaler = StandardScaler().fit(X[train_idx])
    model_cls = CLASSIFICATION_MODELS[model_name]
    model = model_cls(random_state=random_state) if model_name in ("logistic_regression", "decision_tree", "random_forest", "gradient_boosting") else model_cls()
    if model_name == "logistic_regression":
        model.set_params(max_iter=2000)
    model.fit(scaler.transform(X[train_idx]), y[train_idx])
    pred = model.predict(scaler.transform(X[test_idx]))
    out = {
        "task": "classification", "model": model_name, "train_size": int(len(train_idx)), "test_size": int(len(test_idx)),
        "accuracy": float(accuracy_score(y[test_idx], pred)),
        "precision_macro": float(precision_score(y[test_idx], pred, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y[test_idx], pred, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y[test_idx], pred, average="macro", zero_division=0)),
    }
    if len(labels) == 2 and hasattr(model, "predict_proba"):
        try:
            out["roc_auc"] = float(roc_auc_score((y[test_idx] == labels[1]).astype(int), model.predict_proba(scaler.transform(X[test_idx]))[:, 1]))
        except Exception:
            out["roc_auc"] = None
    return out


def cluster(X: np.ndarray, method: str = "kmeans", n_clusters: int = 3, random_state: int = 42) -> dict[str, Any]:
    X = np.asarray(X, dtype=float)
    if X.ndim != 2 or X.shape[0] < 3:
        raise ValueError("Clustering needs a 2D numeric matrix with at least three rows.")
    if method == "kmeans":
        labels = KMeans(n_clusters=n_clusters, random_state=random_state, n_init=10).fit_predict(X)
    elif method == "hierarchical":
        labels = AgglomerativeClustering(n_clusters=n_clusters).fit_predict(X)
    elif method == "dbscan":
        labels = DBSCAN(eps=0.7, min_samples=5).fit_predict(X)
    else:
        raise ValueError(f"Unknown clustering method '{method}'.")
    unique = [int(v) for v in np.unique(labels)]
    sil = float(silhouette_score(X, labels)) if len(unique) > 1 and len(unique) < len(X) else None
    return {"task": "clustering", "method": method, "labels": labels, "n_clusters_found": len(unique), "silhouette": sil}


def detect_anomalies(X: np.ndarray, method: str = "isolation_forest", random_state: int = 42) -> dict[str, Any]:
    X = np.asarray(X, dtype=float)
    if method == "isolation_forest":
        labels = IsolationForest(random_state=random_state, n_estimators=100, contamination="auto").fit_predict(X)
    elif method == "lof":
        labels = LocalOutlierFactor(n_neighbors=min(20, max(2, len(X) - 1))).fit_predict(X)
    else:
        raise ValueError(f"Unknown anomaly method '{method}'.")
    return {"method": method, "labels": labels, "n_flagged": int((labels == -1).sum()), "n_rows": int(len(X))}


def pca_explained(X: np.ndarray, n_components: int | None = None) -> dict[str, Any]:
    X = np.asarray(X, dtype=float)
    scaler = StandardScaler().fit(X)
    model = PCA(n_components=n_components, random_state=42)
    scores = model.fit_transform(scaler.transform(X))
    return {"explained_variance_ratio": [float(v) for v in model.explained_variance_ratio_], "scores": scores}


def seasonal_naive_forecast(series: np.ndarray, horizon: int, season_length: int) -> np.ndarray:
    series = np.asarray(series, dtype=float)
    if season_length <= 0 or len(series) < season_length:
        return np.repeat(series[-1], horizon)
    last_season = series[-season_length:]
    return np.array([last_season[i % season_length] for i in range(horizon)], dtype=float)


def exp_smoothing_forecast(series: np.ndarray, horizon: int, seasonal_periods: int | None = None) -> dict[str, Any]:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    y = np.asarray(series, dtype=float)
    if len(y) < 4:
        raise ValueError("Exponential smoothing needs at least four observations.")
    try:
        if seasonal_periods and len(y) >= 2 * seasonal_periods:
            model = ExponentialSmoothing(y, trend="add", seasonal="add", seasonal_periods=seasonal_periods, initialization_method="estimated").fit(optimized=True)
        else:
            model = ExponentialSmoothing(y, trend="add", initialization_method="estimated").fit(optimized=True)
        forecast = np.asarray(model.forecast(horizon), dtype=float)
        return {"model": "exp_smoothing", "forecast": forecast, "fitted": np.asarray(model.fittedvalues, dtype=float)}
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Exponential smoothing failed: {exc}") from exc


def arima_forecast(series: np.ndarray, horizon: int, order: tuple[int, int, int] = (1, 1, 1)) -> dict[str, Any]:
    from statsmodels.tsa.arima.model import ARIMA

    y = np.asarray(series, dtype=float)
    if len(y) < max(8, sum(order) + 3):
        raise ValueError("Not enough observations for the requested ARIMA order.")
    model = ARIMA(y, order=order).fit()
    pred = model.get_forecast(horizon)
    mean = np.asarray(pred.predicted_mean, dtype=float)
    ci = np.asarray(pred.conf_int(alpha=0.05), dtype=float)
    return {"model": f"arima{order}", "forecast": mean, "lower": ci[:, 0], "upper": ci[:, 1]}


def algorithm_registry() -> dict[str, Any]:
    return {
        "registry": ALGORITHM_REGISTRY,
        "wired_in_ask": {
            "regression": ["ols", "ridge", "lasso"],
            "clustering": ["kmeans"],
            "forecasting": ["local_linear_trend with chronological holdout and naive baseline"],
            "anomaly_detection": ["iqr", "mad", "zscore", "isolation_forest"],
            "hypothesis_testing": ["welch_t", "anova", "mann_whitney", "kruskal"],
            "correlation": ["pearson", "spearman", "kendall"],
        },
        "implemented_helpers_not_yet_wired_to_ui": {
            "classification": list(CLASSIFICATION_MODELS.keys()),
            "regression_estimators": list(REGRESSION_MODELS.keys()),
            "clustering": ["hierarchical", "dbscan"],
            "dimensionality_reduction": ["pca"],
            "anomaly_detection": ["lof"],
            "forecasting": ["seasonal_naive", "exp_smoothing", "arima"],
            "hypothesis_testing": ["paired_ttest", "wilcoxon", "chi_square", "fisher_exact", "welch_anova"],
            "correlation": ["cramers_v"],
        },
        "note": "No external LLM or hosted prediction API is used. The catalogue is local and deterministic.",
    }
