"""独立检测通道核对脚本。

思路：不经过跟踪器与计数状态机，直接用 YOLO 检测（更低阈值 + 更高分辨率）
找出“锚点落在计数线邻域带内”的所有检测框，按时间连续性与横向位置聚合成
“过线片段（episode）”，作为近似真值，与 vehicle_counter 的越线事件做匹配，
统计 TP / FP / FN 与精确率、召回率。

用法：python scripts/verify.py --config configs/default.yaml --events outputs/demo/events.csv --out outputs/verify
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from vehicle_counter.config import CLASS_ORDER, Config, VEHICLE_CLASSES


def collect_band_hits(cfg: Config, conf: float, imgsz: int, band_half: float):
    from ultralytics import YOLO

    model = YOLO(cfg.model)
    names = {int(k): str(v) for k, v in model.names.items()}
    hits = {line.name: [] for line in cfg.lines}
    stream = model.predict(source=str(cfg.source), stream=True, conf=conf, imgsz=imgsz, device=cfg.device, classes=cfg.classes, verbose=False)
    for fi, r in enumerate(stream):
        if r.boxes is None or len(r.boxes) == 0:
            continue
        xyxy = r.boxes.xyxy.cpu().numpy()
        confs = r.boxes.conf.cpu().numpy()
        clss = r.boxes.cls.int().cpu().numpy()
        for b, c, k in zip(xyxy, confs, clss):
            ax = float(b[0] + b[2]) / 2.0
            ay = float(b[3])
            for line in cfg.lines:
                ly = (line.p1[1] + line.p2[1]) / 2.0
                x0, x1 = sorted([line.p1[0], line.p2[0]])
                if abs(ay - ly) <= band_half and x0 <= ax <= x1:
                    hits[line.name].append({"frame": fi, "x": ax, "y": ay, "cls": names.get(int(k), str(int(k))), "conf": float(c)})
    return hits


def group_episodes(hits, max_gap: int = 3, max_dx: float = 45.0):
    """把同一辆车的连续过线检测聚合为一个 episode。"""
    episodes = []
    # 同一帧内可能有多个检测（含同类重复框），按 x 排序保证同帧内先合并到已存在轨迹
    for h in sorted(hits, key=lambda d: (d["frame"], d["x"])):
        best = None
        for ep in episodes:
            if 0 <= h["frame"] - ep["last_frame"] <= max_gap and abs(h["x"] - ep["last_x"]) <= max_dx:
                if best is None or ep["last_frame"] > best["last_frame"]:
                    best = ep
        if best is None:
            episodes.append({"frames": [h["frame"]], "xs": [h["x"]], "ys": [h["y"]], "cls": h["cls"], "confs": [h["conf"]], "last_frame": h["frame"], "last_x": h["x"]})
        else:
            best["frames"].append(h["frame"])
            best["xs"].append(h["x"])
            best["ys"].append(h["y"])
            best["confs"].append(h["conf"])
            best["last_frame"] = h["frame"]
            best["last_x"] = h["x"]
    out = []
    for ep in episodes:
        n = len(ep["frames"])
        mid = n // 2
        out.append(
            {
                "frame": int(ep["frames"][mid]),
                "first_frame": int(ep["frames"][0]),
                "last_frame": int(ep["frames"][-1]),
                "n_hits": n,
                "x": float(np.mean(ep["xs"])),
                "y": float(np.mean(ep["ys"])),
                "cls": ep["cls"],
                "conf": float(np.max(ep["confs"])),
            }
        )
    return sorted(out, key=lambda e: e["frame"])


def load_events(path: Path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            r["frame"] = int(r["frame"])
            r["x"] = float(r["x"])
            r["track_id"] = int(r["track_id"])
            rows.append(r)
    return rows


def match(events, episodes, max_df: int = 30, max_dx: float = 90.0):
    used = set()
    pairs = []
    # 贪心：按时间差从小到大匹配
    cand = []
    for i, ev in enumerate(events):
        for j, ep in enumerate(episodes):
            df = abs(ev["frame"] - ep["frame"])
            dx = abs(ev["x"] - ep["x"])
            if df <= max_df and dx <= max_dx:
                cand.append((df, dx, i, j))
    cand.sort()
    matched_ev, matched_ep = set(), set()
    for df, dx, i, j in cand:
        if i in matched_ev or j in matched_ep:
            continue
        matched_ev.add(i)
        matched_ep.add(j)
        pairs.append((i, j))
    fp = [events[i] for i in range(len(events)) if i not in matched_ev]
    fn = [episodes[j] for j in range(len(episodes)) if j not in matched_ep]
    return pairs, fp, fn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/default.yaml")
    ap.add_argument("--events", default="outputs/demo/events.csv")
    ap.add_argument("--out", default="outputs/verify")
    ap.add_argument("--conf", type=float, default=0.10)
    ap.add_argument("--imgsz", type=int, default=1280)
    ap.add_argument("--band-half", type=float, default=18.0)
    ap.add_argument("--device", default=None)
    args = ap.parse_args()

    cfg = Config.from_yaml(args.config)
    if args.device is not None:
        cfg.device = args.device
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    hits = collect_band_hits(cfg, conf=args.conf, imgsz=args.imgsz, band_half=args.band_half)
    events = load_events(Path(args.events))

    report = {"params": {"ref_conf": args.conf, "ref_imgsz": args.imgsz, "band_half": args.band_half}, "lines": {}}
    all_tp = all_fp = all_fn = 0
    for line in cfg.lines:
        episodes = group_episodes(hits[line.name])
        evs = [e for e in events if e["line"] == line.name]
        pairs, fp, fn = match(evs, episodes)
        tp = len(pairs)
        all_tp += tp
        all_fp += len(fp)
        all_fn += len(fn)
        prec = tp / (tp + len(fp)) if tp + len(fp) else 0.0
        rec = tp / (tp + len(fn)) if tp + len(fn) else 0.0
        report["lines"][line.name] = {
            "events": len(evs),
            "ref_episodes": len(episodes),
            "episodes": episodes,
            "hits": len(hits[line.name]),
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
        }
        print(f"[{line.name}] events={len(evs)} ref_episodes={len(episodes)} tp={tp} fp={len(fp)} fn={len(fn)} P={prec:.3f} R={rec:.3f}")
    prec = all_tp / (all_tp + all_fp) if all_tp + all_fp else 0.0
    rec = all_tp / (all_tp + all_fn) if all_tp + all_fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    report.update({"tp": all_tp, "fp": all_fp, "fn": all_fn, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)})
    print(f"[ALL] tp={all_tp} fp={all_fp} fn={all_fn} P={prec:.3f} R={rec:.3f} F1={f1:.3f}")
    (out / "verify.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 导出明细便于人工复核
    with open(out / "fp_fn.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["type", "line", "frame", "x", "class", "info"])
        for lname, info in report["lines"].items():
            for e in info["fp"]:
                w.writerow(["FP", lname, e["frame"], round(e["x"], 1), e["class"], f"track#{e['track_id']}"])
            for e in info["fn"]:
                w.writerow(["FN", lname, e["frame"], round(e["x"], 1), e["cls"], f"hits={e['n_hits']} conf={e['conf']:.2f}"])


if __name__ == "__main__":
    main()