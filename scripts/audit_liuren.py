"""G0-L1、G0-L2 全域六壬差分。每個來源 8,640 課，異常計入分母。"""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

from qimen_lab.calendar import GAN, ZHI
from qimen_lab.liuren import ZHONG, cast
from qimen_lab.sources import check_engine

ROOT = Path(__file__).resolve().parents[1]
MONTH = "臘冬十九八七六五四三二正"


def normalize(raw):
    sky = raw["天地盤"]
    generals = dict(zip(sky["天盤"], sky["天將"], strict=True))
    return {
        "sky": "".join(raw["地轉天盤"][z] for z in ZHI),
        "lessons": tuple(raw["四課"][z + "課"][0] for z in "一二三四"),
        "transmissions": "".join(raw["三傳"][z + "傳"][0] for z in "初中末"),
        "generals": "".join(generals[z] for z in ZHI),
        "kind": raw["格局"][0],
        "group": raw["格局"][1],
    }


def audit(source, generate):
    kinds = defaultdict(Counter)
    total = matches = identical = 0
    discrepancies = Counter()
    examples = []
    for i in range(60):
        day = GAN[i % 10] + ZHI[i % 12]
        for h, hour in enumerate(ZHI):
            hg = GAN[(2 * i + h) % 10] + hour
            for j, yj in enumerate(ZHI):
                total += 1
                try:
                    local = cast(day, hour, yj)
                    kind = local.group
                    check = generate(i, h, j, day, hg)
                    diffs = {k for k in check if getattr(local, k) != check[k]}
                    if "transmissions" in diffs and local.transmissions[0] != check["transmissions"][0]:
                        diffs.add("first")
                    matches += not diffs
                    identical += not diffs.intersection({"lessons", "transmissions", "generals", "sky"})
                except Exception as exc:
                    diffs, kind = {type(exc).__name__}, "錯誤"
                kinds[kind]["total"] += 1
                kinds[kind].update(sorted(diffs))
                discrepancies.update(sorted(diffs))
                if diffs and len(examples) < 6:
                    examples.append([day, hour, yj, sorted(diffs)])
        if i % 10 == 9:
            print(source, total, matches, identical, flush=True)
    assert total == 8640
    return dict(
        total=total,
        matched=matches,
        structural_parity=identical,
        differences=discrepancies,
        by_course=dict(kinds),
        examples=examples,
    )


def main():
    sys.path.insert(0, str(check_engine(ROOT, "kinliuren") / "src"))
    sys.path.insert(0, str(check_engine(ROOT, "bazaar-of-fates")))
    from kinliuren.kinliuren import Liuren
    from fortune import liuren_ext as ref

    # 另載入 PyPI 單檔版，避免兩個同名模組互相匯入。
    from importlib.metadata import distribution
    from importlib.util import spec_from_file_location, module_from_spec

    package = distribution("kinliuren")
    assert package.version == "0.1.2.9"
    spec = spec_from_file_location("legacy_kinliuren", package.locate_file("kinliuren/kinliuren.py"))
    old = module_from_spec(spec)
    spec.loader.exec_module(old)

    def bazaar(i, h, j, day, hg):
        other = ref.cast(i % 10, i % 12, h, j)
        return dict(
            lessons=tuple(c["upper"] + c["lower"] for c in other["courses"]),
            transmissions="".join(other["transmissions"]),
            generals="".join(ref.GENERAL_SHORT[ref.GENERALS.index(other["generals"][z])] for z in ZHI),
        )

    def wrap(engine):
        return lambda i, h, j, day, hg: normalize(engine(ZHONG[j], MONTH[j], day, hg).result(0))

    results = {}
    for label, generator in [
        ("kinliuren_git", wrap(Liuren)),
        ("bazaar", bazaar),
        ("kinliuren_pypi", wrap(old.Liuren)),
    ]:
        results[label] = audit(label, generator)
        print(label, results[label]["differences"], flush=True)
    (ROOT / "reports/liuren.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    return int(results["kinliuren_git"]["matched"] != 8640)


if __name__ == "__main__":
    raise SystemExit(main())
