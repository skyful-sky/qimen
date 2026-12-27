"""由不可覆寫的預測行及獨立結算行生成分來源成績。"""

from __future__ import annotations

import math

from .core import require
from .ledger import split

LABEL = {
    "epl": "英超主勝",
    "football": "英格蘭其餘四級主勝",
    "polymarket": "Polymarket 是方",
    "metaculus": "Metaculus 是方",
}


def metrics(book, feed):
    forecasts = [x for x in book.forecasts.values() if split(x["key"])[0] == feed]
    final = [(x, book.results[x["key"]]) for x in forecasts if x["key"] in book.results]
    paired = [(f, r) for f, r in final if "void" not in r]
    n = len(paired)
    stats = {
        "issued": len(forecasts),
        "scored": n,
        "void": len(final) - n,
        "pending": len(forecasts) - len(final),
        "strong": sum(not r["abstain"] for r in forecasts),
    }
    if n:
        for k in ("brier", "brier0", "logloss", "logloss0"):
            stats[k] = math.fsum(r[k] for f, r in paired) / n
        stats["bss"] = 1 - stats["brier"] / stats["brier0"]
        stats["ece"] = (
            sum(
                abs(
                    math.fsum(
                        f["p"] - r["evidence"]["y"]
                        for f, r in paired
                        if int(10 * f["p"]) == j
                    )
                )
                for j in range(10)
            )
            / n
        )
    return stats


def link(f):
    feed, key = split(f["key"])
    info = f["evidence"]
    if feed == "epl":
        return (
            " – ".join(info["codes"])
            + f" [賽程 {key}](https://www.espn.com/soccer/match/_/gameId/{key})"
        )
    if feed == "football":
        return info["league"] + " " + " – ".join(info["teams"])
    if feed == "polymarket":
        return f"[合約 {key}](https://gamma-api.polymarket.com/markets/{key})"
    return f"[題目 {key}](https://www.metaculus.com/questions/{key}/)"


def render(book):
    require(book.batches, "空批次沒有榜單")
    lines = [
        "# 公開前瞻盲測",
        "",
        f"最近更新 {book.issued}。共 {len(book.batches)} 批，已發布 {len(book.forecasts)} 筆，待核 {len(book.pending())} 筆。",
        "",
        "每筆機率在預定時刻前 72 至 168 小時鎖定。生產選擇為一般共識 T0，所有術數增量棄權。基準仍按全部有效結算結果計分。未決與作廢均不計分，無樣本的指標留空。",
        "",
        "| 目標 | 已發 | 待核 | 作廢 | 計分 | 強判率 | Brier | T0 Brier | LL | T0 LL | BSS | ECE |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for feed, name in LABEL.items():
        a = metrics(book, feed)
        rate = f"{a['strong'] / a['issued']:.1%}" if a["issued"] else "—"
        numbers = [
            f"{a[k]:.6f}" if k in a else "—"
            for k in ("brier", "brier0", "logloss", "logloss0", "bss", "ece")
        ]
        parts = [
            name,
            *(str(a[k]) for k in ("issued", "pending", "void", "scored")),
            rate,
            *numbers,
        ]
        lines.append("| " + " | ".join(parts) + " |")
    lines.extend(
        [
            "",
            "## 最近發布的預測",
            "",
            "顯示最近 35 筆。足球目標是常規時間主隊勝，價格來自賽前三項報價正規化。二元市場採公開是方報價。截止或開球時間均使用 UTC。",
            "",
            "| 來源 | 對象 | 預定時刻 | 生產 | T0 | 術數 | 結算 |",
            "|---|---|---|---:|---:|---|---|",
        ]
    )
    for f in reversed(list(book.forecasts.values())[-35:]):
        row = book.results.get(f["key"])
        status = "待核"
        if row:
            status = row.get("void") or ("成立" if row["evidence"]["y"] else "未成立")
        lines.append(
            f"| {LABEL[split(f['key'])[0]]} | {link(f)} | {f['due']} | {f['p']:.4%} | {f['p0']:.4%} | 棄權 | {status} |"
        )
    lines.extend(["", "## 最新結算", ""])
    if book.results:
        lines.extend(
            ["| 對象 | 記錄時間 | 結果 | Brier | LL |", "|---|---|---|---:|---:|"]
        )
        for r in reversed(list(book.results.values())[-15:]):
            tag = r.get("void") or ("成立" if r["evidence"]["y"] else "未成立")
            b, ll = (
                ("—", "—")
                if r.get("void")
                else (f"{r['brier']:.6f}", f"{r['logloss']:.6f}")
            )
            lines.append(
                f"| {link(book.forecasts[r['key']])} | {r['issued']} | {tag} | {b} | {ll} |"
            )
    else:
        lines.append("尚無已核實結果。")
    name = book.batches[-1]["name"]
    lines.extend(
        [
            "",
            "## 存證",
            "",
            "[全部批次](prospective/) · [最新批次](prospective/"
            + name
            + ") · [抽樣規約](../configs/prospective.json) · [原始收據](../reports/gate3_vault_receipt.json)",
            "",
            f"當前鏈尾 SHA-256 為 `{book.tip}`。",
            "",
            "每行的上一筆摘要連接前一行，跨批次延續。計分時依原預測機率和已核實結果重建。市場時距與歷史終期不同，兩種分數分開報告。這是研究紀錄，請勿用於下注或投資。",
        ]
    )
    return "\n".join(lines) + "\n"
