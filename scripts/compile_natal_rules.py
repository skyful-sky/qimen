"""凍結詞表、手工極性及條件來源，不以觸發頻率或效度篩選。"""

import json

from qimen_lab.data.common import ROOT
from qimen_lab.natal.catalog import catalog, climate, pattern_records


def definitions():
    c = catalog()
    _, groups = climate()
    return {
        "schema": 1,
        "domains": c.domains,
        "notes": "預設為健康風險方向。第二方向對應創作表演，零代表不賦方向。三值於多盤邊際化之前計算，任何資料擬合前固定。簡體鍵及文獻編號照錄。",
        "rules": [r.public() for r in c.rules],
        "detail_refs": [
            {
                "index": i,
                "source_id": r["id"],
                "priority": r["priority"],
                "field": "recommendationStems"
                if r.get("recommendationStems")
                else "usefulWuxing",
            }
            for i, r in enumerate(groups)
        ],
        "excluded": [
            k
            for k, v in pattern_records().items()
            if all(flag == "unreachable" for _, flag in v)
        ],
    }


if __name__ == "__main__":
    p = ROOT / "configs/natal_rules.json"
    blob = (json.dumps(definitions(), ensure_ascii=False, indent=2) + "\n").encode()
    if p.exists() and p.read_bytes() != blob:
        raise ValueError("已鎖定版本不同")
    if not p.exists():
        p.write_bytes(blob)
    print("核對命理規則", len(catalog().rules))
