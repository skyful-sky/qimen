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
