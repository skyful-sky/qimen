"""只准在已推送的 G2-C 輸入提交硬凍結一次。絕不轉階段或申領資料。"""

import json
from datetime import UTC, datetime

from verify_final_freeze import audit_public

from qimen_lab.data.custody import check_sources
from qimen_lab.expansion.partition import guard, validate
from qimen_lab.final_freeze import STATE, manifest, require_pending
from qimen_lab.research.custody import ROOT, head, read_json, require_pushed
from qimen_lab.vault import FROZEN, check_seal, ensure, sha256, write_once


def main():
    guard()
    require_pushed()
    revision = head()
    s = read_json(ROOT / STATE)
    require_pending(ROOT, s)
    gate = s["gates"]["G2-C"]
    ensure(gate["status"] == "pending" and "frozen_sha256" not in s, "凍結已完成")
    check_seal(ROOT)  # 僅公開摘要及權限、大小
    ensure(
        check_sources() == s["discovery_sha256"]
        and validate() == gate["expansion"]["manifest_sha256"],
        "發現區保管不符",
    )
    m = manifest(ROOT, s, revision)
    status = audit_public()
    ensure(status["registered"] == m["ledger"]["registered"], "審計批數不符")
    guard()
    require_pushed()
    ensure(head() == revision and s == read_json(ROOT / STATE), "凍結期間版本移動")
    path = ROOT / FROZEN
    write_once(path, m)
    digest = sha256(path)
    gate.update(
        status="passed",
        input_git_sha=revision,
        frozen_sha256=digest,
        frozen_files=len(m["files"]),
    )
    s.update(
        frozen_sha256=digest,
        updated_utc=datetime.now(UTC).isoformat(),
        next=["停在 G2-C。等待使用者明確確認解除暫停，禁止自行進入第 5、6 階段。"],
    )
    require_pending(ROOT, s)
    (ROOT / STATE).write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n")
    with (ROOT / "PROGRESS.md").open("a", encoding="utf8") as log:
        log.write(
            "\n## G2-C 硬凍結與停止點\n\n"
            f"輸入提交 {revision}。凍結 {len(m['files'])} 份版本檔案，含 48 份模型容器、"
            "全部規則、校正與推論程式、完整實驗鏈、開放資料摘要及報告。"
            f"凍結清單 SHA-256 為 {digest}。\n\n"
            f"預定終期比較共 {m['terminal_comparisons']:,} 項，尚未執行。"
            "競賽區僅納入既有公開清單，不開啟題本、命例或答案。"
            "維持 unseal_hold = true、unseal_count = 0、vault_sealed = true。"
            "推送後即停，等候使用者明確確認。未進入第 5、6 階段。\n"
        )
    print(
        json.dumps(
            {
                "input_git_sha": revision,
                "frozen_sha256": digest,
                "files": len(m["files"]),
                "ledger": m["ledger"],
                "terminal_comparisons": m["terminal_comparisons"],
                "unseal_count": s["unseal_count"],
                "unseal_hold": s["unseal_hold"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
