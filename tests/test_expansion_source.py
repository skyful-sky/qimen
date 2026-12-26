from datetime import date

from qimen_lab.data.occupations import grid
from qimen_lab.expansion import fetch


def test_independent_days_and_no_identity_fields():
    ds = set()
    for y in fetch.YEARS:
        days = fetch.days(y)
        assert len(days) == len(set(days)) == 72
        assert not set(days) & {date(y, 1, i) for i in range(1, 11)}
        if y <= 1980:
            assert not set(days) & grid(y)
        assert all(t.year == y for t in days)
        ds.update(days)
    assert len(ds) == 5760
    q = fetch.query(fetch.days(1961)[:24])
    assert "FILTER(?bp=11" in q and "Q1985727" in q
    assert all(
        k in q
        for k in (
            "p:P26",
            "p:P40",
            "pqv:P582",
            "pq:P1534",
            "pqv:P580",
            "p:P512",
            "p:P69",
            "p:P39",
            "p:P166",
            "pqv:P585",
            "p:P1196",
            "p:P1050",
            "p:P1399",
        )
    )
    assert all(
        k not in q for k in ("label", "description", "alias", "schema:name", "P1477")
    )
    diagnostic = fetch.query([date(1972, 1, i) for i in range(1, 11)], counts=True)
    assert "COUNT(DISTINCT ?p)" in diagnostic and "GROUP BY ?dob" in diagnostic
    assert "?value" not in diagnostic
