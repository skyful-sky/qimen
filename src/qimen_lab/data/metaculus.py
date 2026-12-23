"""檢查公開結算題的歷史共識可得性。未知資訊不補，不從結果反推共識。"""

import json
from datetime import datetime
from .common import ROOT, RAW, anonymize, store, get_bytes, stable_bytes, archive

URL = "https://www.metaculus.com/api/posts/?statuses=resolved&forecast_type=binary&limit=100&with_cp=true&order_by=-created_at"


def _sec(v):
    if not v:
        return None
    return int(datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp())


def parse(rows):
    out = []
    for item in rows:
        q = item.get("question") or {}
        if q.get("type") != "binary" or item.get("status") != "resolved":
            continue
        t = [
            _sec(q.get(k))
            for k in (
                "created_at",
                "open_time",
                "scheduled_close_time",
                "actual_close_time",
                "actual_resolve_time",
            )
        ]
        if None in t:
            continue
        known = any(a.get("history") for a in (q.get("aggregations") or {}).values())
        out.append(
            dict(
                uid=anonymize("metaculus", q["id"]),
                times=t,
                has_history=known,
                decisive=q.get("resolution") in ("yes", "no"),
            )
        )
    return sorted(out, key=lambda r: r["uid"])


def collect(offline=False):
    path = RAW / "meta/public.json"
    if not path.exists() and not offline:
        posts = json.loads(get_bytes(URL))["results"]
        store(path, stable_bytes(dict(rows=parse(posts), count=len(posts))))
    data = json.loads(path.read_bytes())
    archive("metaculus", {URL: path.read_bytes()})
    rows = data["rows"]
    return dict(
        requested=data["count"],
        time_complete=len(rows),
        decisive=sum(r["decisive"] for r in rows),
        public_history=sum(r["has_history"] for r in rows),
    )


if __name__ == "__main__":
    audit = collect()
    store(
        ROOT / "reports/baselines/metaculus.json",
        (json.dumps(audit, indent=2) + "\n").encode(),
    )
    print(audit)
