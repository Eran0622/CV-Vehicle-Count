"""配置数据类与 YAML 加载。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import yaml

# 我们关心的 COCO 车辆类：bicycle, car, motorcycle, bus, truck
VEHICLE_CLASSES = {1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
CLASS_ZH = {
    "car": "小汽车",
    "truck": "卡车",
    "bus": "客车",
    "motorcycle": "摩托车",
    "bicycle": "自行车",
}
CLASS_ORDER = ["car", "truck", "bus", "motorcycle", "bicycle"]


@dataclass
class LineConfig:
    """一条计数线。

    p1 -> p2 定义一个有向线段；车辆锚点从线段负侧（叉积 < 0）运动到正侧时
    记为 labels[0] 方向，反之记为 labels[1] 方向。
    """

    name: str
    p1: Tuple[float, float]
    p2: Tuple[float, float]
    labels: Tuple[str, str] = ("正向", "反向")

    @classmethod
    def from_dict(cls, d: dict) -> "LineConfig":
        labels = d.get("labels", ["正向", "反向"])
        return cls(
            name=str(d["name"]),
            p1=(float(d["p1"][0]), float(d["p1"][1])),
            p2=(float(d["p2"][0]), float(d["p2"][1])),
            labels=(str(labels[0]), str(labels[1])),
        )


@dataclass
class Config:
    model: str = "data/yolo11n.pt"
    source: str = "data/sample_video.mp4"
    device: str = "0"
    conf: float = 0.25
    iou: float = 0.5
    imgsz: int = 640
    tracker: str = "bytetrack.yaml"
    classes: List[int] = field(default_factory=lambda: [1, 2, 3, 5, 7])
    anchor: str = "bottom_center"  # bottom_center | centroid
    deadband_px: float = 5.0  # 滞回带：锚点离计数线超过该距离才认为“在某一侧”
    cooldown_frames: int = 15  # 同一轨迹在同一条线上两次计数的最小帧间隔
    max_step_px: float = 120.0  # 单帧位移超过该值视为跳变，不计数
    min_track_frames: int = 3  # 轨迹至少存活帧数（过滤刚出现的误检）
    max_age_frames: int = 30  # 轨迹失联超过该帧数则清理状态
    pixels_per_meter: Optional[float] = 65.0  # 计数线附近的标定比例；None 关闭测速
    speed_smooth: float = 0.5  # 速度 EMA 平滑系数
    lines: List[LineConfig] = field(
        default_factory=lambda: [
            LineConfig("左侧车道", (60, 560), (595, 560)),
            LineConfig("右侧车道", (700, 560), (1140, 560)),
        ]
    )

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Config":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        lines = [LineConfig.from_dict(x) for x in data.pop("lines", [])]
        known = {f for f in cls.__dataclass_fields__ if f != "lines"}
        kwargs = {k: v for k, v in data.items() if k in known}
        cfg = cls(**kwargs)
        if lines:
            cfg.lines = lines
        return cfg

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in self.__dataclass_fields__ if k != "lines"}
        d["lines"] = [
            {"name": l.name, "p1": list(l.p1), "p2": list(l.p2), "labels": list(l.labels)}
            for l in self.lines
        ]
        return d