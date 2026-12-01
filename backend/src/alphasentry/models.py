"""Chronological model baselines for AlphaSentry."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def fit_logistic_baseline(X: pd.DataFrame, y: pd.Series) -> Pipeline:
    """Fit an impute-scale-logistic pipeline on supplied training rows only."""
    if not isinstance(X, pd.DataFrame) or X.empty:
        raise ValueError("X must be a nonempty pandas DataFrame")
    target = pd.to_numeric(y, errors="coerce")
    if len(target) != len(X) or target.isna().any() or not target.isin([0, 1]).all():
        raise ValueError("y must be a binary target aligned with X")
    if target.nunique() != 2:
        raise ValueError("logistic baseline requires both target classes")

    pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scaler", StandardScaler()),
            (
                "classifier",
                LogisticRegression(max_iter=1_000, random_state=0),
            ),
        ]
    )
    return pipeline.fit(X, target.astype(int))


def prior_prevalence(y_train: pd.Series, count: int) -> np.ndarray:
    """Repeat training prevalence as a no-skill probability baseline."""
    if not isinstance(count, int) or count < 0:
        raise ValueError("count must be a nonnegative integer")
    target = pd.to_numeric(y_train, errors="coerce")
    if target.empty or target.isna().any() or not target.isin([0, 1]).all():
        raise ValueError("y_train must be a nonempty binary target")
    return np.full(count, float(target.mean()))
