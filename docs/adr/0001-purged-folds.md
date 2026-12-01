# 0001 · Keep sessions together in purged folds

A close-of-session feature can have a label that uses the next session. Randomly splitting rows could put future information in training, or put two symbols from the same date on opposite sides of a boundary.

Split on sorted, unique sessions. Train on an expanding window, calibrate on the next validation window, then score a later test window. The published next-session experiment leaves one session unused at each boundary. The gap costs observations; it does not certify the calendar or protect an arbitrary longer label horizon.

[Split implementation](../../backend/src/alphasentry/evaluation.py) · [Fold tests](../../backend/tests/test_evaluation.py)
