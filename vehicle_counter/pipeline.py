"""视频处理流水线：YOLO 跟踪 → 越线计数 → 标注绘制 → 统计与报告。"""
from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import analytics
from .annotator import Annotator
from .config import CLASS_ZH, Config, VEHICLE_CLASSES
from .counter import Detection, Event, LineCrossingCounter


@dataclass
class RunResult:
    out_dir: Path
    summary: dict
    meta: dict
    events: List[Event] = field(default_factory=list)
    video: Optional[Path] = None
    events_csv: Optional[Path] = None
    summary_json: Optional[Path] = None
    report_html: Optional[Path] = None
    tiles_sheet: Optional[Path] = None


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    paths = ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc"] if bold else ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
    for p in paths:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


class VideoCounterPipeline:
    def __init__(
        self,
        cfg: Config,
        out_dir: str | Path,
        save_video: bool = True,
        make_tiles: bool = True,
        make_report: bool = True,
        tile_limit: int = 96,
        verbose: bool = True,
    ):
        self.cfg = cfg
        self.out_dir = Path(out_dir)
        self.save_video = save_video
        self.make_tiles = make_tiles
        self.make_report = make_report
        self.tile_limit = tile_limit
        self.verbose = verbose
        self._tiles: List[tuple] = []

    # ------------------------------------------------------------------ public
    def run(self) -> RunResult:
        import imageio
        from ultralytics import YOLO

        cfg = self.cfg
        out = self.out_dir
        (out / "charts").mkdir(parents=True, exist_ok=True)

        cap = cv2.VideoCapture(str(cfg.source))
        if not cap.isOpened():
            raise FileNotFoundError(f"无法打开视频源: {cfg.source}")
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS)) or 25.0
        cap.release()

        model = YOLO(cfg.model)
        class_names = {int(k): str(v) for k, v in model.names.items()}
        counter = LineCrossingCounter(cfg, fps, class_names)
        annotator = Annotator(width, height, cfg, tag=str(cfg.device))

        video_path = out / "annotated.mp4"
        writer = None
        if self.save_video:
            writer = imageio.get_writer(
                str(video_path), fps=fps, codec="libx264", quality=7, pixelformat="yuv420p", macro_block_size=None, output_params=["-crf", "20", "-preset", "veryfast"]
            )

        t_wall0 = time.perf_counter()
        stream = model.track(
            source=str(cfg.source),
            stream=True,
            persist=True,
            tracker=cfg.tracker,
            conf=cfg.conf,
            iou=cfg.iou,
            imgsz=cfg.imgsz,
            device=cfg.device,
            classes=cfg.classes,
            verbose=False,
        )
        speeds = {"preprocess": [], "inference": [], "postprocess": []}
        n_frames = 0
        frame_idx = 0
        for r in stream:
            frame = r.orig_img
            if frame is None:
                continue
            if n_frames == 0:
                height, width = frame.shape[:2]
            n_frames += 1
            frame_idx = n_frames - 1

            for k in speeds:
                if isinstance(r.speed, dict) and k in r.speed:
                    speeds[k].append(float(r.speed[k]))

            track_dets: List[Detection] = []
            draw_dets = []
            boxes = r.boxes
            if boxes is not None and len(boxes) > 0 and boxes.id is not None:
                xyxy = boxes.xyxy.cpu().numpy()
                confs = boxes.conf.cpu().numpy()
                clss = boxes.cls.int().cpu().numpy()
                ids = boxes.id.int().cpu().numpy()
                for b, c, k, tid in zip(xyxy, confs, clss, ids):
                    x1, y1, x2, y2 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
                    ax = (x1 + x2) / 2.0
                    ay = y2 if cfg.anchor == "bottom_center" else (y1 + y2) / 2.0
                    cname = class_names.get(int(k), str(int(k)))
                    track_dets.append(Detection(int(tid), int(k), float(c), ax, ay, (x1, y1, x2, y2)))
                    draw_dets.append({"xyxy": (x1, y1, x2, y2), "tid": int(tid), "cls": cname, "ax": ax, "ay": ay})

            new_events = counter.update(frame_idx, track_dets)
            if self.make_tiles and new_events:
                for ev in new_events:
                    if len(self._tiles) < self.tile_limit:
                        self._tiles.append(self._make_tile(frame, ev))

            if writer is not None:
                elapsed = max(time.perf_counter() - t_wall0, 1e-6)
                stats = {"fps": n_frames / elapsed, "device": f"CUDA · {cfg.model.split('/')[-1]}" if str(cfg.device) not in ("cpu", "-1") else "CPU"}
                vis = annotator.draw(frame, draw_dets, counter.summary(), frame_idx, stats=stats, new_events=new_events)
                writer.append_data(cv2.cvtColor(vis, cv2.COLOR_BGR2RGB))

            if self.verbose and (frame_idx % 100 == 0 or frame_idx % 100 == 99):
                print(f"[vehicle_counter] frame {n_frames} | total={len(counter.events)} | tracks={len(track_dets)}", flush=True)

        if writer is not None:
            writer.close()
        wall = time.perf_counter() - t_wall0

        events = counter.events
        summary = counter.summary()
        duration = n_frames / fps

        dir_labels: List[str] = []
        for line in cfg.lines:
            for lb in line.labels:
                if lb not in dir_labels:
                    dir_labels.append(lb)

        # ---------- 统计输出 ----------
        events_csv = out / "events.csv"
        fieldnames = ["frame", "time_s", "line", "direction", "track_id", "class", "conf", "x", "y", "speed_kmh"]
        with events_csv.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for ev in events:
                w.writerow(ev.to_row())

        all_speeds = [ev.speed_kmh for ev in events if ev.speed_kmh is not None]
        avg_speed = float(np.mean(all_speeds)) if all_speeds else None
        meta = {
            "video": Path(cfg.source).name,
            "wh": f"{width}x{height}",
            "width": width,
            "height": height,
            "fps": fps,
            "frames": n_frames,
            "duration": round(duration, 2),
            "model": cfg.model,
            "device": str(cfg.device),
            "tracker": cfg.tracker,
            "conf": cfg.conf,
            "iou": cfg.iou,
            "imgsz": cfg.imgsz,
            "dir_labels": dir_labels,
            "avg_speed": avg_speed,
            "timing_ms": {k: float(np.mean(v)) if v else None for k, v in speeds.items()},
            "wall_time_s": round(wall, 2),
            "fps_processing": round(n_frames / wall, 2),
            "realtime_factor": round(fps / (n_frames / wall), 2),
            "config": {
                "model": cfg.model,
                "conf": cfg.conf,
                "iou": cfg.iou,
                "imgsz": cfg.imgsz,
                "device": cfg.device,
                "tracker": cfg.tracker,
                "anchor": cfg.anchor,
                "deadband_px": cfg.deadband_px,
                "cooldown_frames": cfg.cooldown_frames,
                "max_step_px": cfg.max_step_px,
                "min_track_frames": cfg.min_track_frames,
                "pixels_per_meter": cfg.pixels_per_meter,
                "classes": [VEHICLE_CLASSES.get(c, str(c)) for c in cfg.classes],
                "lines": [f"{l.name}: {l.p1} -> {l.p2} ({l.labels[0]}/{l.labels[1]})" for l in cfg.lines],
            },
        }

        summary_json = out / "summary.json"
        summary_json.write_text(json.dumps({"summary": summary, "meta": meta}, ensure_ascii=False, indent=2), encoding="utf-8")

        # ---------- 图表 ----------
        charts = {}
        charts["timeline"] = analytics.plot_timeline(events, duration, out / "charts" / "timeline.png", dir_labels)
        charts["classes"] = analytics.plot_class_distribution(summary.get("by_class", {}), out / "charts" / "classes.png")
        sp = analytics.plot_speed(events, out / "charts" / "speed.png")
        if sp:
            charts["speed"] = sp

        # ---------- 事件截图拼图 ----------
        tiles_sheet = None
        if self.make_tiles and self._tiles:
            tiles_sheet = self._build_tiles_sheet(out / "event_tiles.jpg")

        # ---------- HTML 报告 ----------
        report_html = None
        if self.make_report:
            report_html = analytics.build_html_report(summary, meta, events, charts, out / "report.html", tiles_sheet)

        result = RunResult(
            out_dir=out,
            summary=summary,
            meta=meta,
            events=events,
            video=video_path if (self.save_video and video_path.exists()) else None,
            events_csv=events_csv,
            summary_json=summary_json,
            report_html=report_html,
            tiles_sheet=tiles_sheet,
        )
        if self.verbose:
            print(json.dumps({"total": summary["total"], "by_direction": summary["by_direction"], "by_class": summary["by_class"], "fps": meta["fps_processing"]}, ensure_ascii=False))
        return result

    # ----------------------------------------------------------------- private
    def _make_tile(self, frame_bgr: np.ndarray, ev: Event) -> tuple:
        h, w = frame_bgr.shape[:2]
        if ev.xyxy is not None:
            x1, y1, x2, y2 = ev.xyxy
            m = 0.12 * max(x2 - x1, y2 - y1)
            x1, y1, x2, y2 = int(max(0, x1 - m)), int(max(0, y1 - m)), int(min(w, x2 + m)), int(min(h, y2 + m))
        else:
            x1, y1, x2, y2 = int(max(0, ev.x - 40)), int(max(0, ev.y - 40)), int(min(w, ev.x + 40)), int(min(h, ev.y + 40))
        if x2 - x1 < 8 or y2 - y1 < 8:
            return None
        crop = frame_bgr[y1:y2, x1:x2]
        side = 128
        ch, cw = crop.shape[:2]
        scale = min(side / cw, side / ch)
        nw, nh = max(1, int(cw * scale)), max(1, int(ch * scale))
        resized = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
        canvas = np.full((side, side, 3), (32, 18, 11), dtype=np.uint8)  # NAVY 近似
        ox, oy = (side - nw) // 2, (side - nh) // 2
        canvas[oy : oy + nh, ox : ox + nw] = resized
        rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
        caption = f"{ev.cls_name} · {ev.direction} · #{ev.track_id} · {ev.time_s:.1f}s"
        return Image.fromarray(rgb), caption

    def _build_tiles_sheet(self, out_path: Path) -> Optional[Path]:
        tiles = [t for t in self._tiles if t is not None]
        if not tiles:
            return None
        cols = 8
        rows = int(np.ceil(len(tiles) / cols))
        cell_w, cell_h, img_side, cap_h = 140, 152, 128, 20
        W, H = cols * cell_w + 12, rows * cell_h + 12
        sheet = Image.new("RGB", (W, H), (11, 18, 32))
        d = ImageDraw.Draw(sheet)
        f = _font(10)
        for i, (im, cap) in enumerate(tiles):
            r, c = divmod(i, cols)
            x = 6 + c * cell_w + (cell_w - img_side) // 2
            y = 6 + r * cell_h + 2
            sheet.paste(im, (x, y))
            d.text((x + img_side // 2, y + img_side + cap_h // 2), cap, font=f, fill=(203, 213, 225), anchor="mm")
        sheet.save(out_path, quality=90)
        return out_path