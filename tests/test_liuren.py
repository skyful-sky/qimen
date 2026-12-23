from datetime import datetime
from collections import Counter
import pytest
from qimen_lab.calendar import GAN, ZHI, chart_clock
from qimen_lab.liuren import cast, chart, month_general


def test_all_courses_have_valid_lesson_chain_and_generals():
    kinds = Counter()
    for i in range(60):
        day = GAN[i % 10] + ZHI[i % 12]
        for hour in ZHI:
            for general in ZHI:
                c = cast(day, hour, general)
                kinds[c.group] += 1
                assert c.sky[ZHI.index(hour)] == general
                assert len(set(c.generals)) == 12 and len(c.transmissions) == 3
                assert c.lessons[0][1] == day[0] and c.lessons[2][1] == day[1]
                for a, b in [(0, 1), (2, 3)]:
                    assert c.lessons[a][0] == c.lessons[b][1]
                for pair in c.lessons[1:]:
                    assert pair[0] == c.sky[ZHI.index(pair[1])]
    assert sum(kinds.values()) == 8640 and len(kinds) == 9


def test_zhongqi_term_uses_instant_and_separate_jie_method():
    early, late = [chart_clock(datetime(2024, 2, 19, 12, m), "Asia/Hong_Kong") for m in (5, 20)]
    assert month_general(early) == "子"
    assert month_general(early, "jieqi") == month_general(late) == "亥"
    assert chart(early).kind == "反吟"
    assert chart(late).lessons[0] == "午癸"
    with pytest.raises(ValueError):
        month_general(late, "other")


def test_known_courses_and_errors():
    c = cast("甲子", "子", "子")
    assert c.transmissions == "寅巳申" and c.kind == "伏吟"
    assert c.generals != cast("甲子", "子", "子", 1).generals
    for day, hour, month in [("甲丑", "午", "申"), ("庚午", "午", "正月")]:
        with pytest.raises(ValueError):
            cast(day, hour, month)


def test_every_jie_and_zhongqi_transition_over_a_leap_year():
    from lunar_python import Solar
    from datetime import timedelta

    terms = Solar.fromYmd(2024, 6, 1).getLunar().getJieQiTable()
    entries = sorted(datetime.fromisoformat(t.toYmdHms()) for t in terms.values() if t.getYear() == 2024)
    assert len(entries) == 24
    for i, t in enumerate(entries):
        before = chart_clock(t - timedelta(seconds=1), "Asia/Hong_Kong")
        now = chart_clock(t, "Asia/Hong_Kong")
        for method in ("zhongqi", "jieqi"):
            changed = month_general(before, method) != month_general(now, method)
            assert changed == (bool(i % 2) == (method == "zhongqi"))
