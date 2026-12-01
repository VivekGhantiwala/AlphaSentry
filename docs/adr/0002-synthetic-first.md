# 0002 · Publish a synthetic evaluation first

A reader needs to reproduce the evaluation without an account or permission to redistribute market history. Use fictional instruments and seeded independent random walks, then run the production evaluation against the prior-return baseline. Before shuffling labels within training and calibration partitions, verify that the unshuffled control reproduces production predictions, folds and metrics.

This makes changes to timing, selection or scoring observable. It cannot establish market skill. The spread across generator seeds is not a confidence interval on the primary run's paired difference.

[Measured inputs and results](../assets/evaluation/evaluation-summary.json) · [Control tests](../../scripts/tests/test_report.py)
