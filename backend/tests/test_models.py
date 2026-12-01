from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from alphasentry import models


def test_preprocessing_fits_train_only() -> None:
    X_train = pd.DataFrame(
        {
            "return_1": [0.0, 2.0, np.nan, 4.0],
            "volume_ratio_20": [1.0, 1.2, 0.8, 1.1],
        }
    )
    y_train = pd.Series([0, 1, 0, 1])

    pipeline = models.fit_logistic_baseline(X_train, y_train)
    training_statistics = pipeline.named_steps["imputer"].statistics_.copy()
    pipeline.predict_proba(
        pd.DataFrame(
            {
                "return_1": [1_000.0, np.nan],
                "volume_ratio_20": [50.0, 60.0],
            }
        )
    )

    assert training_statistics[0] == pytest.approx(2.0)
    np.testing.assert_array_equal(pipeline.named_steps["imputer"].statistics_, training_statistics)


def test_prevalence_baseline_uses_training_only() -> None:
    result = models.prior_prevalence(pd.Series([0, 1, 1]), count=3)

    np.testing.assert_allclose(result, np.array([2 / 3, 2 / 3, 2 / 3]))
