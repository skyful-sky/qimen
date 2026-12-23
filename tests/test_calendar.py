from datetime import UTC, datetime, timedelta
import pytest

from qimen_lab.calendar import chart_clock, pillars, luck_cycles


def test_spring_festival_day_and_late_zi():
    assert pillars(datetime(2024, 2, 10, 12)) == ("甲辰", "丙寅", "甲辰", "庚午")
    late = datetime(2024, 2, 10, 23, 30)
    assert pillars(late, "midnight")[2:] == ("甲辰", "丙子")
    assert pillars(late, "zi_start")[2:] == ("乙巳", "丙子")
    assert luck_cycles(late, "male")[0]["pillar"] == "丁卯"
    with pytest.raises(ValueError):
        pillars(late, "unknown")


def test_actual_solar_term_instant_is_independent_of_local_zone():
    # 紐約 03:27 約為香港 16:27，2024 年立春在其前後。
    early = chart_clock(datetime(2024, 2, 4, 3, 20), "America/New_York")
    late = chart_clock(datetime(2024, 2, 4, 3, 35), "America/New_York")
    assert early.pillars()[:2] == ("癸卯", "乙丑")
    assert late.pillars()[:2] == ("甲辰", "丙寅")


def test_nonexistent_time_and_both_folds():
    with pytest.raises(ValueError, match="不存在"):
        chart_clock(datetime(2023, 3, 12, 2, 30), "America/New_York")
    t = datetime(2023, 11, 5, 1, 30)
    with pytest.raises(ValueError, match="重複"):
        chart_clock(t, "America/New_York")
    stamps = [chart_clock(t, "America/New_York", fold=i) for i in range(2)]
    assert stamps[1].utc - stamps[0].utc == timedelta(hours=1)
    assert stamps[0].local.hour == 0 and stamps[1].local.hour == 1


def test_true_solar_uses_utc_and_longitude():
    ts = datetime(2024, 2, 10, 20)
    obs = chart_clock(ts, "Asia/Hong_Kong", "apparent", 114.17)
    assert obs.utc == datetime(2024, 2, 10, 12, tzinfo=UTC)
    assert abs((obs.local - ts).total_seconds() / 60 + 37.5) < 0.2
    with pytest.raises(ValueError):
        chart_clock(ts, "Asia/Hong_Kong", "apparent")
