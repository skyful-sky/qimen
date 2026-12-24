"""可逐欄重建的判準與零擬合計分。預設方向以第一個目標為準。"""

from dataclasses import asdict, dataclass

import numpy as np
from scipy.special import expit


@dataclass(frozen=True)
class Rule:
    rule_id: str
    system: str
    school: str
    source_ref: str
    target_domain: tuple[str, ...]
    default_polarity: int
    polarities: tuple[int, ...]
    family: str
    condition: str
    raw_key: str

    def __post_init__(self):
        if (
            not all(
                [
                    self.rule_id,
                    self.system,
                    self.school,
                    self.source_ref,
                    self.condition,
                    self.raw_key,
                ]
            )
            or len(self.target_domain) != len(self.polarities)
            or not self.polarities
            or not set(self.polarities) <= {-1, 0, 1}
            or self.default_polarity != self.polarities[0]
        ):
            raise ValueError("判準或極性欄位不符")

    def public(self):
        return asdict(self)


class Catalog:
    def __init__(self, domains):
        self.domains = tuple(domains)
        self.rules = []
        self.index = {}
        self.count = {}

    def add(self, family, system, school, source, key, condition, *polarities):
        if (family, key) in self.index:
            raise ValueError(f"同族重複判準 {family}")
        n = self.count.get(family, 0) + 1
        self.count[family] = n
        self.index[family, key] = len(self.rules)
        self.rules.append(
            Rule(
                f"{family}{n:03}",
                system,
                school,
                source,
                self.domains,
                polarities[0],
                polarities,
                family,
                condition,
                key,
            )
        )

    def vector(self, active):
        v = np.zeros(len(self.rules), dtype=np.int8)
        for key, val in active.items():
            if val not in (-1, 0, 1):
                raise ValueError("原始盤面值必須為三值")
            v[self.index[key]] = val
        return v

    def mask(self, *families):
        unknown = set(families) - self.count.keys()
        if unknown:
            raise ValueError(f"未登記的判準族 {unknown}")
        return np.array([r.family in families for r in self.rules])

    def classical(self, x, domain, families):
        k = self.domains.index(domain)
        signs = np.array([r.polarities[k] for r in self.rules]) * self.mask(*families)
        x = np.asarray(x)
        if not np.isfinite(x).all() or np.max(abs(x), initial=0) > 1:
            raise ValueError("判準不在範圍內")
        return expit(0.35 * (x @ signs) / np.sqrt(np.maximum(abs(x) @ abs(signs), 1)))


def locked_catalog(path):
    import json

    obj = json.loads(path.read_bytes())
    c = Catalog(obj["domains"])
    for r in obj["rules"]:
        c.add(
            r["family"],
            r["system"],
            r["school"],
            r["source_ref"],
            r["raw_key"],
            r["condition"],
            *r["polarities"],
        )
    if json.loads(json.dumps([r.public() for r in c.rules])) != obj["rules"]:
        raise ValueError("規則欄位不一致")
    return c
