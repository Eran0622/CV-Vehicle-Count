"""可视化：检测框、计数线、越线动效与 HUD。"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import CLASS_ZH, Config

# 颜色（RGB）
NAVY = (11, 18, 32)
WHITE = (248, 250, 252)
MUTED = (148, 163, 184)
SOFT = (203, 213, 225)
LINE_GOLD = (255, 200, 61)
DIR_COLORS = [(34, 211, 238), (251, 146, 60)]  # 方向1 / 方向2
CLASS_COLORS = {
    "car": (34, 211, 238),
    "truck": (251, 191, 36),
    "bus": (248, 113, 113),
    "motorcycle": (167, 139, 250),
    "bicycle": (52, 211, 153),
}
FALLBACK_COLOR = (148, 163, 184)


def _bgr(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
    return (rgb[2], rgb[1], rgb[0])


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
        if bold
        else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc"]
    )
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


class Annotator:
    def __init__(self, width: int, height: int, cfg: Config, tag: str = ""):
        self.w, self.h = width, height
        self.cfg = cfg
        self.tag = tag
        self.scale = max(width / 1280.0, 0.75)
        s = self.scale
        self.f_title = _load_font(int(17 * s), True)
        self.f_small = _load_font(int(13 * s))
        self.f_tiny = _load_font(int(12 * s))
        self.f_big = _load_font(int(46 * s), True)
        self.f_mid = _load_font(int(15 * s), True)
        self.f_tag = _load_font(int(13 * s), True)
        self.f_label = _load_font(int(13 * s), True)
        self._flashes: List[dict] = []
        # 方向 → 颜色（按配置中方向标签首次出现的顺序分配）
        self.dir_colors: Dict[str, Tuple[int, int, int]] = {}
        for line in cfg.lines:
            for lb in line.labels:
                if lb not in self.dir_colors:
                    self.dir_colors[lb] = DIR_COLORS[len(self.dir_colors) % len(DIR_COLORS)]

    # ------------------------------------------------------------------ public
    def draw(
        self,
        frame_bgr: np.ndarray,
        detections: Sequence[dict],
        summary: dict,
        frame_idx: int,
        stats: Optional[dict] = None,
        new_events: Optional[Sequence] = None,
    ) -> np.ndarray:
        stats = stats or {}
        img = frame_bgr.copy()
        s = self.scale

        # 1) 计数线（cv2 抗锯齿绘制）
        for line in self.cfg.lines:
            p1 = (int(line.p1[0]), int(line.p1[1]))
            p2 = (int(line.p2[0]), int(line.p2[1]))
            cv2.line(img, p1, p2, _bgr(NAVY), max(2, int(8 * s)), cv2.LINE_AA)
            cv2.line(img, p1, p2, _bgr(LINE_GOLD), max(1, int(3 * s)), cv2.LINE_AA)
            for p in (p1, p2):
                cv2.circle(img, p, int(6 * s), _bgr(NAVY), -1, cv2.LINE_AA)
                cv2.circle(img, p, int(4 * s), _bgr(LINE_GOLD), -1, cv2.LINE_AA)

        # 2) 检测框
        for det in detections:
            x1, y1, x2, y2 = [int(v) for v in det["xyxy"]]
            color = _bgr(CLASS_COLORS.get(det["cls"], FALLBACK_COLOR))
            cv2.rectangle(img, (x1, y1), (x2, y2), color, max(1, int(2 * s)), cv2.LINE_AA)
            ax, ay = int(det["ax"]), int(det["ay"])
            cv2.circle(img, (ax, ay), max(2, int(3 * s)), _bgr(WHITE), -1, cv2.LINE_AA)

        # 3) 越线闪光
        if new_events:
            for ev in new_events:
                self._flashes.append(
                    {"frame": frame_idx, "x": ev.x, "y": ev.y, "text": f"+1 {ev.direction}", "color": self.dir_colors.get(ev.direction, DIR_COLORS[0])}
                )
        self._flashes = [f for f in self._flashes if frame_idx - f["frame"] <= 12]

        # 4) PIL 叠加层（半透明面板 + 文字）
        base = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).convert("RGBA")
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)

        # 4.1 越线闪光
        for f in self._flashes:
            age = frame_idx - f["frame"]
            radius = int((14 + age * 3.2) * s)
            alpha = int(230 * (1 - age / 13.0))
            col = f["color"]
            fx, fy = int(f["x"]), int(f["y"])
            d.ellipse([fx - radius, fy - radius, fx + radius, fy + radius], outline=col + (alpha,), width=max(2, int(3 * s)))
            d.text((fx + int(12 * s), fy - int(46 * s) - age * 2), f["text"], font=self.f_mid, fill=col + (alpha,), anchor="lm")

        # 4.2 检测框标签
        for det in detections:
            x1, y1, x2, y2 = [int(v) for v in det["xyxy"]]
            col = CLASS_COLORS.get(det["cls"], FALLBACK_COLOR)
            text = f"{det['cls']} #{det['tid']}"
            tw = d.textlength(text, font=self.f_label)
            th = int(21 * s)
            ty = y1 - th - int(4 * s)
            if ty < 2:
                ty = y1 + int(3 * s)
            tx = max(2, min(x1, self.w - int(tw) - int(16 * s)))
            d.rounded_rectangle([tx, ty, tx + tw + int(14 * s), ty + th], radius=int(5 * s), fill=col + (238,))
            d.text((tx + int(7 * s), ty + th / 2), text, font=self.f_label, fill=NAVY + (255,), anchor="lm")

        # 4.3 HUD 主面板
        pad = int(26 * s)
        pw = int(345 * s)
        ph = int(158 * s)
        d.rounded_rectangle([pad, pad, pad + pw, pad + ph], radius=int(16 * s), fill=(11, 18, 32, 196), outline=(255, 255, 255, 26), width=1)
        x0 = pad + int(20 * s)
        y0 = pad + int(16 * s)
        # 标题
        d.rounded_rectangle([x0, y0 + int(3 * s), x0 + int(4 * s), y0 + int(18 * s)], radius=2, fill=DIR_COLORS[0] + (255,))
        d.text((x0 + int(12 * s), y0 + int(10 * s)), "实时车流量统计", font=self.f_title, fill=WHITE + (255,), anchor="lm")
        d.text((pad + pw - int(18 * s), y0 + int(10 * s)), "YOLO11 · ByteTrack", font=self.f_tiny, fill=MUTED + (230,), anchor="rm")
        # 总数
        total = int(summary.get("total", 0))
        d.text((x0, y0 + int(28 * s)), f"{total}", font=self.f_big, fill=WHITE + (255,))
        d.text((x0 + int(d.textlength(f"{total}", font=self.f_big)) + int(10 * s), y0 + int(56 * s)), "辆 累计通过", font=self.f_small, fill=MUTED + (255,), anchor="lm")
        # 方向统计
        by_dir = summary.get("by_direction", {})
        labels = list(self.dir_colors.keys())
        cx = x0
        for lb in labels[:2]:
            col = self.dir_colors[lb]
            cy = y0 + int(86 * s)
            d.ellipse([cx, cy - int(4 * s), cx + int(8 * s), cy + int(4 * s)], fill=col + (255,))
            txt = f"{lb} {int(by_dir.get(lb, 0))}"
            d.text((cx + int(14 * s), cy), txt, font=self.f_mid, fill=SOFT + (255,), anchor="lm")
            cx += int(d.textlength(txt, font=self.f_mid)) + int(34 * s)
        # 车型分布
        by_class = summary.get("by_class", {})
        parts = []
        for cname in ["car", "truck", "bus", "motorcycle", "bicycle"]:
            if by_class.get(cname, 0) > 0 or cname in ("car", "truck"):
                parts.append(f"{CLASS_ZH.get(cname, cname)} {int(by_class.get(cname, 0))}")
        d.line([x0, pad + ph - int(40 * s), pad + pw - int(20 * s), pad + ph - int(40 * s)], fill=(255, 255, 255, 28), width=1)
        d.text((x0, pad + ph - int(20 * s)), "  ·  ".join(parts), font=self.f_small, fill=SOFT + (240,), anchor="lm")

        # 4.4 计数线标签
        by_line = summary.get("by_line", {})
        for line in self.cfg.lines:
            info = by_line.get(line.name, {})
            bd = info.get("by_direction", {})
            text = f"{line.name}  {line.labels[0]} {int(bd.get(line.labels[0], 0))} · {line.labels[1]} {int(bd.get(line.labels[1], 0))}"
            tw = d.textlength(text, font=self.f_tag)
            mx = (line.p1[0] + line.p2[0]) / 2
            my = (line.p1[1] + line.p2[1]) / 2 - int(26 * s)
            tx = max(4, min(mx - tw / 2 - int(10 * s), self.w - tw - int(24 * s)))
            ty = max(4, my - int(12 * s))
            d.rounded_rectangle([tx, ty, tx + tw + int(20 * s), ty + int(24 * s)], radius=int(12 * s), fill=(11, 18, 32, 205), outline=LINE_GOLD + (180,), width=1)
            d.text((tx + int(10 * s), ty + int(12 * s)), text, font=self.f_tag, fill=WHITE + (255,), anchor="lm")

        # 4.5 右下角状态条
        fps = stats.get("fps")
        if fps is not None:
            tail = f"{stats.get('device', '')} · {fps:.0f} FPS"
            tw = d.textlength(tail, font=self.f_small)
            bx1 = self.w - int(20 * s)
            by1 = self.h - int(20 * s)
            bx0 = bx1 - tw - int(22 * s)
            by0 = by1 - int(26 * s)
            d.rounded_rectangle([bx0, by0, bx1, by1], radius=int(13 * s), fill=(11, 18, 32, 190))
            d.text((bx0 + int(11 * s), (by0 + by1) / 2), tail, font=self.f_small, fill=SOFT + (255,), anchor="lm")

        out = Image.alpha_composite(base, overlay).convert("RGB")
        return cv2.cvtColor(np.asarray(out), cv2.COLOR_RGB2BGR)