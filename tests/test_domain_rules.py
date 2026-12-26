"""十神全表、宮位全集與兩套計算的獨立逐欄核對。"""

import json

import numpy as np

from qimen_lab.calendar import GAN
from qimen_lab.data.splits import ROOT
from qimen_lab.expansion.outcomes import TASKS
from qimen_lab.natal.bazi import TEN
from qimen_lab.natal.domain_clock import HOUSES, TAGS, WIDTH
from qimen_lab.natal.domain_reference import GROUP
from qimen_lab.natal.domain_rules import (
    GODS,
    TARGETS,
    book,
    domain,
    god_code,
    signed_god,
)


def test_whole_catalog():
    c = book()
    assert set(map(domain, TASKS)) == set(TARGETS)
    assert len(c.rules) == len(c.index) == 600
    assert len(set(r.rule_id for r in c.rules)) == 600
    assert all(r.source_ref and r.target_domain and r.condition for r in c.rules)
    for family in ("TN", "TY", "TL", "FN", "FY", "FL", "FS"):
        assert {r.raw_key for r in c.rules if r.family == family} == {
            h + t for t in TAGS for h in HOUSES
        }
    for strength in ("強", "弱"):
        for g in GODS:
            for a in ("見", "日沖", "日合", "月沖", "月合"):
                for k in ("BY", "BL"):
                    assert (k, strength + g + a) in c.index
    for g in GODS:
        assert signed_god(False, g) == -signed_god(True, g)


def test_ten_gods_and_principal_support():
    v = god_code(np.arange(10)[:, None], np.arange(10))
    for i, dm in enumerate(GAN):
        for j, s in enumerate(GAN):
            assert GODS[v[i, j]] == GROUP[TEN[dm + s]]


def test_committed_audit_if_ready():
    p = ROOT / "reports/expansion/domain_clock.json"
    if not p.exists():
        return
    a = json.loads(p.read_bytes())
    assert (
        a["charts"] == 138240 and a["width"] == WIDTH and a["scalar_verified"] == 1920
    )
    assert tuple(a["families"].items()) == tuple(book().count.items())
    assert a["rules"] == 600 and 0 < a["triggered"] <= 600
    assert a["discrepancies"]["limit_hua"] and a["discrepancies"]["annual_hua"]
