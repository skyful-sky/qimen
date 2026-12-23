"""限第 0 階段的單次封裝。除屆別總數與檔案摘要，不輸出任何個案。"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unicodedata import normalize

import pyarrow as pa
import pyarrow.parquet as pq

from qimen_lab.contest import FULL, chance, expected_trimmed
from qimen_lab.official_keys import extract
from qimen_lab.organizer import organizer_snapshot, check_posts
from qimen_lab.sources import read_manifest, obtain, require_packaging

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {(2013, "4"): "時辰為問題", (2018, "5"): "出生未公開"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(cond, label):
    if not cond:
        raise ValueError(label)


def assemble():
    require_packaging(ROOT)
    official = organizer_snapshot(ROOT)
    scope = check_posts(official)
    keys = extract(ROOT, official)
    raw = ROOT / "data/raw"
    for spec in read_manifest(ROOT):
        if spec["repo"] in ("ChenJiangxi/BaziQA", "shunshi-ai/fate-bench"):
            obtain(ROOT, spec, offline=True)
    fb = raw / "fate-bench/data"
    other = defaultdict(list)
    for item in json.loads((fb / "hkjfma_qa.json").read_bytes()):
        other[item["year"]].append(item)
    humans = {
        row["year"]: [
            {"rank": x["rank"], "score": x["score"], "out_of": x["of"]} for x in row["results"] or []
        ]
        for row in json.loads((fb / "human_baseline.json").read_bytes())["editions"]
    }
    missing = {
        r["case_id"]
        for r in json.loads((fb / "cases.json").read_bytes())
        if not (r.get("charts") or {}).get("bazi")
    }
    check(missing == {"hkjfma_2013_c4", "hkjfma_2018_c6"}, "無盤案例")
    prompts, people, labels, editions = [], [], [], []
    xmatched = 0
    for year, total in FULL.items():
        h, *cases = json.loads(next((raw / "BaziQA/data").glob(f"*_{year}.json")).read_bytes())
        charts = json.loads(next((raw / "BaziQA/charts/bazi").glob(f"*_{year}.json")).read_bytes())[
            "charts"
        ]
        check(int(h["current_year"]) == year and len(charts) == len(cases), "年度與盤數")
        if year == 2021:
            check(
                [(r["case_no"], len(r["questions"])) for r in cases[-2:]] == [("8a", 3), ("8b", 2)],
                "分拆命主",
            )
        compare = other[year]
        if compare:
            # 2010 逐組從 1 起編，2022 至 2025 部分來源跨年接續題號。
            start = {2023: 41, 2024: 81, 2025: 121}.get(year, 1)
            numbers = [1, 2, 3] * 3 if year == 2010 else list(range(start, start + total))
            check([a["question_number"] for a in compare] == numbers, "跨庫題序")
            check(len(set(a["case_id"] for a in compare)) == len(cases), "跨庫命主數")
        statuses = Counter()
        provenance = Counter()
        official_count = 0
        clean_gold = 0
        ks = []
        methods = {}
        n = 0
        for ix, row in enumerate(cases, 1):
            case = row["case_no"]
            sid = f"{year}_{case}"
            c = charts[row["person_id"]]
            check(c["case_no"] == case and c["gender"] == row["profile"]["gender"], "命主與性別")
            group = int(re.match(r"^\d+", case)[0])
            blocked = "先前已暴露" if year == 2010 else EXCLUDED.get((year, case))
            if not blocked:
                clock = c["time"]
                people.append(
                    {
                        "subject_id": sid,
                        "gender": c["gender"],
                        "datetime": c["chart"]["datetime"],
                        "zone": clock.get("timezone"),
                        "latitude": clock.get("lat"),
                        "longitude": clock.get("lon"),
                        "hour_varies": bool(c.get("hour_pillar_varies")),
                        "day_varies": bool(c.get("day_pillar_varies")),
                        "approximate": bool(row["profile"]["birth"].get("approximate")),
                        "source_clock": (clock.get("clock") or {}).get("datetime"),
                        "source_solar": (clock.get("true_solar") or {}).get("datetime"),
                    }
                )
            for q in row["questions"]:
                n += 1
                check(int(q["question_no"]) == n, "屆內題序")
                options = [normalize("NFKC", s).strip() for s in q["options"]]
                k = len(options)
                check(
                    k in (4, 5) and all(s[0].upper() == chr(65 + i) for i, s in enumerate(options)),
                    "選項格式",
                )
                ks.append(k)
                answer = q["answer"].upper()
                check(len(answer) == 1 and answer in "ABCDE"[:k], "無效鍵")
                qid = f"{year}_{n:02d}"
                source = "unlisted"
                cross = True
                method = None
                if compare:
                    a = compare[n - 1]
                    check(
                        a["num_options"] == k
                        and [o["letter"] for o in a["options"]] == list("ABCDE"[:k]),
                        "選項對位",
                    )
                    if a["case_index"] is not None:
                        check(a["case_index"] == ix, "命主次序")
                    check((a["case_id"] in missing) == ((year, case) in EXCLUDED), "無盤映射")
                    cross = a["answer"].upper() == answer
                    xmatched += int(cross)
                    source = a["answer_provenance"]
                    if year == 2018:
                        method = a["method"]
                        methods[ix] = method
                provenance[source] += 1
                direct = year in keys and keys[year][n - 1] == answer
                official_count += int(direct)
                status = "excluded" if blocked else ("gold" if direct and cross else "silver")
                statuses[status] += 1
                clean = bool(
                    status == "gold" and source != "third-party" and h["answer_source"] == "official"
                )
                clean_gold += int(clean)
                if blocked:
                    continue
                prompts.append(
                    dict(
                        qid=qid,
                        subject_id=sid,
                        group=group,
                        year=year,
                        question=q["question"],
                        options=options,
                        k=k,
                        method2018=method,
                    )
                )
                labels.append(
                    dict(
                        qid=qid,
                        index=ord(answer) - 65,
                        stratum=status,
                        conservative_gold=clean,
                        source_fb=source,
                        source_bazi=h["answer_source"],
                        verified=direct,
                    )
                )
        check(n == total, "題數")
        if year == 2018:
            check(
                Counter(methods.values()) == {"子平八字": 6, "紫微斗數": 2, "奇門遁甲": 1}, "第九屆流派"
            )
        sizes = [ks[n : n + 5] for n in range(0, len(ks), 5)]
        editions.append(
            dict(
                year=year,
                edition=year - 2009,
                **scope[year],
                subjects=len(cases),
                questions=total,
                five_choices=ks.count(5),
                random=chance(ks),
                expected_trimmed=expected_trimmed(sizes) if year >= 2018 else None,
                provenance=dict(provenance),
                direct_match=official_count,
                gold=statuses["gold"],
                silver=statuses["silver"],
                excluded=statuses["excluded"],
                conservative_gold=clean_gold,
                champions=humans.get(year, [])[:3],
            )
        )
    check(xmatched == 335 and len(labels) == len(prompts) == 540 and len(people) == 112, "全庫分母")
    check(
        len(set(s["subject_id"] for s in people)) == 112 and len(set(q["qid"] for q in prompts)) == 540,
        "識別碼唯一",
    )
    audit = dict(
        editions=editions,
        matched_cross=xmatched,
        total=555,
        subjects=117,
        retained=540,
        retained_subjects=len(people),
        trial_labels_used=0,
        **{k: sum(r[k] for r in editions) for k in ("gold", "silver", "excluded", "conservative_gold")},
    )
    return audit, {
        "vault_answers.parquet": labels,
        "vault_cases.parquet": people,
        "vault_questions.parquet": prompts,
    }


def seal(audit, tables):
    target = ROOT / "data/vault_sealed"
    check(not target.exists(), "已存在封存區")
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "sealed"
        stage.mkdir(mode=0o700)
        info = {}
        for name, rows in tables.items():
            path = stage / name
            # 寫入前對已編碼緩衝區取摘要，絕不回讀答案檔。
            buf = pa.BufferOutputStream()
            pq.write_table(
                pa.Table.from_pylist(rows),
                buf,
                compression="zstd",
                version="2.6",
                write_statistics=False,
            )
            blob = buf.getvalue().to_pybytes()
            with path.open("xb") as f:
                f.write(blob)
                f.flush()
                os.fsync(f.fileno())
            check(path.stat().st_size == len(blob), "寫入不完整")
            path.chmod(0)
            info[name] = dict(rows=len(rows), bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest())
        sources = [
            "configs/sources.lock.json",
            "configs/organizer.lock.json",
            "configs/official_policy.json",
            "scripts/seal_contest.py",
            "src/qimen_lab/official_keys.py",
        ]
        manifest = dict(
            format=1,
            files=info,
            source_sha256={f: digest(ROOT / f) for f in sources},
            total=audit["total"],
            gold=audit["gold"],
            silver=audit["silver"],
            excluded=audit["excluded"],
        )
        path = stage / "manifest_sha256.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        path.chmod(0o400)
        stage.rename(target)
        target.chmod(0o500)
    # 同步關閉原始備份的日常存取。
    for name in ("BaziQA", "fate-bench", "hkjfma"):
        (ROOT / "data/raw" / name).chmod(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", action="store_true", help="一次性封存，未指定時只確認總數")
    args = parser.parse_args()
    require_packaging(ROOT)
    audit, tables = assemble()
    print({k: v for k, v in audit.items() if k != "editions"})
    for row in audit["editions"]:
        print(row["year"], row["gold"], row["silver"], row["excluded"])
    if args.seal:
        seal(audit, tables)
        (ROOT / "reports/contest_audit.json").write_text(
            json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
        )


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception as exc:
        # 錯誤訊息只准輸出預設中文欄位名及行號。
        import traceback

        msg = (
            str(exc)
            if type(exc) is ValueError and re.fullmatch(r"[\u4e00-\u9fff]{2,16}", str(exc))
            else ""
        )
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        sys.exit(f"封裝中止 {type(exc).__name__} {Path(frame.filename).name} {frame.lineno} {msg}")
