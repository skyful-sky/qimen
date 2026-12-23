"""重現第一階段的一般基準。輸出只含發現區 OOF 摘要與供後續偏移量使用的預測。"""

from argparse import ArgumentParser
import json
from qimen_lab.data.splits import NAMES, load, ROOT, RESTRICT, encode, store
from qimen_lab.data.dynamic import paired
from qimen_lab.research.baseline import forecasts, compare


def run(name):
    d = load(name)
    if name == "quake":
        d = paired(d)
    p = forecasts(name, d)
    res = compare(name, d, p)
    path = (
        (RESTRICT if name == "cura" else ROOT / "data/discovery")
        / "offsets"
        / f"{name}.parquet"
    )
    output = d[["uid", "fold"]].copy()
    output["p0"] = p
    if name == "quake":
        output["ts"] = d.ts
    if name == "occupation":
        from qimen_lab.research.baseline import occupation_forward, categorical_metrics
        from qimen_lab.data.occupations import LABELS
        import numpy as np

        mat = occupation_forward(d, True)
        ix = d.fold.to_numpy() >= 0
        res["T0-Role"] = categorical_metrics(d.role.to_numpy()[ix], mat[ix])
        res["T0-Role-Rand"] = categorical_metrics(
            d.role.to_numpy()[ix], np.full_like(mat[ix], 0.1)
        )
        for j, label in enumerate(LABELS):
            output[f"role_{label}"] = mat[:, j]
    store(path, encode(output))
    report = ROOT / "reports/baselines" / f"{name}.json"
    store(
        report,
        (
            json.dumps(res, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        ).encode(),
    )
    print(
        name,
        {k: v for k, v in res["T0-Stat"].items() if k != "reliability"},
        flush=True,
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", default=list(NAMES))
    for name in parser.parse_args().names:
        run(name)
