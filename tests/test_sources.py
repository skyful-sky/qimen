from pathlib import Path
import pytest
from qimen_lab.sources import read_manifest, verify

ROOT = Path(__file__).resolve().parents[1]


def test_source_lock_skips_celebrity_and_generated_readings():
    sources = read_manifest(ROOT)
    assert {s["repo"] for s in sources} >= {
        "ChenJiangxi/BaziQA", "shunshi-ai/fate-bench", "Renhuai123/ziwei-doushu"
    }
    assert all("celebrity" not in s["path"].lower() for s in sources)
    assert all(not s["path"].endswith((".zst", ".zip")) for s in sources)
    with pytest.raises(ValueError):
        verify(b"", sources[0])
