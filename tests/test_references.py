from pathlib import Path
import pytest
from qimen_lab.references import LOCATION, location_asset, locations, lecture_rows

ROOT = Path(__file__).resolve().parents[1]


def test_geo_requires_fixed_attachment(tmp_path):
    p = tmp_path / "data/raw/geo" / LOCATION
    p.parent.mkdir(parents=True)
    p.write_bytes(b'')
    with pytest.raises(ValueError, match="摘要"):
        location_asset(tmp_path)


@pytest.mark.skipif(not (ROOT / "data/raw/geo" / LOCATION).exists(), reason="未下載地點附件")
def test_geonames_count():
    rows = list(locations(ROOT))
    assert len(rows) == 35050
    assert len({row['countryCode'] for row in rows}) == 241


@pytest.mark.skipif(not (ROOT / "data/raw/nishi-ziwei-biji").exists(), reason="未下載天紀定稿")
def test_real_lecture_censors_every_unconfirmed_entry():
    stats = {'accepted': 0, 'rejected': 0}
    for ref, grade, text in lecture_rows(ROOT):
        assert ref.startswith('P')
        assert (text is not None) == (grade == '确定')
        stats['accepted' if text else 'rejected'] += 1
    assert stats == {'accepted': 26289, 'rejected': 48}
