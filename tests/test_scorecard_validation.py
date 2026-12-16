import pytest

from archon.risk.scorecard import score_workbook, signals


def test_negative_signal_count_raises() -> None:
    counts = dict.fromkeys(signals(), 0)
    first = next(iter(counts))
    counts[first] = -1
    with pytest.raises(ValueError, match="non-negative"):
        score_workbook(counts)


def test_bool_signal_count_raises() -> None:
    counts = dict.fromkeys(signals(), 0)
    first = next(iter(counts))
    counts[first] = True  # type: ignore[assignment]
    with pytest.raises(ValueError, match="non-negative"):
        score_workbook(counts)
