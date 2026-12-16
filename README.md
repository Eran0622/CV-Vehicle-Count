# 车辆越线计数与流量统计系统

> 基于 [Ultralytics YOLO11](https://github.com/ultralytics/ultralytics) + ByteTrack 的目标检测与多目标跟踪能力，自行设计并实现的车辆越线计数应用（课程实验扩展项目）。

![运行效果](docs/images/preview.jpg)

## 功能特性

- **双向越线计数**：支持配置多条计数线，每辆车的锚点（检测框底边中点）越过计数线时按方向计数（驶近 / 驶离），并给出越线位置。
- **分车型统计**：按 COCO 车辆类别（小汽车 / 卡车 / 客车 / 摩托车 / 自行车）分别汇总。
- **计数防抖**：自研状态机（滞回带 deadband、冷却帧 cooldown、位移上限、轨迹最小年龄、线段投影）抑制抖动重复计数与 ID 跳变误计，并提供 11 个单元测试。
- **实时标注可视化**：HUD 统计面板、分车型配色检测框、计数线标签、越线 +1 动效、实时帧率。
- **多维统计产物**：`annotated.mp4`、`events.csv`（逐条越线事件）、`summary.json`、`report.html`（自包含报告）、流量时间分布图、车型分布图、车速估计分布图、越线事件截图拼图 `event_tiles.jpg`。
- **车速估计**：在计数线附近用像素/米标定比例估算车速（EMA 平滑）。
- **Gradio 交互界面**：上传视频、拖动滑块调整两条计数线位置与置信度阈值，直接查看标注视频与统计结果。
- **独立核验与基准**：`scripts/verify.py` 用独立检测通道（无跟踪器）生成过线参考集，计算精确率 / 召回率；`scripts/benchmark.py` 测 GPU / CPU 吞吐及参数敏感性。

## 与官方示例的区别

| 能力 | 官方 `yolo predict` / `yolo track` | 本项目 `vehicle_counter` |
| --- | --- | --- |
| 输出 | 画框的检测 / 跟踪视频 | 越线计数事件、分方向 / 分车型统计、统计图表与 HTML 报告 |
| 计数逻辑 | 无 | 自研多计数线状态机（滞回带 + 冷却帧 + 位移约束 + 轨迹年龄 + 线段投影） |
| 车型汇总 | 无 | 按 COCO 车辆类别分线、分方向汇总 |
| 测速 | 无 | 基于像素/米标定的车速估计（EMA 平滑） |
| 交互 | CLI | CLI + Gradio Web 界面（可调计数线 / 置信度） |
| 质量保障 | — | pytest 单元测试、独立检测通道核验、GPU/CPU 基准与参数扫描脚本 |

> `vendor/ultralytics` 为官方源码原样克隆，未做改动；所有扩展代码位于 `vehicle_counter/` 与 `scripts/`。

## 目录结构

```
CV-Vehicle-Count/
├── vehicle_counter/          # 扩展应用包
│   ├── config.py             # 配置数据类与 YAML 加载
│   ├── geometry.py           # 有符号距离、线段投影等几何工具
│   ├── counter.py            # ★ 越线计数状态机（核心自研模块）
│   ├── annotator.py          # 帧标注：检测框、计数线、HUD、越线动效
│   ├── pipeline.py           # 视频处理流水线（跟踪 → 计数 → 标注 → 统计）
│   ├── analytics.py          # matplotlib 图表与 HTML 报告
│   ├── gui.py                # Gradio 界面
│   └── cli.py                # 命令行入口
├── configs/default.yaml      # 默认配置（计数线、阈值、防抖参数）
├── scripts/
│   ├── setup_env.ps1         # Windows 一键环境配置
│   ├── verify.py             # 独立检测通道核验
│   ├── benchmark.py          # GPU/CPU 基准 + 参数扫描汇总
│   └── make_report.py        # 生成实验报告 docx
├── tests/test_counter.py     # 计数状态机单元测试（11 项）
├── data/sample_video.mp4     # 示例交通视频（1280×720, 30fps, 20s）
├── docs/                     # 实验报告与图片
└── outputs/
    ├── demo/                 # 主演示输出（annotated.mp4 / report.html / charts ...）
    ├── official/             # 官方 predict / track 基线结果
    ├── verify/               # 核验结果 verify.json、fp_fn.csv
    ├── benchmark/            # benchmark.json
    └── sweep/                # conf / imgsz 参数扫描
```

## 环境配置

实验环境：Windows 11 · Python 3.13 · PyTorch 2.7.1+cu118 · torchvision 0.22.1+cu118 · Ultralytics 8.4.240 · OpenCV 4.11.0 · Gradio 6.33.1 · NVIDIA GeForce RTX 3060 Laptop GPU（驱动 517.47）。

```powershell
# 1) 创建虚拟环境
python -m venv .venv
. .venv\Scripts\Activate.ps1

# 2) 安装 PyTorch（按显卡驱动选择 cu118 / 其他版本；无 GPU 可装 CPU 版）
pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu118

# 3) 获取 Ultralytics 官方源码并以可编辑模式安装（不自动重装依赖）
git clone https://github.com/ultralytics/ultralytics.git vendor/ultralytics
pip install --no-deps -e vendor/ultralytics

# 4) 安装依赖、GUI 与测试工具
pip install -r requirements.txt

# 5) 安装本项目
pip install --no-deps -e .

# 6) 冒烟测试
pytest tests -q
python -m vehicle_counter run --config configs/default.yaml --out outputs/demo
```

Windows 下也可直接运行 `scripts/setup_env.ps1`。模型权重 `data/yolo11n.pt` 首次运行会自动下载（或手动放到该路径）。

## 快速开始

```powershell
# 处理视频并输出全部结果
python -m vehicle_counter run --config configs/default.yaml --out outputs/demo

# 常用覆盖参数
python -m vehicle_counter run --source path/to/video.mp4 --conf 0.3 --imgsz 640 --device 0 --out outputs/my_run

# 启动 Gradio 交互界面（http://127.0.0.1:7860）
python -m vehicle_counter gui

# 独立检测通道核验
python scripts/verify.py --config configs/default.yaml --events outputs/demo/events.csv --out outputs/verify

# GPU / CPU 基准与参数扫描汇总
python scripts/benchmark.py --config configs/default.yaml --sweep outputs/sweep --out outputs/benchmark

# 单元测试
pytest tests -q
```

## 配置说明（`configs/default.yaml`）

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `model` / `source` / `device` | `data/yolo11n.pt` / `data/sample_video.mp4` / `"0"` | 权重、视频源、设备（`"0"` GPU，`"cpu"` CPU） |
| `conf` / `iou` / `imgsz` | 0.25 / 0.5 / 640 | 检测置信度、NMS IoU、推理尺寸 |
| `tracker` | `bytetrack.yaml` | Ultralytics 跟踪器配置 |
| `classes` | `[1,2,3,5,7]` | 参与计数的 COCO 类别（自行车/小汽车/摩托车/客车/卡车） |
| `anchor` | `bottom_center` | 车辆锚点：框底边中点（近似接地点）或框中心 |
| `deadband_px` | 5.0 | 滞回带宽度（px） |
| `cooldown_frames` | 15 | 同一轨迹在同一条线上的冷却帧数 |
| `max_step_px` | 120.0 | 单帧位移上限，超过视为 ID 跳变 |
| `min_track_frames` | 3 | 轨迹最小存活帧数 |
| `pixels_per_meter` | 65.0 | 计数线附近的像素/米标定，`null` 关闭测速 |
| `lines` | 2 条水平线 | 每项含 `name`、`p1`、`p2`、`labels`（`labels[0]` 为负侧→正侧方向，`labels[1]` 为反向） |

## 计数算法要点（`vehicle_counter/counter.py`）

1. **锚点**：取检测框底边中点 `((x1+x2)/2, y2)` 近似车辆接地点，比框中心更贴近“车辆过线”的物理含义。
2. **有符号距离 + 滞回带**：点到计数线的有符号垂距 `d`；仅当 `|d| > deadband_px` 才把轨迹“武装”到对应一侧，轨迹留在带内（压线、抖动）不改变状态。
3. **越线判定**：已武装在计数线一侧的轨迹，当它出现在另一侧且 `|d| > deadband_px`、单帧位移 `≤ max_step_px`、轨迹年龄 `≥ min_track_frames`、距上次越线 `≥ cooldown_frames` 时计一次数。
4. **交点投影**：把越线锚点垂直投影到计数线上，投影必须落在线段 `p1→p2` 内才计数（避免“延长线”上的无关车辆被计）。
5. **方向与车型**：按叉积符号变化判定方向（`labels[0]` / `labels[1]`），按跟踪框类别分车型累加。
6. **车速估计**：相邻帧锚点位移 × fps ÷ `pixels_per_meter` × 3.6 得 km/h，指数滑动平均平滑。
7. **轨迹清理**：失联超过 `max_age_frames` 帧的轨迹状态自动删除。

## 实验结果（示例视频，601 帧 / 20.03 s）

- **计数结果**：累计 27 辆；驶近 15、驶离 12；小汽车 22、卡车 5。左侧车道 15 辆全为驶近，右侧车道 12 辆全为驶离。
- **核验**（独立检测通道 `conf=0.10, imgsz=1280`，计数线 ±18px 邻域过线片段作参考）：TP=27、FP=0、FN=1，**Precision=1.000，Recall=0.964，F1=0.982**。唯一漏计是一只贴近画面右边缘、被截断的罐车（见 `outputs/verify/crop_488.jpg`）。
- **速度**：GPU 仅推理+跟踪 47.75 FPS（推理 9.55 ms/帧）；CPU 17.84 FPS（推理 49.03 ms/帧）；GPU 端到端（含标注绘制与 H.264 编码，601 帧耗时约 32–36 s）约 17–19 FPS，略低于 30 fps 原始帧率；关闭视频渲染的 `--no-video` 模式约 45 FPS。
- **参数敏感性**：`conf` 在 0.10–0.45 间计数恒为 27 辆；`imgsz=960` 时出现 1 辆车 ID 分裂导致的重复计数（29 辆），故默认保持 640。

详细实验数据、图表与讨论见 [docs/实验报告.docx](docs/实验报告.docx) 或 [docs/实验报告.md](docs/实验报告.md)。

## 局限性

- 锚点为框底边中点，仅适用于固定机位、车辆在画面中大致竖直行驶的场景；大角度斜穿时越线时刻会略有偏差。
- 车速为像素/米近似标定下的粗估计，受透视影响未做完整单应性校正。
- 被画面边缘严重截断的大型车辆可能低于检测阈值而漏计（本次核验中的唯一漏计即为此类）。
- 计数线需按视频场景在 `configs/default.yaml` 或 GUI 中手动设定。

## 致谢与许可

- 目标检测与多目标跟踪由 [Ultralytics](https://github.com/ultralytics/ultralytics)（AGPL-3.0）提供；示例视频来自开源交通计数示例仓库（`sample_video.mp4`），仅用于教学实验。
- 本项目扩展代码（`vehicle_counter/`、`scripts/`、`tests/`）同样遵循 AGPL-3.0。