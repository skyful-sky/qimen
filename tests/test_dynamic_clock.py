from datetime import UTC, datetime, timedelta

import pytest

from qimen_lab.dynamic.clocks import clock, general, moment
from qimen_lab.dynamic.plates import DOORS, GODS, RING, STARS, YI, daily, layout, rotate
from qimen_lab.natal.almanac import CYCLE, terms


def test_all_rotations_and_rank():
    for sign in (-1, 1):
        for ju in range(1, 10):
            for idx in range(60):
                p = rotate(sign, ju, idx)
                assert set(p.earth[1:]) == set(YI)
                assert set(p.door) == set(DOORS) and set(p.star) == set(STARS)
                assert set(p.god) == set(GODS) and p.god[p.god.index("值符")] == "值符"
                assert p.earth[ju] == "戊"
                assert len({p.position(j) for j in range(10)}) == 8
                assert len(set(p.sky)) == len(RING) == 8
                if idx % 10 == 0:
                    assert p.gate_rot == p.star_rot == 0
    for i in range(60):
        for yang in (True, False):
            stars, doors = daily(yang, i)
            assert len(set(stars)) == 9 and set(doors) == set(DOORS)
    assert daily(True, 0)[1][0] == "休"
    assert daily(False, 0)[1][4] == "休"


def test_exact_terms_and_ten_minute_pillar():
    a = moment(datetime(2024, 5, 12, 5, 13, tzinfo=UTC), 480)
    assert (CYCLE[a.day], CYCLE[a.hour], CYCLE[a.minute]) == ("丙子", "乙未", "丁丑")
    assert layout(a, "minute")[:2] == (-1, 9)
    assert moment(datetime(2024, 5, 12, 5, 19, tzinfo=UTC), 480).minute == a.minute
    assert moment(datetime(2024, 5, 12, 5, 20, tzinfo=UTC), 480).minute == a.minute + 1
    for i, ts in enumerate(terms(2024)[0][2:]):
        t = (ts - timedelta(hours=8)).replace(tzinfo=UTC)
        b = moment(t - timedelta(milliseconds=1), -300)
        c = moment(t, 480)
        assert c.term == (i + 1) % 24 and c.term == (b.term + 1) % 24
        assert c.elapsed == 0
        assert general(b.term, c.term % 2 == 1) != general(c.term, c.term % 2 == 1)
        for method in ("chaibu", "zhirun", "maoshan", "yin", "minute"):
            assert 1 <= layout(c, method)[1] <= 9


def test_timezone_is_not_processing_time():
    t = datetime(2024, 6, 5, 23, 5, tzinfo=UTC).timestamp()
    x = clock("football", t, None)
    assert x.day == (x.index + 1) % 60 and x.hour_zhi == "子"
    assert x == clock("market", t, None) and x == clock(
        "football", t, None, apparent=True
    )
    assert clock("fomc", t, -77.0).local.hour == 18
    assert clock("quake", t, 30, 127).local.microsecond == 127000
    assert clock("quake", t, 30).local.hour == 1
    assert clock("quake", t, 30, apparent=True) != clock("quake", t, 30)
    with pytest.raises(ValueError):
        clock("quake", t, None)
    with pytest.raises(ValueError):
        clock("natal", t, 115)


def test_actual_discovery_market_information_set():
    from qimen_lab.data.splits import load
    from qimen_lab.research.availability import known_at_close

    d = load("market")
    tr = known_at_close(d)
    assert len(d) - len(tr) == 118
    assert d.iloc[tr].settled.max() < d.ts.max()
    assert set(d.iloc[tr].parent).isdisjoint(set(d.drop(d.index[tr]).parent))


def test_dynamic_families_and_isolation():
    import numpy as np

    from qimen_lab.dynamic.catalog import PATH, encoded, table
    from qimen_lab.dynamic.predicates import facts

    book = table()
    assert (
        PATH.read_bytes() == encoded()
        and book.count["QG"] == 81
        and len(book.rules) == 278
    )
    groups = {
        "zhirun": "Q",
        "maoshan": "Q",
        "yin": "Q",
        "minute": "Q",
        "number": ("M", "LY", "LN"),
        "jieqi": ("LK", "LL", "LT", "LG"),
        "zi": ("L",),
    }
    for h in range(24):
        t = moment(datetime(2024, 1, 31, h, 13, tzinfo=UTC), 0)
        vec = book.vector(facts(t))
        assert abs(vec[book.mask("QG")].sum()) <= 1
        assert vec[book.mask("MH")].sum() == 5
        for k, allowed in groups.items():
            v = book.vector(facts(t, k))
            assert all(
                book.rules[i].family.startswith(allowed)
                for i in np.flatnonzero(v != vec)
            )
    with pytest.raises(ValueError):
        facts(t, "tuned")
