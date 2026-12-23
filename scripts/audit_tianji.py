"""G0-Z2，逐套、逐程序執行釘選的排盤與格局回歸測試。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess

from qimen_lab.sources import check_engine

ROOT = Path(__file__).resolve().parents[1]


def formula_only(upstream, out):
    """第十六套含 UI。保留所有歲前、將前、博士公式及命盤斷言。"""
    text = upstream.read_text(encoding="utf8")
    text = text[:text.index("// ChartBoard ")]
    text = text[:text.index("  const html =")] + text[text.index("  suiNames.add("):]
    text = "\n".join(s for s in text.splitlines() if not s.startswith((
        "Object.assign(globalThis, { React });", "import * as React", "import { renderToStaticMarkup", "import ChartBoard", "import PalaceCell"
    )))
    assert "renderToStaticMarkup" not in text and text.count("assert.") >= 30
    out.write_text(text.replace("../../lib/", "../data/raw/ziwei-doushu/lib/"), encoding="utf8")
    return out


def run(path):
    proc = subprocess.run(["node", "--conditions=react-server", "--import", "tsx", str(path)],
                          cwd=ROOT, capture_output=True, encoding="utf8", timeout=1200)
    if proc.returncode:
        print(path.name, proc.stderr[:420])
    return path.name, proc.returncode


def main():
    p = check_engine(ROOT, "ziwei-doushu") / "scripts/regression"
    files = sorted(p.glob("*.test.ts"))
    assert len(files) == 16
    with TemporaryDirectory(dir=ROOT) as tmp:
        src = p / "shier-shen.test.ts"
        files[files.index(src)] = formula_only(src, Path(tmp) / "shier-shen-formulas.test.ts")
        with ThreadPoolExecutor(3) as pool:
            rc = dict(pool.map(run, files))
    result = {"matched": sum(n == 0 for n in rc.values()), "total": len(rc),
              "scope": "15 套原檔，十二神只含引擎及公式，不含 UI", "exit_codes": rc}
    (ROOT / "reports/tianji.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)
                                             + "\n", encoding="utf8", newline="\n")
    print(result["matched"], "/", result["total"])
    return int(any(rc.values()))


if __name__ == "__main__":
    raise SystemExit(main())
