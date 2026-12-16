"""越线计数核心状态机（自行实现，不依赖 ultralytics 内置 solutions）。"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .config import CLASS_ORDER, Config, LineConfig, VEHICLE_CLASSES
from .geometry import Point, clip_point_to_segment, signed_distance


@dataclass
class Detection:
    """一帧内某个跟踪目标送入计数器的观测。"""

    track_id: int
    cls_id: int
    conf: float
    x: float
    y: float
    xyxy: Optional[Tuple[float, float, float, float]] = None


@dataclass
class Event:
    """一次越线事件。"""

    frame: int
    time_s: float
    line: str
    direction: str
    track_id: int
    cls_id: int
    cls_name: str
    conf: float
    x: float
    y: float
    speed_kmh: Optional[float] = None
    xyxy: Optional[Tuple[float, float, float, float]] = None

    def to_row(self) -> dict:
        return {
            "frame": self.frame,
            "time_s": round(self.time_s, 3),
            "line": self.line,
            "direction": self.direction,
            "track_id": self.track_id,
            "class": self.cls_name,
            "conf": round(self.conf, 3),
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "speed_kmh": None if self.speed_kmh is None else round(self.speed_kmh, 1),
        }


@dataclass
class _TrackState:
    track_id: int
    cls_id: int = -1
    conf: float = 0.0
    frames: int = 0
    last_frame: int = -10**9
    last_point: Optional[Point] = None
    armed: Dict[str, int] = field(default_factory=dict)  # 计数线名 -> 轨迹当前所在侧（+1/-1/0 未武装）
    last_cross: Dict[str, int] = field(default_factory=dict)
    speed_kmh: Optional[float] = None


class LineCrossingCounter:
    """多计数线、分方向、分车型的越线计数器。

    关键设计：
    1. 滞回带（deadband）：锚点离计数线的有符号距离超过 deadband_px 才把轨迹“武装”到该侧；
       只有已武装在另一侧的轨迹，在越过计数线并冲出滞回带时才计一次数，抑制车辆压线/检测框抖动造成的反复计数。
    2. 位移约束：相邻两帧锚点位移超过 max_step_px 视为跟踪 ID 跳变，不计数。
    3. 冷却帧：同一轨迹在同一条线上 cooldown_frames 帧内只计一次。
    4. 轨迹年龄：轨迹出现至少 min_track_frames 帧才参与计数，过滤瞬时误检。
    5. 交点投影：把越线时刻的锚点垂直投影到计数线上，投影必须落在线段内才计数。
    """

    def __init__(self, cfg: Config, fps: float, class_names: Optional[dict] = None):
        self.cfg = cfg
        self.fps = max(float(fps), 1e-6)
        self.lines: List[LineConfig] = list(cfg.lines)
        self.class_names = dict(VEHICLE_CLASSES)
        if class_names:
            self.class_names.update({int(k): str(v) for k, v in class_names.items() if int(k) in VEHICLE_CLASSES})
        self._tracks: Dict[int, _TrackState] = {}
        self.events: List[Event] = []

    # ------------------------------------------------------------------ public
    def update(self, frame: int, detections: Iterable[Detection]) -> List[Event]:
        """送入一帧观测，返回本帧新产生的越线事件。"""
        new_events: List[Event] = []
        seen = set()
        for det in detections:
            seen.add(det.track_id)
            st = self._tracks.get(det.track_id)
            if st is None:
                st = _TrackState(track_id=det.track_id)
                self._tracks[det.track_id] = st
            self._advance(st, det, frame, new_events)
        # 清理长时间失联的轨迹状态
        expired = [tid for tid, st in self._tracks.items() if tid not in seen and frame - st.last_frame > self.cfg.max_age_frames]
        for tid in expired:
            del self._tracks[tid]
        self.events.extend(new_events)
        return new_events

    # ----------------------------------------------------------------- private
    def _advance(self, st: _TrackState, det: Detection, frame: int, out: List[Event]) -> None:
        cfg = self.cfg
        point: Point = (det.x, det.y)
        st.cls_id = det.cls_id
        st.conf = det.conf

        # ---- 速度估计（EMA 平滑），仅在标定过像素/米比例时启用 ----
        if st.last_point is not None and cfg.pixels_per_meter and st.frames > 0:
            gap = max(frame - st.last_frame, 1)
            dist = math.hypot(point[0] - st.last_point[0], point[1] - st.last_point[1])
            v = dist * self.fps / gap / cfg.pixels_per_meter * 3.6
            if v < 400:  # 过滤异常跳变速度
                st.speed_kmh = v if st.speed_kmh is None else cfg.speed_smooth * v + (1 - cfg.speed_smooth) * st.speed_kmh

        disp = None
        if st.last_point is not None:
            disp = math.hypot(point[0] - st.last_point[0], point[1] - st.last_point[1])

        for line in self.lines:
            d_now = signed_distance(line.p1, line.p2, point)
            armed_side = st.armed.get(line.name, 0)
            can_count = (
                st.frames > 0
                and st.last_point is not None
                and st.frames + 1 >= cfg.min_track_frames
                and armed_side != 0
                and armed_side * d_now < 0  # 当前已在计数线另一侧
                and abs(d_now) > cfg.deadband_px  # 且已冲出滞回带
                and frame - st.last_cross.get(line.name, -10**9) >= cfg.cooldown_frames
                and disp is not None
                and disp <= cfg.max_step_px
            )
            if can_count:
                proj = clip_point_to_segment(point, line.p1, line.p2)
                if proj is not None:
                    direction = line.labels[0] if d_now > 0 else line.labels[1]
                    st.last_cross[line.name] = frame
                    ev = Event(
                        frame=frame,
                        time_s=frame / self.fps,
                        line=line.name,
                        direction=direction,
                        track_id=det.track_id,
                        cls_id=det.cls_id,
                        cls_name=self.class_names.get(det.cls_id, str(det.cls_id)),
                        conf=det.conf,
                        x=float(proj[0]),
                        y=float(proj[1]),
                        speed_kmh=st.speed_kmh,
                        xyxy=det.xyxy,
                    )
                    out.append(ev)
            # 更新“武装”状态：离开滞回带才把轨迹归到新的一侧
            if abs(d_now) > cfg.deadband_px:
                st.armed[line.name] = 1 if d_now > 0 else -1

        st.frames += 1
        st.last_frame = frame
        st.last_point = point

    # ---------------------------------------------------------------- summary
    def summary(self) -> dict:
        by_line: Dict[str, dict] = {}
        for line in self.lines:
            by_line[line.name] = {"total": 0, "by_direction": {line.labels[0]: 0, line.labels[1]: 0}, "by_class": {}}
        by_direction: Dict[str, int] = {}
        for line in self.lines:
            for lb in line.labels:
                by_direction.setdefault(lb, 0)
        by_class: Dict[str, int] = {}
        for ev in self.events:
            bl = by_line[ev.line]
            bl["total"] += 1
            bl["by_direction"][ev.direction] = bl["by_direction"].get(ev.direction, 0) + 1
            bl["by_class"][ev.cls_name] = bl["by_class"].get(ev.cls_name, 0) + 1
            by_direction[ev.direction] = by_direction.get(ev.direction, 0) + 1
            by_class[ev.cls_name] = by_class.get(ev.cls_name, 0) + 1
        ordered_class = {k: by_class[k] for k in CLASS_ORDER if k in by_class}
        ordered_class.update({k: v for k, v in by_class.items() if k not in ordered_class})
        return {
            "total": len(self.events),
            "by_direction": by_direction,
            "by_class": ordered_class,
            "by_line": by_line,
        }