"""執行已預登記五項同盤及時間群聚負對照。"""

import json
import pandas as pd
from qimen_lab.research.controls import evaluate, ROOT
from qimen_lab.research.statistics import adjust


if __name__ == "__main__":
    findings = {}
    null = {}
    for name in ["wikidata", "cura", "football"]:
        rows, results = evaluate(name)
        findings.update(rows)
        null.update({k: v if v else [None] * 1000 for k, v in results.items()})
        print(name, {k: r["pairs"] for k, r in rows.items()}, flush=True)
    p = [r["raw_p"] if r["raw_p"] is not None else 1.0 for r in findings.values()]
    for k, v in zip(("holm", "bh"), (adjust(p), adjust(p, "bh"))):
        for r, x in zip(findings.values(), v):
            r[k] = float(x) if r["raw_p"] is not None else None
    folder = ROOT / "reports/baselines"
    pd.DataFrame(null).to_parquet(
        folder / "permutation_null.parquet", index=False, compression="zstd"
    )
    (folder / "chart_twins.json").write_text(
        json.dumps(findings, indent=2, allow_nan=False) + "\n"
    )
