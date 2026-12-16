"""计数线相关的几何工具。"""
from __future__ import annotations

import math
from typing import Optional, Tuple

Point = Tuple[float, float]


def signed_distance(p1: Point, p2: Point, p: Point) -> float:
    """点 p 到有向直线 p1->p2 的有符号垂距（像素）。

    叉积 (p2-p1) x (p-p1) 的符号：在 p1->p2 左侧为正、右侧为负。
    对水平向右的直线而言，图像坐标下方（y 更大）为正。
    """
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length == 0:
        raise ValueError("计数线两端点不能重合")
    return (dx * (p[1] - y1) - dy * (p[0] - x1)) / length


def segment_intersection(a: Point, b: Point, c: Point, d: Point) -> Optional[Tuple[float, float, float]]:
    """线段 ab 与线段 cd 求交。

    返回 (t, u, x, y)：交点 = a + t*(b-a) = c + u*(d-c)；平行或不相交返回 None。
    """
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    denom = rx * sy - ry * sx
    if abs(denom) < 1e-9:
        return None
    qpx, qpy = c[0] - a[0], c[1] - a[1]
    t = (qpx * sy - qpy * sx) / denom
    u = (qpx * ry - qpy * rx) / denom
    return t, u, a[0] + t * rx, a[1] + t * ry


def clip_point_to_segment(p: Point, a: Point, b: Point) -> Optional[Tuple[float, float]]:
    """若点 p 在 a-b 上的投影落在线段内，返回投影点，否则返回 None。"""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom == 0:
        return None
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / denom
    if t < 0 or t > 1:
        return None
    return ax + t * dx, ay + t * dy