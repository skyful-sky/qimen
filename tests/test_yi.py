from datetime import UTC, datetime
import pytest
from qimen_lab import meihua as m, liuyao as y


def test_full_space_of_single_line_changes():
    assert len(set(m.HEX_NAMES.values())) == 64
    relations = set()
    for value in range(64):
        bits = f"{value:06b}"[::-1]
        for line in range(1, 7):
            c = m.cast(value, line, "寅")
            assert m.cast(c.changed, line, "卯").changed == value
            assert c.changed ^ value == 2 ** (line - 1)
            assert m.reverse(c.reversed) == value
            assert m.cast(c.opposite, line, "寅").opposite == value
            assert f"{c.inner:06b}"[::-1] == bits[1:4] + bits[2:5]
            assert c.body == m.split(value)[int(line > 3)]
            assert len(c.names) == 5
            relations.add(c.relation)
    assert relations == {"比和", "體生用", "體克用", "用克體", "用生體"}


def test_xiantian_time_and_direction():
    assert [m.trigram(n) for n in range(1, 10)] == list("乾兌離震巽坎艮坤乾")
    assert m.numbers(8, 8, "午").main == 0
    assert m.numbers(1, 1, "酉", motion=6).names == ("乾", "乾", "夬", "坤", "乾")
    assert m.direction("離", "西北", "子", "寅") == m.numbers(3, 1, "寅", motion=5)
    assert m.from_time(datetime(2024, 2, 10, 12)) == m.lunar_time("辰", 1, 1, "午", "寅")
    assert m.from_time(datetime(2024, 2, 10, 12), season="子") == m.numbers(7, 14, "子", motion=14)
    # 觀梅占，辰年十二月十七日申時。上兌下離，初爻動，澤火革之澤山咸。
    c = m.lunar_time("辰", 12, 17, "申", "丑")
    assert c.names[0:3] == ("革", "姤", "咸") and c.moving == 1
    assert c.body == "兌" and c.relation == "用克體"
    assert "".join(m.strength(x, "申") for x in "乾坎震離坤") == "旺相死囚休"


@pytest.mark.parametrize(
    "fn,args",
    [
        (m.split, (64,)),
        (m.split, (-1,)),
        (m.trigram, (False,)),
        (m.cast, (0, 7, "午")),
        (m.numbers, (0, 3, "未")),
        (m.number, ("中",)),
        (m.strength, ("乾", "辰午")),
        (m.direction, ("離", "中", "丑", "子")),
        (m.lunar_time, ("巳", 13, 4, "酉", "未")),
        (m.from_time, (datetime(2024, 1, 1, tzinfo=UTC),)),
        (y.chart, (0, "月")),
        (y.chart, (2, "己", [1, 1])),
    ],
)
def test_invalid(fn, args):
    with pytest.raises(ValueError):
        fn(*args)


def test_najia_all_64_and_known_placements():
    assert len(y.PALACE) == 64
    assert y.stems(63) == ("甲子", "甲寅", "甲辰", "壬午", "壬申", "壬戌")
    assert y.stems(0) == ("乙未", "乙巳", "乙卯", "癸丑", "癸亥", "癸酉")
    for v in range(64):
        a = y.chart(v, "甲", (1, 3))
        assert abs(a["subject"] - a["object"]) == 3
        assert a["changed"] == v ^ 5
        assert len(set(s["spirit"] for s in a["lines"])) == 6
        assert all(line["kin"] in y.KIN for line in a["lines"])
    assert y.chart(63, "乙")["lines"][0]["kin"] == "子孫"
