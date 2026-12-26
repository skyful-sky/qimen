"""預鎖純推論入口。僅在通過第 5 階段專用申領後讀取指定檔案，沒有重試或訓練入口。"""

from __future__ import annotations

import io
from pathlib import Path

import pyarrow.parquet as pq

from .data.common import ROOT
from .expansion.custody import final_once as life_once
from .expansion.custody import guard_final
from .expansion.execution import pack
from .expansion.execution import write_once as save_bytes
from .expansion.partition import active, validate
from .expansion.protocol import registered
from .research.custody import final_once, read_json
from .terminal import PLAN
from .terminal.contest_eval import score
from .terminal.inference import adjust_all
from .terminal.open_eval import evaluate_open
from .terminal.options import options_only
from .terminal.projection import Item, project_all
from .vault import CLAIM, FILES, FROZEN, RECEIPT, ensure, sha256, write_once

QUESTION = "vault_questions.parquet"
CASES = "vault_cases.parquet"
ANSWERS = "vault_answers.parquet"
PRED = ROOT / "state/gate3_predictions.json"
OUTPUT = ROOT / "reports/terminal"
FIELDS = {
    QUESTION: (
        "qid",
        "subject_id",
        "year",
        "group",
        "method2018",
        "question",
        "options",
        "k",
    ),
    CASES: (
        "subject_id",
        "datetime",
        "gender",
        "zone",
        "latitude",
        "longitude",
        "hour_varies",
        "day_varies",
        "approximate",
        "source_clock",
    ),
    ANSWERS: ("qid", "index", "stratum", "conservative_gold"),
}


def decode(name, blob):
    guard_final()
    cols = FIELDS[name]
    table = pq.read_table(io.BytesIO(blob), columns=list(cols))
    ensure(
        table.num_rows == FILES[name] and table.column_names == list(cols),
        "封存欄位數目有異",
    )
    return table.to_pylist()


def parse_rows(rows):
    """身分鍵只用於排序和對齊，不傳給文字層。先完成整批語義解析再取人物檔。"""
    parsed = [options_only(r["options"], stem=r["question"]) for r in rows]
    items = [
        Item(r["qid"], r["subject_id"], r["year"], r["group"], r["method2018"], r["k"])
        for r in rows
    ]
    return items, parsed


def predict_first(reader):
    guard_final()
    ensure(not PRED.exists(), "已有預測承諾")
    items, parsed = parse_rows(decode(QUESTION, reader(QUESTION)))
    people = decode(CASES, reader(CASES))
    ensure(
        {r["subject_id"] for r in people} == {q.sid for q in items},
        "匿名個案名冊不完整",
    )

    def commit(value):
        write_once(PRED, dict(**value, claim_sha256=sha256(ROOT / CLAIM)))

    result = project_all(items, parsed, people, commit)
    ensure(read_json(PRED)["n"] == len(items), "未完成盲預測承諾")
    return result


def archive(kind, key, value):
    ensure(
        (kind == "panel" and key in PLAN["strata"])
        or (kind == "source" and key in PLAN["sources"])
        or (kind == "life" and key in registered()),
        "未知輸出類型",
    )
    dest = OUTPUT / kind / (key + ".json.zst")
    save_bytes(dest, pack(value))
    dest.chmod(0o400)
    return dict(path=str(dest.relative_to(ROOT)), sha256=sha256(dest))


def run_locked(reader):
    guard_final()
    fc = predict_first(reader)
    panels = score(fc, decode(ANSWERS, reader(ANSWERS)))
    sources = {}
    for name in PLAN["sources"]:

        def commit(value, key=name):
            ensure(value["source"] == key, "終期來源不同")
            write_once(ROOT / f"state/final_{key}_pred.json", value)

        sources[name] = evaluate_open(name, final_once(name), commit)
    eligible = set(active())
    life = {k: life_once(k) if k in eligible else None for k in registered()}
    family = adjust_all(sources, panels, life)
    summary = {"family": family, "prediction_sha256": sha256(PRED)}
    for kind, collection in (("panel", panels), ("source", sources), ("life", life)):
        summary[kind] = {
            k: archive(kind, k, v) if v is not None else None
            for k, v in collection.items()
        }
    return summary


def load_evaluator(root: Path, frozen: dict):
    """預檢只看固定程式、狀態及公開清單。沒有成功申領時，即使取得回呼亦不可用。"""
    ensure(root.resolve() == ROOT, "工作區不符")
    s = read_json(ROOT / "state/PROJECT_STATE.json")
    ensure(
        s["stage"] == "Stage 5"
        and s.get("unseal_hold") is False
        and s["vault_sealed"]
        and s["unseal_count"] == 0,
        "尚未獲准啟動終期推論",
    )
    ensure(
        frozen == read_json(ROOT / FROZEN)
        and sha256(ROOT / FROZEN) == s["frozen_sha256"],
        "鎖定憑證錯誤",
    )
    ensure(
        not any(
            p.exists()
            for p in (
                ROOT / CLAIM,
                ROOT / RECEIPT,
                PRED,
                OUTPUT,
                ROOT / "state/domains_confirmation",
            )
        )
        and not list((ROOT / "state").glob("final_*.json")),
        "已有終期申領、預測承諾或正式輸出",
    )
    validate()
    ensure(
        set(registered()) == set(PLAN["life_tests"])
        and PLAN["terminal_tests"] + PLAN["mcq_tests"]
        == frozen["terminal_comparisons"],
        "終期名冊異動",
    )
    return run_locked
