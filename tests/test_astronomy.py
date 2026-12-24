from datetime import UTC, datetime, timedelta
import numpy as np
import pytest
from qimen_lab.natal.almanac import CYCLE
from qimen_lab.calendar import pillars
from qimen_lab.research.astronomy import sky, raw_indices, terms, date_features


def test_ephemeris_and_no_synthetic_coordinates():
    s = datetime(1984, 2, 4, 5, tzinfo=UTC)
    x = np.asarray(sky(s))
    assert len(x) == len(terms()) == 116
    assert len(terms()) == len(set(terms()))
    assert np.allclose(x[::2] ** 2 + x[1::2] ** 2, 1)
    assert np.isclose(x[28], x[4] * x[1] - x[0] * x[5])
    assert len(sky(s, 22.3, 114.2)) == 117
    assert len(date_features(19840204)) == 119
    with pytest.raises(ValueError):
        sky(s, 0, 0)
    with pytest.raises(ValueError):
        sky(s.replace(tzinfo=None))
    with pytest.raises(ValueError):
        sky(s, 22.3)


def test_raw_cycles_follow_calendar():
    start = datetime(2024, 2, 4)
    for hour in range(24):
        t = start + timedelta(hours=hour)
        assert [CYCLE[j] for j in raw_indices(t, t, True)] == list(pillars(t))
