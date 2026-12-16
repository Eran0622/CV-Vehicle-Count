"""Gradio 交互界面：上传视频、调整计数线与置信度、查看标注视频与统计结果。"""
from __future__ import annotations

import copy
import time
from pathlib import Path

from .config import CLASS_ZH, Config, LineConfig


def _run_once(cfg: Config, video_path: str, y_left: float, y_right: float, conf: float, out_root: Path = Path("outputs/gui_runs")):
    from .pipeline import VideoCounterPipeline

    c = copy.deepcopy(cfg)
    c.source = video_path
    c.conf = float(conf)
    # 按滑块位置重建水平计数线
    c.lines = [
        LineConfig("左侧车道", (60, float(y_left)), (595, float(y_left)), ("驶近", "驶离")),
        LineConfig("右侧车道", (700, float(y_right)), (1140, float(y_right)), ("驶近", "驶离")),
    ]
    out = out_root / time.strftime("run_%Y%m%d_%H%M%S")
    res = VideoCounterPipeline(c, out_dir=out, save_video=True, make_tiles=True, make_report=True, verbose=False).run()
    s = res.summary
    bd = s.get("by_direction", {})
    bc = s.get("by_class", {})
    dev_text = "CPU" if str(c.device) in ("cpu", "-1") else f"CUDA:{c.device}"
    lines = [
        f"### 统计结果（{Path(c.source).name}）",
        f"- **累计通过：{s.get('total', 0)} 辆**",
        f"- 驶近：{bd.get('驶近', 0)} 辆 ｜ 驶离：{bd.get('驶离', 0)} 辆",
        "- 车型：" + "、".join(f"{CLASS_ZH.get(k, k)} {v}" for k, v in bc.items()),
        f"- 处理帧率：{res.meta.get('fps_processing', 0):.1f} FPS（{dev_text}，{res.meta.get('frames')} 帧 / {res.meta.get('duration')} s）",
    ]
    if res.meta.get("avg_speed"):
        lines.append(f"- 平均估计车速：{res.meta['avg_speed']:.1f} km/h")
    return str(res.video) if res.video else None, "\n".join(lines), str(res.report_html) if res.report_html else None, str(res.events_csv)


def build_demo(cfg: Config):
    import gradio as gr

    default_video = cfg.source if Path(cfg.source).exists() else None
    first_y = cfg.lines[0].p1[1] if cfg.lines else 560
    second_y = cfg.lines[1].p1[1] if len(cfg.lines) > 1 else 560

    with gr.Blocks(title="车辆越线计数系统 · YOLO11 + ByteTrack") as demo:
        gr.Markdown(
            "## 车辆越线计数系统\n"
            "上传一段固定机位的道路视频，系统用 **YOLO11 + ByteTrack** 逐帧检测跟踪车辆，"
            "当车辆锚点（检测框底边中点）越过计数线时计一次数，分方向、分车型汇总，并输出标注视频、CSV 明细与 HTML 报告。"
        )
        with gr.Row():
            with gr.Column(scale=5):
                video_in = gr.Video(label="输入视频", value=default_video)
                with gr.Row():
                    y_left = gr.Slider(360, 680, value=first_y, step=5, label="左侧车道计数线 y 坐标（px）")
                    y_right = gr.Slider(360, 680, value=second_y, step=5, label="右侧车道计数线 y 坐标（px）")
                conf = gr.Slider(0.05, 0.9, value=float(cfg.conf), step=0.05, label="检测置信度阈值 conf")
                btn = gr.Button("开始计数", variant="primary")
            with gr.Column(scale=6):
                video_out = gr.Video(label="标注结果视频", autoplay=True)
                stats_md = gr.Markdown("点击「开始计数」后在此显示结果。")
                with gr.Row():
                    report_file = gr.File(label="HTML 报告")
                    csv_file = gr.File(label="事件明细 CSV")
        def _fn(video, yl, yr, conf_value):
            return _run_once(cfg, video, yl, yr, conf_value)

        btn.click(_fn, inputs=[video_in, y_left, y_right, conf], outputs=[video_out, stats_md, report_file, csv_file])
        gr.Markdown("提示：计数线需横跨道路且位于车辆行驶经过的位置；`conf` 越低越容易检出远处小车，但误检也会增多。")
    return demo


def launch_gui(cfg: Config, port: int = 7860):
    demo = build_demo(cfg)
    demo.launch(server_name="127.0.0.1", server_port=port, inbrowser=False, show_error=True)