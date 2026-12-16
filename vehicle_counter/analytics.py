"""统计分析图表与 HTML 报告生成。"""
from __future__ import annotations

import base64
import html
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.font_manager import FontProperties  # noqa: E402

from .config import CLASS_ORDER, CLASS_ZH

DIR_HEX = ["#22D3EE", "#FB923C"]
CLASS_HEX = {
    "car": "#22D3EE",
    "truck": "#FBBF24",
    "bus": "#F87171",
    "motorcycle": "#A78BFA",
    "bicycle": "#34D399",
}

_FONT_CACHE: Optional[FontProperties] = None


def _font() -> FontProperties:
    global _FONT_CACHE
    if _FONT_CACHE is None:
        for p in ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc"]:
            if Path(p).exists():
                _FONT_CACHE = FontProperties(fname=p)
                break
        else:
            _FONT_CACHE = FontProperties()
    return _FONT_CACHE


def _style(ax):
    fp = _font()
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontproperties(fp)
        lab.set_color("#475569")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#CBD5E1")
    ax.tick_params(colors="#94A3B8", length=0)
    ax.grid(axis="y", color="#E2E8F0", linewidth=0.8)
    ax.set_axisbelow(True)


def plot_timeline(events, duration_s: float, out_png: Path, labels: Sequence[str], bin_s: float = 1.0) -> Path:
    """分方向流量柱状图 + 累计曲线。"""
    fp = _font()
    n_bins = max(int(math.ceil(duration_s / bin_s)), 1)
    edges = np.arange(0, n_bins + 1) * bin_s
    counts = {lb: np.zeros(n_bins) for lb in labels}
    for ev in events:
        idx = min(int(ev.time_s // bin_s), n_bins - 1)
        counts.setdefault(ev.direction, np.zeros(n_bins))[idx] += 1

    fig, ax = plt.subplots(figsize=(9.2, 3.6), dpi=150)
    bottom = np.zeros(n_bins)
    for i, lb in enumerate(labels):
        c = counts.get(lb, np.zeros(n_bins))
        ax.bar(edges[:-1] + bin_s / 2, c, width=bin_s * 0.72, bottom=bottom, color=DIR_HEX[i % 2], label=lb, zorder=3)
        bottom += c
    ax.set_ylabel("每 %.0f 秒通过车辆数（辆）" % bin_s, fontproperties=fp, color="#475569")
    ax.set_xlabel("时间（秒）", fontproperties=fp, color="#475569")
    ax.set_title("车流量时间分布与累计曲线", fontproperties=fp, loc="left", color="#0F172A", fontsize=12, pad=12)
    ax.set_xlim(0, n_bins * bin_s)
    ax.set_ylim(0, max(bottom.max() * 1.35, 1))
    _style(ax)

    ax2 = ax.twinx()
    total_cum = np.cumsum(bottom)
    t = edges[1:]
    ax2.plot(np.concatenate([[0], t]), np.concatenate([[0], total_cum]), color="#0F172A", linewidth=2.0, marker="o", markersize=3.5, zorder=5, label="累计")
    ax2.set_ylabel("累计（辆）", fontproperties=fp, color="#475569")
    ax2.spines["top"].set_visible(False)
    for lab in ax2.get_yticklabels():
        lab.set_fontproperties(fp)
        lab.set_color("#475569")
    ax2.tick_params(colors="#94A3B8", length=0)
    ax2.set_ylim(0, max(total_cum.max() * 1.18, 1))

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    leg = ax.legend(h1 + h2, l1 + l2, prop=fp, frameon=False, loc="upper left", ncol=3, fontsize=9)
    for txt in leg.get_texts():
        txt.set_color("#334155")
    fig.tight_layout()
    fig.savefig(out_png, facecolor="white")
    plt.close(fig)
    return out_png


def plot_class_distribution(by_class: Dict[str, int], out_png: Path) -> Path:
    """车型分布水平条形图。"""
    fp = _font()
    names = [c for c in CLASS_ORDER if by_class.get(c)]
    if not names:
        names = ["car"]
    vals = [by_class.get(c, 0) for c in names]
    names = names[::-1]
    vals = vals[::-1]
    total = max(sum(vals), 1)
    fig, ax = plt.subplots(figsize=(6.0, 2.9), dpi=150)
    colors = [CLASS_HEX.get(c, "#94A3B8") for c in names]
    bars = ax.barh([CLASS_ZH.get(c, c) for c in names], vals, color=colors, height=0.56, zorder=3)
    for b, v in zip(bars, vals):
        ax.text(b.get_width() + max(vals) * 0.015, b.get_y() + b.get_height() / 2, f"{v}  ({v / total * 100:.0f}%)", va="center", fontproperties=fp, fontsize=9, color="#334155")
    ax.set_xlim(0, max(vals) * 1.28 + 0.5)
    ax.set_title("车型分布", fontproperties=fp, loc="left", color="#0F172A", fontsize=12, pad=12)
    for lab in ax.get_yticklabels():
        lab.set_fontproperties(fp)
        lab.set_color("#334155")
    _style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#E2E8F0", linewidth=0.8)
    fig.tight_layout()
    fig.savefig(out_png, facecolor="white")
    plt.close(fig)
    return out_png


def plot_speed(events, out_png: Path) -> Optional[Path]:
    """车速估计直方图（无速度数据时返回 None）。"""
    fp = _font()
    speeds = [ev.speed_kmh for ev in events if ev.speed_kmh is not None]
    if len(speeds) < 3:
        return None
    fig, ax = plt.subplots(figsize=(6.0, 2.9), dpi=150)
    ax.hist(speeds, bins=10, color="#22D3EE", edgecolor="white", zorder=3)
    mean_v = float(np.mean(speeds))
    ax.axvline(mean_v, color="#0F172A", linestyle="--", linewidth=1.3)
    top = ax.get_ylim()[1]
    ax.text(
        mean_v + (ax.get_xlim()[1] - ax.get_xlim()[0]) * 0.018,
        top * 0.95,
        f"均值 {mean_v:.0f} km/h",
        fontproperties=fp,
        fontsize=9,
        color="#0F172A",
        va="top",
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor="#CBD5E1", linewidth=0.8),
    )
    ax.set_xlabel("估计车速（km/h）", fontproperties=fp, color="#475569")
    ax.set_ylabel("车辆数", fontproperties=fp, color="#475569")
    ax.set_title("车速估计分布（像素/米标定）", fontproperties=fp, loc="left", color="#0F172A", fontsize=12, pad=12)
    _style(ax)
    fig.tight_layout()
    fig.savefig(out_png, facecolor="white")
    plt.close(fig)
    return out_png


def _b64(png: Path) -> str:
    return base64.b64encode(Path(png).read_bytes()).decode("ascii")


def build_html_report(
    summary: dict,
    meta: dict,
    events,
    charts: Dict[str, Path],
    out_html: Path,
    tiles_sheet: Optional[Path] = None,
) -> Path:
    """生成自包含（图片以 base64 嵌入）的 HTML 结果报告。"""
    labels: List[str] = meta.get("dir_labels", [])
    total = summary.get("total", 0)
    by_dir = summary.get("by_direction", {})
    by_class = summary.get("by_class", {})
    cards = [("累计通过", f"{total}", "辆")]
    for lb in labels:
        cards.append((f"{lb}", f"{by_dir.get(lb, 0)}", "辆"))
    if meta.get("avg_speed") is not None:
        cards.append(("平均估计车速", f"{meta['avg_speed']:.0f}", "km/h"))
    cards.append(("处理帧率", f"{meta.get('fps_processing', 0):.1f}", "FPS"))

    cards_html = "".join(
        f'<div class="card"><div class="k">{html.escape(k)}</div><div class="v">{html.escape(str(v))}<span>{u}</span></div></div>'
        for k, v, u in cards
    )

    def img_block(key: str, title: str) -> str:
        p = charts.get(key)
        if not p:
            return ""
        return f'<div class="panel"><div class="panel-t">{html.escape(title)}</div><img src="data:image/png;base64,{_b64(p)}"/></div>'

    rows = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>"
        for row in (
            [ev.frame, f"{ev.time_s:.2f}", ev.line, ev.direction, ev.track_id, ev.cls_name, f"{ev.conf:.2f}", f"({ev.x:.0f}, {ev.y:.0f})", "-" if ev.speed_kmh is None else f"{ev.speed_kmh:.0f}"]
            for ev in events[:60]
        )
    )
    tiles_html = ""
    if tiles_sheet and Path(tiles_sheet).exists():
        tiles_html = f'<div class="panel"><div class="panel-t">越线事件截图核对（每格一次计数）</div><img src="data:image/png;base64,{_b64(tiles_sheet)}"/></div>'

    params = meta.get("config", {})
    param_rows = "".join(f"<tr><td>{html.escape(str(k))}</td><td>{html.escape(str(v))}</td></tr>" for k, v in params.items())

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>车辆越线计数报告 · {html.escape(str(meta.get('video', '')))}</title>
<style>
:root{{--bg:#F6F8FB;--card:#fff;--ink:#0F172A;--muted:#64748B;--line:#E2E8F0;--navy:#0B1220}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif}}
.wrap{{max-width:1080px;margin:0 auto;padding:36px 28px 60px}}
header{{background:var(--navy);color:#fff;border-radius:18px;padding:28px 32px;display:flex;justify-content:space-between;align-items:flex-end;gap:20px;flex-wrap:wrap}}
header h1{{margin:0 0 6px;font-size:24px;letter-spacing:.5px}}
header p{{margin:0;color:#94A3B8;font-size:13px}}
.badge{{background:rgba(34,211,238,.15);color:#22D3EE;border:1px solid rgba(34,211,238,.4);padding:6px 12px;border-radius:999px;font-size:12px;white-space:nowrap}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin:22px 0}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px}}
.card .k{{font-size:12px;color:var(--muted);letter-spacing:.5px}}
.card .v{{font-size:32px;font-weight:700;margin-top:6px;font-variant-numeric:tabular-nums}}
.card .v span{{font-size:12px;font-weight:400;color:var(--muted);margin-left:6px}}
.panel{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:16px 0}}
.panel-t{{font-size:14px;font-weight:700;margin-bottom:10px}}
.panel img{{width:100%;display:block;border-radius:8px}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
@media(max-width:800px){{.two{{grid-template-columns:1fr}}}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line)}}
th{{color:var(--muted);font-weight:600;font-size:12px;letter-spacing:.4px}}
td{{font-variant-numeric:tabular-nums}}
h2{{font-size:16px;margin:30px 0 8px}}
footer{{color:var(--muted);font-size:12px;margin-top:30px;text-align:center}}
</style></head>
<body><div class="wrap">
<header>
  <div><h1>车辆越线计数 · 实验结果</h1><p>Ultralytics YOLO11 + ByteTrack + 自研越线计数状态机</p></div>
  <div class="badge">视频 {html.escape(str(meta.get('video','')))} · {meta.get('frames',0)} 帧 · {meta.get('duration',0):.1f} s · {meta.get('wh','')}</div>
</header>
<div class="grid">{cards_html}</div>
{img_block('timeline', '车流量时间分布与累计曲线')}
<div class="two">{img_block('classes', '车型分布')}{img_block('speed', '车速估计分布')}</div>
{tiles_html}
<h2>越线事件明细（前 60 条）</h2>
<div class="panel" style="overflow:auto"><table>
<thead><tr><th>帧</th><th>时间 (s)</th><th>计数线</th><th>方向</th><th>轨迹 ID</th><th>车型</th><th>置信度</th><th>越线点 (px)</th><th>车速 (km/h)</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<h2>运行参数</h2>
<div class="panel"><table><thead><tr><th>参数</th><th>取值</th></tr></thead><tbody>{param_rows}</tbody></table></div>
<footer>由 vehicle_counter 自动生成 · 统计口径：车辆锚点（检测框底边中点）越过计数线且交点落在线段内</footer>
</div></body></html>"""
    out_html.write_text(doc, encoding="utf-8")
    return out_html