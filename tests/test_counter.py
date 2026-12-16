"""越线计数状态机单元测试（纯几何轨迹，不需要加载模型）。"""
from __future__ import annotations

import pytest

from vehicle_counter.config import Config, LineConfig
from vehicle_counter.counter import Detection, LineCrossingCounter

CAR = 2
TRUCK = 7


def make_counter(lines=None, **kw):
    params = dict(pixels_per_meter=None, deadband_px=5.0, cooldown_frames=15, max_step_px=120.0, min_track_frames=3)
    params.update(kw)
    lines = lines or [LineConfig("L", (0, 100), (200, 100), ("驶近", "驶离"))]
    return LineCrossingCounter(Config(lines=lines, **params), fps=10.0)


def feed(counter, ys, tid=1, cls_id=CAR, x=100.0, start=0, conf=0.9):
    events = []
    for i, y in enumerate(ys):
        events += counter.update(start + i, [Detection(tid, cls_id, conf, x, y)])
    return events


def test_downward_crossing_counted_once():
    c = make_counter()
    evs = feed(c, [20, 50, 80, 110, 140])
    assert len(evs) == 1
    ev = evs[0]
    assert ev.direction == "驶近"
    assert ev.cls_name == "car"
    assert ev.frame == 3
    assert ev.x == pytest.approx(100.0)
    assert ev.y == pytest.approx(100.0)


def test_upward_crossing_gives_reverse_direction():
    c = make_counter()
    evs = feed(c, [180, 150, 120, 90, 60])
    assert len(evs) == 1
    assert evs[0].direction == "驶离"


def test_crossing_outside_segment_ignored():
    c = make_counter()
    evs = feed(c, [20, 50, 80, 110, 140], x=300.0)  # 在计数线延长线上，但不在线段内
    assert evs == []


def test_jitter_within_deadband_counted_once():
    c = make_counter()
    evs = feed(c, [20, 60, 97, 103, 97, 103, 110, 140])
    assert len(evs) == 1
    assert evs[0].direction == "驶近"


def test_oscillation_after_crossing_suppressed_by_cooldown():
    c = make_counter()
    evs = feed(c, [20, 60, 110, 90, 110, 90, 110])
    assert len(evs) == 1


def test_reverse_crossing_after_cooldown_counted():
    c = make_counter()
    ys = [20, 60, 110] + [140] * 20 + [100, 60, 20]
    evs = feed(c, ys)
    assert [e.direction for e in evs] == ["驶近", "驶离"]


def test_teleport_jump_ignored():
    c = make_counter()
    evs = feed(c, [20, 40, 300])  # 单帧跳变 260px > max_step_px
    assert evs == []


def test_min_track_frames_filters_young_track():
    c = make_counter(min_track_frames=3)
    evs = feed(c, [30, 120])  # 第 2 帧就越线，轨迹年龄不足
    assert evs == []


def test_speed_estimation_and_summary():
    c = make_counter(pixels_per_meter=10.0)  # 10px/帧，10fps -> 10 m/s = 36 km/h
    evs = feed(c, [40, 50, 60, 70, 80, 90, 100, 110, 120, 130], cls_id=TRUCK)
    assert len(evs) == 1
    assert evs[0].speed_kmh == pytest.approx(36.0, rel=0.08)
    s = c.summary()
    assert s["total"] == 1
    assert s["by_class"] == {"truck": 1}
    assert s["by_direction"] == {"驶近": 1, "驶离": 0}
    assert s["by_line"]["L"]["total"] == 1


def test_multiple_lines_counted_independently():
    lines = [
        LineConfig("左", (0, 100), (200, 100), ("驶近", "驶离")),
        LineConfig("右", (210, 100), (400, 100), ("驶近", "驶离")),
    ]
    c = make_counter(lines=lines)
    e1 = feed(c, [20, 50, 80, 110, 140], tid=1, x=100.0)
    e2 = feed(c, [20, 50, 80, 110, 140], tid=2, x=300.0, start=10)
    assert len(e1) == 1 and e1[0].line == "左"
    assert len(e2) == 1 and e2[0].line == "右"
    s = c.summary()
    assert s["total"] == 2
    assert s["by_line"]["左"]["total"] == 1 and s["by_line"]["右"]["total"] == 1


def test_stale_track_state_is_cleaned():
    c = make_counter(max_age_frames=5)
    feed(c, [20, 50, 80, 110, 140], tid=1)
    for f in range(10, 20):
        c.update(f, [Detection(2, CAR, 0.9, 50.0, 50.0)])
    assert 1 not in c._tracks  # 长时间失联的轨迹已被移除