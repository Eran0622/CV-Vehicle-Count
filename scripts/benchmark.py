"""基准测试：GPU / CPU 推理吞吐、标注耗时、置信度与输入尺寸敏感性。

用法：python scripts/benchmark.py --config configs/default.yaml --sweep outputs/sweep --out outputs/benchmark
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from vehicle_counter.config import Config


def bench_stream(cfg: Config, device: str, frames_limit: int = 0) -> dict:
    """仅推理+跟踪（不绘制、不编码）的流式吞吐。"""
    from ultralytics import YOLO

    model = YOLO(cfg.model)
    t0 = time.perf_counter()
    stream = model.track(
        source=str(cfg.source), stream=True, persist=True, tracker=cfg.tracker, conf=cfg.conf, iou=cfg.iou, imgsz=cfg.imgsz, device=device, classes=cfg.classes, verbose=False
    )
    pre, inf, post = [], [], []
    n = 0
    for r in stream:
        n += 1
        for k, acc in (("preprocess", pre), ("inference", inf), ("postprocess", post)):
            if isinstance(r.speed, dict) and k in r.speed:
                acc.append(float(r.speed[k]))
        if frames_limit and n >= frames_limit:
            break
    wall = time.perf_counter() - t0
    return {
        "device": device,
        "frames": n,
        "wall_s": round(wall, 2),
        "fps": round(n / wall, 2),
        "preprocess_ms": round(float(np.mean(pre)), 2) if pre else None,
        "inference_ms": round(float(np.mean(inf)), 2) if inf else None,
        "postprocess_ms": round(float(np.mean(post)), 2) if post else None,
    }


def bench_annotator(cfg: Config, n: int = 30) -> dict:
    """标注绘制单帧耗时。"""
    import cv2

    from vehicle_counter.annotator import Annotator

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    ann = Annotator(1280, 720, cfg)
    dets = [
        {"xyxy": (440, 420, 540, 510), "tid": 12, "cls": "car", "ax": 490, "ay": 510},
        {"xyxy": (740, 430, 830, 520), "tid": 167, "cls": "truck", "ax": 785, "ay": 520},
        {"xyxy": (300, 300, 360, 350), "tid": 33, "cls": "car", "ax": 330, "ay": 350},
    ]
    summary = {
        "total": 12,
        "by_direction": {"驶近": 5, "驶离": 7},
        "by_class": {"car": 8, "truck": 4},
        "by_line": {"左侧车道": {"total": 5, "by_direction": {"驶近": 5, "驶离": 0}}, "右侧车道": {"total": 7, "by_direction": {"驶近": 0, "驶离": 7}}},
    }
    ann.draw(frame, dets, summary, 0, stats={"fps": 60, "device": "CUDA"})
    t0 = time.perf_counter()
    for i in range(n):
        ann.draw(frame, dets, summary, i, stats={"fps": 60, "device": "CUDA"})
    ms = (time.perf_counter() - t0) / n * 1000
    return {"annotator_ms_per_frame": round(ms, 2)}


def collect_sweep(sweep_dir: Path):
    rows = []
    if not sweep_dir.exists():
        return rows
    for d in sorted(sweep_dir.iterdir()):
        sj = d / "summary.json"
        if not sj.exists():
            continue
        data = json.loads(sj.read_text(encoding="utf-8"))
        name = d.name
        kind, val = (name.split("_", 1) + [""])[:2]
        rows.append(
            {
                "group": kind,
                "value": float(val) if val else None,
                "total": data["summary"]["total"],
                "by_direction": data["summary"]["by_direction"],
                "by_class": data["summary"]["by_class"],
                "fps_processing": data["meta"].get("fps_processing"),
                "sweep": data["meta"].get("conf") if kind == "conf" else data["meta"].get("imgsz"),
            }
        )
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/default.yaml")
    ap.add_argument("--sweep", default="outputs/sweep")
    ap.add_argument("--out", default="outputs/benchmark")
    ap.add_argument("--cpu-frames", type=int, default=0, help="CPU 测试帧数上限，0=全视频")
    args = ap.parse_args()

    cfg = Config.from_yaml(args.config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    result = {"speeds": {}, "annotator": bench_annotator(cfg)}
    for dev in ["0", "cpu"]:
        limit = args.cpu_frames if dev == "cpu" else 0
        r = bench_stream(cfg, dev, frames_limit=limit)
        result["speeds"][dev] = r
        print("speed", r)
    result["sweep"] = collect_sweep(Path(args.sweep))
    (out / "benchmark.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in result["sweep"]:
        print("sweep", row["group"], row["value"], "total", row["total"], row["by_direction"], row["by_class"], "fps", row["fps_processing"])


if __name__ == "__main__":
    main()