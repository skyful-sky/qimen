"""由分箱統計產生純 SVG。不嵌入原始個案、指令或外部資源。"""

from html import escape
import math


def calibration_plot(named):
    w = 350 * len(named)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 387" width="{w}" height="387" role="img">',
        "<title>普通基準的可靠度圖</title><desc>圓面積代表各分箱樣本量比例，虛線是理想校準。</desc>",
        '<rect width="100%" height="100%" fill="#f7f9f8"/>',
        '<g font-family="system-ui, sans-serif" fill="#183f41">',
    ]
    for j, (label, metrics) in enumerate(named):
        x = 350 * j + 53
        color = ["#00766d", "#35559b", "#aa511a"][j % 3]
        parts.append(
            f'<text x="{x - 24}" y="30" font-size="19" font-weight="700">{escape(label)}</text>'
        )
        parts.append(
            f'<text x="{x - 24}" y="51" font-size="13">n = {metrics["n"]:,}　ECE = {metrics["ece"]:.4f}</text>'
        )
        for tick in (0, 0.25, 0.50, 0.75, 1):
            xx = x + 250 * tick
            yy = 323 - 250 * tick
            txt = f"{tick:g}"
            parts.append(
                f'<path d="M{xx},73 V323 M{x},{yy} h250" stroke="#d6e2df" fill="none"/>'
            )
            parts.append(
                f'<text x="{xx}" y="342" font-size="12" text-anchor="middle">{txt}</text>'
            )
            parts.append(
                f'<text x="{x - 8}" y="{yy + 4}" font-size="12" text-anchor="end">{txt}</text>'
            )
        parts.append(
            f'<path d="M{x},323 l250,-250" stroke="#627676" stroke-width="1.3" stroke-dasharray="4 4"/>'
        )
        for row in metrics["reliability"]:
            xx = x + 250 * row["pred"]
            yy = 323 - 250 * row["obs"]
            r = max(2, 16 * math.sqrt(row["n"] / metrics["n"]))
            parts.append(
                f'<circle cx="{xx:.2f}" cy="{yy:.2f}" r="{r:.2f}" fill="{color}" fill-opacity=".74" stroke="{color}"><title>分箱 {row["bin"] + 1}，{row["n"]} 筆，預測 {row["pred"]:.3f}，觀察 {row["obs"]:.3f}</title></circle>'
            )
    parts.extend(
        [
            f'<text x="{w / 2}" y="373" font-size="14" text-anchor="middle">橫軸為平均預測機率　縱軸為實際事件比例　圓面積反映各箱樣本量　虛線為理想校準</text>',
            "</g></svg>",
        ]
    )
    return "\n".join(parts) + "\n"


def interval_forest(data, labels, series, title):
    """每個來源用本身的對稱 BSS 尺度，兩個評估分區共軸。"""
    width = 984
    step = 48
    panel = step * len(series) + 91
    height = 108 + panel * len(labels) + 36
    a, b = 250, 730
    mid = (a + b) / 2
    colors = {"oof": "#547293", "oot": "#a4451a"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f"<title>{escape(title)}</title><desc>橫線為未校正的時間群組 95% 區間。各來源採不同橫軸範圍。橘色為時外確認，藍色為發現區折外。</desc>",
        '<rect width="100%" height="100%" fill="#f5f7f6"/>',
        '<g font-family="system-ui,sans-serif" fill="#153041">',
        f'<text x="28" y="37" font-size="22" font-weight="700">{escape(title)}</text>',
        '<text x="28" y="67" font-size="14">橫線為 95% 區間。各來源分開定標，數值右移表示改善。</text>',
    ]
    for j, (split, caption) in enumerate((("oof", "折外"), ("oot", "時外"))):
        x = 744 + j * 102
        parts.append(
            f'<circle cx="{x}" cy="34" r="6" fill="{colors[split]}"/><text x="{x + 14}" y="40" font-size="16">{caption}</text>'
        )
    for j, (name, caption) in enumerate(labels.items()):
        y = 86 + j * panel
        rows = {s: data[s][name]["models"] for s in colors}
        limit = max(
            0.003,
            max(
                abs(v)
                for r in rows.values()
                for key in series
                for v in (r[key]["ci95"] or (r[key]["bss"],))
            ),
        )
        limit = math.ceil(limit * 1000) / 1000

        def loc(v):
            return mid + v / limit * (b - mid)

        parts.extend(
            [
                f'<rect x="16" y="{y}" width="952" height="{panel - 12}" rx="10" fill="#ffffff"/>',
                f'<text x="31" y="{y + 28}" font-size="17" font-weight="600">{escape(caption)}</text>',
                f'<text x="800" y="{y + 28}" font-size="13">折外</text><text x="891" y="{y + 28}" font-size="13">時外</text>',
            ]
        )
        for tick in (-limit, -limit / 2, 0, limit / 2, limit):
            x = loc(tick)
            color = "#80929a" if tick == 0 else "#e2e8e8"
            parts.append(
                f'<path d="M{x:.1f} {y + 42}v{len(series) * step}" stroke="{color}"/>'
            )
            parts.append(
                f'<text text-anchor="middle" x="{x:.1f}" y="{y + 31}" font-size="12">{tick:+.4f}</text>'
            )
        for i, (key, show) in enumerate(series.items()):
            base = y + 60 + step * i
            parts.append(
                f'<text x="32" y="{base + 5}" font-size="15">{escape(show)}</text>'
            )
            for idx, (s, r) in enumerate(rows.items()):
                v = r[key]
                lo, hi = v["ci95"] or (v["bss"],) * 2
                cy = base - 7 + 14 * idx
                c = colors[s]
                parts.append(
                    f'<path d="M{loc(lo):.1f} {cy}H{loc(hi):.1f}" stroke="{c}" stroke-width="2.5"/>'
                )
                parts.append(
                    f'<circle cx="{loc(v["bss"]):.1f}" cy="{cy}" r="4" fill="{c}"><title>{escape(show)} {v["bss"]:+.6f}，{lo:+.6f} 至 {hi:+.6f}</title></circle>'
                )
                parts.append(
                    f'<text x="{845 + idx * 93}" y="{base + 5}" font-size="14" text-anchor="end" fill="{c}">{v["bss"]:+.5f}</text>'
                )
    parts += ["</g>", "</svg>"]
    return "\n".join(parts) + "\n"
