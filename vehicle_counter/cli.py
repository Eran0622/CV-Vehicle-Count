"""命令行入口：python -m vehicle_counter run / gui。"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from .config import Config


def _build_cfg(args) -> Config:
    cfg = Config.from_yaml(args.config) if args.config and Path(args.config).exists() else Config()
    overrides = {
        "model": args.model,
        "source": args.source,
        "device": args.device,
        "conf": args.conf,
        "imgsz": args.imgsz,
    }
    for k, v in overrides.items():
        if v is not None:
            setattr(cfg, k, v)
    return cfg


def cmd_run(args) -> int:
    from .pipeline import VideoCounterPipeline

    cfg = _build_cfg(args)
    pipe = VideoCounterPipeline(
        cfg,
        out_dir=args.out,
        save_video=not args.no_video,
        make_tiles=not args.no_tiles,
        make_report=not args.no_report,
    )
    res = pipe.run()
    print(f"[vehicle_counter] 输出目录: {res.out_dir}")
    for p in (res.video, res.events_csv, res.summary_json, res.report_html, res.tiles_sheet):
        if p:
            print(f"  - {p}")
    return 0


def cmd_gui(args) -> int:
    from .gui import launch_gui

    cfg = Config.from_yaml(args.config) if args.config and Path(args.config).exists() else Config()
    launch_gui(cfg, port=args.port)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="vehicle_counter", description="基于 YOLO11 + ByteTrack 的车辆越线计数系统")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="处理一段视频并输出计数结果")
    p_run.add_argument("--config", default="configs/default.yaml")
    p_run.add_argument("--source", default=None)
    p_run.add_argument("--model", default=None)
    p_run.add_argument("--device", default=None)
    p_run.add_argument("--conf", type=float, default=None)
    p_run.add_argument("--imgsz", type=int, default=None)
    p_run.add_argument("--out", default="outputs/run")
    p_run.add_argument("--no-video", action="store_true")
    p_run.add_argument("--no-tiles", action="store_true")
    p_run.add_argument("--no-report", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_gui = sub.add_parser("gui", help="启动 Gradio 交互界面")
    p_gui.add_argument("--config", default="configs/default.yaml")
    p_gui.add_argument("--port", type=int, default=7860)
    p_gui.set_defaults(func=cmd_gui)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())