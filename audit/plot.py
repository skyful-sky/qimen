"""用終期群集區間和方向彈性製作可縮放的並列表。"""

import argparse
import math
from html import escape

from .results import SUPP, check, read, unpack
from .tables import FOLDER, LABEL, series


def chart(data, extra):
    groups = [
        (
            "原始命理",
            lambda k, t: (
                k == "source" and t not in ("football", "market", "quake", "fomc")
            ),
        ),
        (
            "動態與配對事件",
            lambda k, t: k == "source" and t in ("football", "market", "quake", "fomc"),
        ),
        (
            "生命事件 · 狀態與死因",
            lambda k, t: k == "life" and not t.startswith(("when_", "which_")),
        ),
        (
            "生命事件 · 已知五年段，辨識年份",
            lambda k, t: k == "life" and t.startswith("when_"),
        ),
        (
            "生命事件 · 已知年份，辨識記錄類別",
            lambda k, t: k == "life" and t.startswith("which_"),
        ),
    ]
    series0 = [(kind, k, d) for kind, k, d in series(data) if kind != "panel"]
    span = 0.03
    for _, _, d in series0:
        m = d["models"]["R4-Stack"]
        span = max(span, abs(m["bss"]), *(abs(a) for a in m["bootstrap"]["bss"] or []))
    lim = math.asinh(span / 0.002) * 1.03

    def pos(x):
        return 817 + math.asinh(x / 0.002) / lim * 272

    w = 1340
    h = 198 + len(groups) * 44 + len(series0) * 35 + 92
    a = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="title desc">',
        '<title id="title">終期的雙向解釋覆蓋率與固定堆疊的樣本外 BSS</title>',
        '<desc id="desc">每個任務各一列。左欄顯示同一列能找出正反兩種條件的比率。右側顯示 R4-Stack 相對一般統計基準的 Brier 技能和配對群集區間。詳細數字見附表。</desc>',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<g font-family="Noto Sans CJK TC,Microsoft JhengHei,sans-serif" fill="#162f3e">',
    ]

    def label(x, y, s, size=16, anchor="start", color="#162f3e", bold=False):
        a.append(
            f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{escape(str(s))}</text>'
        )

    def rect(x, y, width, height, color):
        a.append(
            f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="{height}" fill="{color}"/>'
        )

    def line(x1, x2, y, col, thick):
        a.append(
            f'<line x1="{x1:.2f}" x2="{x2:.2f}" y1="{y}" y2="{y}" stroke="{col}" stroke-width="{thick}"/>'
        )

    label(26, 46, "同一批觀測的事後解釋與事前預測", 30, bold=True)
    label(
        26,
        81,
        "左欄可在結果揭曉後任選一條正向與一條反向條件。右欄固定使用事前指定的 R4-Stack，正值表示優於 T0。",
        18,
        color="#3d5864",
    )
    rect(18, 105, w - 36, 69, "#e8f0f2")
    for x, name in [
        (27, "終期任務"),
        (306, "列數"),
        (427, "雙向解釋率"),
        (817, "BSS 及配對群集 95% 區間"),
        (1268, "BSS"),
    ]:
        label(
            x,
            132,
            name,
            17,
            "middle" if x in (427, 817) else "start" if x == 27 else "end",
            bold=True,
        )
    ticks = [
        q
        for q in (-100, -10, -1, -0.1, -0.01, -0.002, 0, 0.002, 0.01, 0.1, 1, 10, 100)
        if abs(math.asinh(q / 0.002)) <= lim
    ]
    if pos(0.002) - pos(0) < 51:
        ticks = [q for q in ticks if abs(q) != 0.002]
    for q in ticks:
        label(pos(q), 161, f"{q:g}", 13, "middle", color="#476575")
    label(427, 159, "可兼容兩種結果", 14, "middle", color="#476575")
    y = 186
    count = 0
    for title, accept in groups:
        block = [(k, v) for kind, k, v in series0 if accept(kind, k)]
        rect(18, y, w - 36, 36, "#16394a")
        label(27, y + 25, title, 17, color="#ffffff", bold=True)
        y += 36
        for j, (k, v) in enumerate(block):
            count += 1
            if j % 2:
                rect(18, y, w - 36, 35, "#f5f8f9")
            r = v["models"]["R4-Stack"]
            d = extra["directions"][k]["All"]
            both = d["both"]
            rect(332, y + 12, 95, 11, "#d7e2e6")
            rect(332, y + 12, both * 95, 11, "#157675")
            rect(pos(-0.002), y, pos(0.002) - pos(-0.002), 35, "#e4eeed")
            for tick in ticks:
                rect(
                    pos(tick) - 0.55, y, 1.1, 35, "#65808d" if tick == 0 else "#d4dee2"
                )
            label(27, y + 24, LABEL[k], 16)
            label(306, y + 24, f"{d['n']:,}", 16, "end")
            value = "100%" if both == 1 else "<100%" if both > 0.9995 else f"{both:.1%}"
            label(511, y + 24, value, 15, "end")
            point = pos(r["bss"])
            col = "#265791" if r["bss"] >= 0 else "#9f462b"
            ci = r["bootstrap"]["bss"]
            if r["identical"]:
                rect(point - 4, y + 13, 8, 8, "#5d6870")
            else:
                if ci:
                    lo, hi = map(pos, ci)
                    line(lo, hi, y + 17, col, 2.4)
                    for p in (lo, hi):
                        rect(p - 0.85, y + 12, 1.7, 10, col)
                a.append(f'<circle cx="{point:.2f}" cy="{y + 17}" r="5" fill="{col}"/>')
            val = (
                "同值"
                if r["identical"]
                else f"{r['bss']:+.5f}"
                if abs(r["bss"]) >= 0.000005
                else f"{r['bss']:+.2g}"
            )
            label(
                1268, y + 24, val, 16, "end", color="#425969" if r["identical"] else col
            )
            y += 35
        y += 8
    check(count == 39, "漏列終期任務")
    label(
        27,
        y + 29,
        "橫軸採 asinh(BSS / 0.002) 壓縮極端值，刻度標原值。淡綠區為 ±0.002。灰方塊代表與 T0 的機率相同。",
        16,
    )
    label(
        27,
        y + 59,
        "區間為 5,000 次群集自助的未校正百分位。區間未列時只標點。正式優勢及等效裁決須另查全族校正。",
        16,
    )
    a.append("</g></svg>")
    return "\n".join(a) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    out = FOLDER / "paired.svg"
    text = chart(unpack(), read(SUPP))
    if parser.parse_args().check or out.exists():
        check(out.read_text() == text, "終期圖表不同")
    else:
        with out.open("x") as f:
            f.write(text)
