"""根据实验输出自动生成实验报告（Markdown + Word）。

用法：python scripts/make_report.py
数据来源：outputs/demo/summary.json、outputs/demo/events.csv、
          outputs/benchmark/benchmark.json、outputs/verify/verify.json
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
IMGS = DOCS / "images"
OUT = ROOT / "outputs"

REPO_URL = "https://github.com/Eran0622/CV-Vehicle-Count"
DATE_CN = "2026 年 12 月"


# ----------------------------------------------------------------------------- 数据
def load_data():
    sj = json.loads((OUT / "demo" / "summary.json").read_text(encoding="utf-8"))
    s, meta = sj["summary"], sj["meta"]
    ev = pd.read_csv(OUT / "demo" / "events.csv")
    bench = json.loads((OUT / "benchmark" / "benchmark.json").read_text(encoding="utf-8"))
    ver = json.loads((OUT / "verify" / "verify.json").read_text(encoding="utf-8"))
    return s, meta, ev, bench, ver


def code_lines():
    rows = []
    for p in sorted(list((ROOT / "vehicle_counter").glob("*.py")) + list((ROOT / "scripts").glob("*.py")) + list((ROOT / "tests").glob("*.py"))):
        rows.append((str(p.relative_to(ROOT)).replace("\\", "/"), len(p.read_text(encoding="utf-8").splitlines())))
    return rows


# ----------------------------------------------------------------------------- Word 辅助
NAVY = RGBColor(0x0B, 0x12, 0x20)
SLATE = RGBColor(0x33, 0x41, 0x55)
MUTED = RGBColor(0x64, 0x74, 0x8B)


def set_run_font(run, ascii_font="Times New Roman", east="宋体", size=None, bold=None, color=None, italic=None):
    run.font.name = ascii_font
    r = run._element
    rPr = r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), ascii_font)
    rFonts.set(qn("w:hAnsi"), ascii_font)
    rFonts.set(qn("w:eastAsia"), east)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color


def add_rich(p, text, size=10.5, color=SLATE, bold_default=False, east="宋体", ascii_font="Times New Roman"):
    """解析 **粗体** 行内标记。"""
    parts = text.split("**")
    for i, seg in enumerate(parts):
        if not seg:
            continue
        run = p.add_run(seg)
        set_run_font(run, ascii_font, east, size, bold=(bold_default or i % 2 == 1), color=NAVY if i % 2 == 1 else color)
    return p


def shade(el, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    el.append(shd)


def cell_border(cell, edge, sz=8, color="334155"):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    e = borders.find(qn(f"w:{edge}"))
    if e is None:
        e = OxmlElement(f"w:{edge}")
        borders.append(e)
    e.set(qn("w:val"), "single")
    e.set(qn("w:sz"), str(sz))
    e.set(qn("w:space"), "0")
    e.set(qn("w:color"), color)


def clear_table_borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "nil")
        borders.append(e)
    tblPr.append(borders)


def set_cell_margins(table, top=40, bottom=40, left=90, right=90):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{k}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    tblPr.append(mar)


def repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trPr.append(el)


def three_line_table(doc, headers, rows, widths=None, font_size=9.5, first_col_left=True, header_fill="F1F5F9", total_width_cm=16.0):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    clear_table_borders(table)
    set_cell_margins(table)
    if widths is None:
        widths = [1.0 / len(headers)] * len(headers)
    col_ws = [Cm(total_width_cm * w) for w in widths]
    # 固定列宽布局：tblW + tblLayout + tblGrid 三处同时设置，避免 Word 重新分配列宽
    tblPr = table._tbl.tblPr
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(int(sum(w.twips for w in col_ws))))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)
    for gc, w in zip(table._tbl.tblGrid.gridCol_lst, col_ws):
        gc.set(qn("w:w"), str(int(w.twips)))
    for r_idx in range(len(rows) + 1):
        row = table.rows[r_idx]
        for c_idx in range(len(headers)):
            cell = row.cells[c_idx]
            cell.width = col_ws[c_idx]
            cell.vertical_alignment = 1
            txt = headers[c_idx] if r_idx == 0 else str(rows[r_idx - 1][c_idx])
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if (c_idx == 0 and first_col_left) or r_idx == 0 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(1.5)
            p.paragraph_format.line_spacing = 1.1
            p.paragraph_format.keep_with_next = True  # 表格尽量不跨页、且与表题同页
            run = p.add_run(txt)
            set_run_font(run, "Times New Roman", "微软雅黑" if r_idx == 0 else "宋体", font_size, bold=(r_idx == 0), color=NAVY if r_idx == 0 else SLATE)
            if r_idx == 0:
                cell_border(cell, "top", sz=12)
                cell_border(cell, "bottom", sz=6)
                shade(cell._tc.get_or_add_tcPr(), header_fill)
            if r_idx == len(rows):
                cell_border(cell, "bottom", sz=12)
    repeat_header(table.rows[0])
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(2)
    sp.paragraph_format.line_spacing = 1.0
    return table


def add_caption(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run(text)
    set_run_font(run, "Times New Roman", "宋体", 9, color=MUTED)


def add_figure(doc, path, caption, width_cm=15.2):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    add_caption(doc, caption)


def add_code(doc, code):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.left_indent = Cm(0.2)
    pPr = p._p.get_or_add_pPr()
    shade(pPr, "F4F6F8")
    bdr = OxmlElement("w:pBdr")
    for edge in ("top", "bottom", "left", "right"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "4")
        e.set(qn("w:color"), "E2E8F0")
        bdr.append(e)
    pPr.append(bdr)
    lines = code.strip("\n").split("\n")
    for i, line in enumerate(lines):
        run = p.add_run(line)
        set_run_font(run, "Consolas", "Consolas", 8.5, color=RGBColor(0x1E, 0x29, 0x3B))
        if i < len(lines) - 1:
            run.add_break()
    return p


def H1(doc, text):
    p = doc.add_heading(level=1)
    p.paragraph_format.space_before = Pt(16)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, "Times New Roman", "微软雅黑", 15, bold=True, color=NAVY)
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    e = OxmlElement("w:bottom")
    e.set(qn("w:val"), "single")
    e.set(qn("w:sz"), "8")
    e.set(qn("w:space"), "3")
    e.set(qn("w:color"), "0B1220")
    bdr.append(e)
    pPr.append(bdr)
    return p


def H2(doc, text):
    p = doc.add_heading(level=2)
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    set_run_font(run, "Times New Roman", "微软雅黑", 12, bold=True, color=NAVY)
    return p


def para(doc, text, size=10.5, align=None, space_after=5, indent=True, color=SLATE):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = 1.45
    pf.space_before = Pt(0)
    pf.space_after = Pt(space_after)
    if indent:
        pf.first_line_indent = Pt(size * 2)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_rich(p, text, size=size, color=color)
    return p


def bullet(doc, text, size=10.5, level=0):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = 1.4
    pf.space_before = Pt(0)
    pf.space_after = Pt(2.5)
    pf.left_indent = Cm(0.75 + 0.55 * level)
    pf.first_line_indent = Cm(-0.45)
    marker = "• " if level == 0 else "– "
    run = p.add_run(marker)
    set_run_font(run, "Times New Roman", "宋体", size, color=NAVY)
    add_rich(p, text, size=size)
    return p


def add_footer_page_number(section, header_text):
    hp = section.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = hp.add_run(header_text)
    set_run_font(run, "Microsoft YaHei", "微软雅黑", 8, color=MUTED)
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = fp.add_run("— ")
    set_run_font(r1, "Times New Roman", "宋体", 9, color=MUTED)
    run = fp.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t")
    txt.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(txt)
    run._r.append(fld_end)
    set_run_font(run, "Times New Roman", "宋体", 9, color=MUTED)
    r2 = fp.add_run(" —")
    set_run_font(r2, "Times New Roman", "宋体", 9, color=MUTED)


def add_toc(doc):
    p = doc.add_paragraph()
    run = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = ' TOC \\o "1-2" \\h \\z \\u '
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t")
    txt.text = "（目录域：在 Word 中全选后按 F9，或右键“更新域”即可生成）"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(txt)
    run._r.append(fld_end)
    set_run_font(run, "Times New Roman", "宋体", 9, color=MUTED)


# ----------------------------------------------------------------------------- 构建正文内容
def build_docx(s, meta, ev, bench, ver, lines, out_path):
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.top_margin = sec.bottom_margin = Cm(2.3)
    sec.left_margin = sec.right_margin = Cm(2.4)
    add_footer_page_number(sec, "计算机视觉课程实验报告 · 基于 Ultralytics YOLO 的车辆越线计数与流量统计系统")

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    # ============ 封面 ============
    for _ in range(4):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("计算机视觉 · 课程实验报告")
    set_run_font(r, "Microsoft YaHei", "微软雅黑", 12, color=MUTED)
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing = 1.35
    r = p.add_run("基于 Ultralytics YOLO 的\n车辆越线计数与流量统计系统")
    set_run_font(r, "Microsoft YaHei", "微软雅黑", 24, bold=True, color=NAVY)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(10)
    r = p.add_run("—— 开源项目复现、功能扩展与实验分析")
    set_run_font(r, "Microsoft YaHei", "微软雅黑", 12, color=SLATE)
    for _ in range(6):
        doc.add_paragraph()
    info = [("课程名称", "计算机视觉"), ("专 业", "人工智能"), ("姓 名", ""), ("学 号", ""), ("指导教师", ""), ("完成日期", DATE_CN)]
    t = doc.add_table(rows=len(info), cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    clear_table_borders(t)
    for i, (k, v) in enumerate(info):
        c0, c1 = t.rows[i].cells
        c0.width, c1.width = Cm(3.2), Cm(6.8)
        p0 = c0.paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r0 = p0.add_run(k + "：")
        set_run_font(r0, "Times New Roman", "宋体", 11, color=SLATE)
        p1 = c1.paragraphs[0]
        r1 = p1.add_run(v if v else "　")
        set_run_font(r1, "Times New Roman", "宋体", 11, color=NAVY)
        for c in (c0, c1):
            c.paragraphs[0].paragraph_format.space_after = Pt(5)
        cell_border(c1, "bottom", sz=4, color="94A3B8")
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)

    # ============ 摘要 ============
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run("摘  要")
    set_run_font(r, "Microsoft YaHei", "微软雅黑", 14, bold=True, color=NAVY)
    para(
        doc,
        f"本实验以开源项目 Ultralytics YOLO（v8.4.240）为基础，完成阅读文档、环境配置与官方示例复现，并自主设计实现了一个具有实际功能的扩展应用——“车辆越线计数与流量统计系统”。系统复用 YOLO11 的检测能力与 ByteTrack 的多目标跟踪能力，自行实现了多计数线越线计数状态机（滞回带、冷却帧、位移约束、轨迹最小年龄、线段投影）、分方向分车型统计、车速估计、实时标注可视化、统计图表与 HTML 报告，并提供 Gradio 交互界面。在 1280×720、30 fps、20.03 s 的示例高速视频上，系统检出并计数 27 辆车（驶近 15、驶离 12；小汽车 22、卡车 5），以独立检测通道生成的过线参考集核验，精确率 100%、召回率 96.4%、F1 0.982；RTX 3060 Laptop GPU 上纯推理跟踪吞吐 47.75 FPS，端到端处理 {meta['fps_processing']} FPS（原始帧率的 {meta['fps_processing'] / 30:.2f} 倍）。实验还开展了置信度与输入尺寸敏感性分析、单元测试与误差归因，验证了扩展方案的有效性与工程可用性。",
        size=10,
    )
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    r = p.add_run("关键词：")
    set_run_font(r, "Microsoft YaHei", "微软雅黑", 10, bold=True, color=NAVY)
    r = p.add_run("计算机视觉；目标检测；多目标跟踪；YOLO11；ByteTrack；越线计数；车流量统计")
    set_run_font(r, "Times New Roman", "宋体", 10, color=SLATE)

    # ============ 目录 ============
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("目  录")
    set_run_font(r, "Microsoft YaHei", "微软雅黑", 14, bold=True, color=NAVY)
    add_toc(doc)
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)

    # ============ 1 实验概述 ============
    H1(doc, "1  实验概述")
    H2(doc, "1.1  实验目的")
    para(doc, "（1）在 GitHub 上选择一个计算机视觉开源项目，阅读文档并独立完成环境配置，成功运行官方示例；")
    para(doc, "（2）在此基础上理解项目的接口与数据流，自主设计并实现一个有实际功能的小型应用，完成对原开源项目的功能扩展而非仅运行示例；")
    para(doc, "（3）对扩展功能进行定量验证（准确性、性能、参数敏感性）与误差分析，整理代码、演示与实验报告。")
    H2(doc, "1.2  选题与开源项目")
    para(doc, "选定方向为目标检测，基础开源项目为 **Ultralytics YOLO**（https://github.com/ultralytics/ultralytics ），实验使用其 main 分支源码（版本号 8.4.240）与 YOLO11n 权重（yolo11n.pt，2.6 M 参数）。YOLO11 是 Ultralytics 推出的单阶段检测器，在 COCO 上以较小参数量取得较高的精度-速度平衡，其 Python API 提供 model.predict() 与 model.track()，后者可接入 ByteTrack 等跟踪器输出稳定的轨迹 ID，为“逐车辆计数”提供了基础。")
    para(doc, "扩展应用定位为“**车辆越线计数与流量统计系统**”：把逐帧检测/跟踪结果转化为交通调查中真正关心的业务指标——通过某条断面（计数线）的车辆数、方向构成、车型构成、时间分布与估计车速，并以视频、CSV、图表和网页报告的形式呈现。")
    H2(doc, "1.3  实验环境")
    three_line_table(
        doc,
        ["项目", "配置"],
        [
            ["硬件", "NVIDIA GeForce RTX 3060 Laptop GPU（6 GB，驱动 517.47）+ Intel Iris Xe"],
            ["操作系统", "Windows 11（PowerShell 7）"],
            ["Python", "3.13.16（虚拟环境 D:\\CV-Vehicle-Count\\.venv）"],
            ["深度学习框架", "PyTorch 2.7.1+cu118，torchvision 0.22.1+cu118"],
            ["开源项目", "Ultralytics 8.4.240（源码可编辑安装于 vendor/ultralytics）"],
            ["主要依赖", "OpenCV 4.11.0、NumPy 2.3.5、Pillow、Matplotlib、imageio-ffmpeg、Pandas、Gradio 6.33.1、pytest"],
        ],
        widths=[0.22, 0.78],
    )
    add_caption(doc, "表 1  实验环境")

    # ============ 2 开源项目运行 ============
    H1(doc, "2  开源项目运行与基线实验")
    H2(doc, "2.1  项目结构与关键接口")
    para(doc, "Ultralytics 仓库以 Python 包 ultralytics/ 为核心，包含 tasks（检测/分割/姿态/分类模型定义）、engine（训练/验证/预测引擎与模型基类）、trackers（ByteTrack、BoT-SORT 等跟踪器）、data（数据集与加载器）、utils（可视化、指标、NMS 等工具）以及 solutions（官方内置的计数等范式代码）。本实验只使用其公开的检测与跟踪接口，不修改其源码：")
    three_line_table(
        doc,
        ["接口 / 文件", "作用"],
        [
            ["YOLO('yolo11n.pt')", "加载模型权重，构建检测器"],
            ["model.track(source, stream=True, persist=True, tracker='bytetrack.yaml')", "逐帧流式推理并关联跟踪 ID，结果对象含 orig_img、boxes(.xyxy/.conf/.cls/.id) 与 speed"],
            ["ultralytics/trackers/bytetrack.yaml", "ByteTrack 跟踪器配置（高/低置信度阈值等）"],
            ["ultralytics/solutions/", "官方内置示例（含目标计数等），本实验未调用，计数逻辑全部自行实现"],
        ],
        widths=[0.46, 0.54],
    )
    add_caption(doc, "表 2  本实验用到的 Ultralytics 接口")

    H2(doc, "2.2  环境配置过程与问题处理")
    para(doc, "环境配置在 D 盘新建独立目录进行（不改动已有文件），过程中遇到并解决了以下问题：")
    bullet(doc, "**GPU 驱动与 CUDA 版本匹配**：显卡驱动为 517.47，仅支持 CUDA 11.x，因此选择官方提供的 torch 2.7.1+cu118 / torchvision 0.22.1+cu118 预编译轮子；torch.cuda.is_available() 返回 True，识别到 RTX 3060 Laptop GPU。")
    bullet(doc, "**依赖下载受限**：GitHub 下载带宽极低且大文件易中断，对 2.8 GB 的 torch 轮子采用分段并行、断点续传方式下载并做 SHA-256 校验；模型权重 yolo11n.pt 通过 ModelScope 镜像（Ultralytics/YOLO11）获取，经实际推理验证可用；Python 依赖改由国内镜像安装。")
    bullet(doc, "**包名遮蔽**：Ultralytics 源码目录名 ultralytics 与包名相同，在仓库上级目录运行时 import ultralytics 会命中同级目录而非可编辑安装的包，导致无法导入 YOLO。将其移动到 vendor/ultralytics 后重新 pip install --no-deps -e 解决。")
    bullet(doc, "**依赖版本约束**：源码 pyproject.toml 要求 numpy ≤ 2.3.5 且排除 opencv-python 4.13.0.90，按要求固定版本；Ultralytics 本体使用 --no-deps 安装以免其重装 CPU 版 torch。")
    para(doc, "完整环境配置步骤已固化为 scripts/setup_env.ps1，可一键复现。")

    H2(doc, "2.3  官方示例运行结果")
    para(doc, "使用官方 CLI 在示例视频（1280×720，30 fps，601 帧，20.03 s）上分别运行检测与跟踪示例，均正常输出带标注的视频：")
    three_line_table(
        doc,
        ["官方命令", "输出", "Ultralytics 报告的耗时（每帧）"],
        [
            ["yolo predict model=data/yolo11n.pt source=data/sample_video.mp4 device=0 conf=0.25 save=True", "outputs/official/predict_demo.mp4", "预处理 5.2 ms，推理 12.1 ms，后处理 1.6 ms"],
            ["yolo track  model=data/yolo11n.pt source=data/sample_video.mp4 device=0 conf=0.25 tracker=bytetrack.yaml save=True", "outputs/official/track_demo.mp4", "预处理 5.0 ms，推理 12.2 ms，后处理 1.6 ms"],
        ],
        widths=[0.48, 0.22, 0.30],
        font_size=8.5,
    )
    add_caption(doc, "表 3  官方 predict / track 示例基线")
    para(doc, "官方示例验证了环境与 GPU 推理链路可用，但其输出仅为画框/画轨迹的视频，不包含计数、方向、车型统计等功能，这正是本扩展应用的着力点。")

    # ============ 3 扩展应用设计 ============
    H1(doc, "3  扩展应用设计")
    H2(doc, "3.1  总体设计")
    para(doc, "扩展应用以独立包 vehicle_counter 的形式组织，与官方源码解耦，通过公开 API 调用 YOLO11 与 ByteTrack。整体数据流如下：")
    add_code(
        doc,
        "视频源 ──► YOLO11 检测(vehicle classes) ──► ByteTrack 轨迹ID ──► 车辆锚点提取\n"
        "      ──► 越线计数状态机(多计数线/方向/车型/车速) ──► 标注渲染(HUD/检测框/越线动效) ──► annotated.mp4\n"
        "                                                    ├──► events.csv / summary.json\n"
        "                                                    ├──► charts/*.png  ──► report.html\n"
        "                                                    └──► event_tiles.jpg（越线瞬间截图拼图）",
    )
    para(doc, "命令行入口为 python -m vehicle_counter run（参数由 configs/default.yaml 提供，可在命令行覆盖 source、conf、imgsz、device 等），另提供 python -m vehicle_counter gui 启动 Gradio 界面。所有配置项、阈值与计数线均由 YAML 描述，便于换场景复用。")

    H2(doc, "3.2  越线计数状态机（核心自研模块）")
    para(doc, "计数器以检测框底边中点（近似车辆接地点）作为锚点 P=(x, y)。对配置中的每条有向计数线 p1→p2（长度 L），定义锚点到直线的有符号垂距：")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("d(P) = [ (x₂−x₁)(y−y₁) − (y₂−y₁)(x−x₁) ] / L")
    set_run_font(r, "Cambria Math", "宋体", 11, color=NAVY)
    para(doc, "当 d 由负变正时记为 labels[0] 方向（如“驶近”），由正变负时记为 labels[1] 方向（如“驶离”）。为保证每次真实越线“只计一次、不漏计、不误计”，为每个轨迹维护逐线状态，并设置五条规则：")
    bullet(doc, "**滞回带（deadband）**：仅当 |d| > deadband_px（默认 5 px）才把轨迹“武装”到对应一侧；轨迹压在计数线上或检测框抖动（|d| 在带内）不会改变武装状态，也不会触发计数。")
    bullet(doc, "**外侧触发**：已武装在一侧的轨迹，只有当它到达另一侧且 |d| 仍大于滞回带宽度时才计一次数，即“从负侧冲出带外→计驶近”，可有效抑制阈值附近来回抖动。")
    bullet(doc, "**位移上限**：相邻帧锚点位移超过 max_step_px（默认 120 px）视为跟踪 ID 跳变，不计数。")
    bullet(doc, "**冷却帧与轨迹年龄**：同一轨迹在同一条线上 cooldown_frames（默认 15 帧）内至多计一次；轨迹出现满 min_track_frames（默认 3 帧）后才参与计数，过滤瞬时误检。")
    bullet(doc, "**线段投影**：将越线时刻的锚点垂直投影到计数线上，投影点必须落在线段 p1→p2 内才计数，避免计数线“延长线”上的无关车辆被计入（多车道分别设线时尤为重要）。")
    add_code(
        doc,
        "对每个跟踪目标 (track_id, cls, conf, anchor) 在每帧执行:\n"
        "  d_now ← signed_distance(line.p1, line.p2, anchor);  disp ← |anchor − last_anchor|\n"
        "  if armed_side ≠ 0 and armed_side·d_now < 0 and |d_now| > deadband\n"
        "     and frames+1 ≥ min_track_frames and frame − last_cross ≥ cooldown\n"
        "     and disp ≤ max_step_px:\n"
        "        proj ← 投影(anchor, line); if proj 在线段内: emit Event(方向 = labels[0] if d_now>0 else labels[1])\n"
        "  if |d_now| > deadband: armed_side ← sign(d_now)\n"
        "  last_anchor ← anchor; frames ← frames + 1",
    )
    para(doc, "此外，当配置了 pixels_per_meter（计数线附近的像素/米标定比例）时，用相邻帧锚点位移按 v = Δs·fps / ppm × 3.6 估算车速，并以指数滑动平均平滑后记录在越线事件上。状态机不依赖任何深度学习库，可用纯几何轨迹做单元测试（tests/test_counter.py 共 11 项，覆盖双向越线、线段外不计数、滞回带抖动、冷却帧抑制往返抖动、冷却后反向再计、ID 跳变剔除、最小轨迹年龄、测速与统计、多线独立计数、过期轨迹清理）。")

    H2(doc, "3.3  标注可视化")
    figure = IMGS / "preview.jpg"
    add_figure(doc, figure, "图 1  标注效果（第 300 帧）：左上 HUD 统计、分车型配色检测框与轨迹 ID、双计数线及方向计数、越线“+1”动效")
    para(doc, "标注层在原生帧上用 OpenCV 绘制抗锯齿的计数线、检测框与锚点，再用 Pillow 以微软雅黑字体绘制半透明信息面板（HUD）、方向计数标签、越线闪光与右下角设备/帧率状态条。HUD 给出累计通过数、各方向数、车型分布，计数线上方的小标签实时显示各线分方向计数；每当有车辆计次，越线点处出现扩散圆环与“+1 方向”提示。框顶部以类别色圆角标签显示“类别 #轨迹ID”，不同车型使用统一配色（小汽车青、卡车琥珀、客车红、摩托车紫、自行车绿）。")

    H2(doc, "3.4  统计分析与报告")
    para(doc, "处理完成后自动产出：events.csv（逐条越线事件：帧号、时间、计数线、方向、轨迹 ID、车型、置信度、越线点坐标、估计车速）；summary.json（总量及按线/方向/车型的分组汇总与运行元信息）；charts/ 下三张图（分方向每秒流量柱状图+累计曲线、车型分布条形图、车速估计直方图）；event_tiles.jpg（把每次越线瞬间的车辆截图按时间顺序拼成核对表，便于人工复核）；report.html（自包含网页报告，图片以 base64 内嵌，含指标卡、图表、事件明细表与参数表）。")
    H2(doc, "3.5  交互界面")
    para(doc, "vehicle_counter.gui 基于 Gradio 实现：左侧上传视频并用滑块设置左右两条计数线的 y 坐标与置信度阈值，点击“开始计数”后右侧显示带标注的结果视频、统计摘要以及可下载的 HTML 报告与 CSV 明细。界面处理函数与命令行共用同一套流水线，已通过本地启动（HTTP 200）与函数级冒烟测试。")
    H2(doc, "3.6  代码结构与模块划分")
    vc = sum(n for f, n in lines if f.startswith("vehicle_counter/"))
    sc = sum(n for f, n in lines if f.startswith("scripts/"))
    ts = sum(n for f, n in lines if f.startswith("tests/"))
    duty = {
        "vehicle_counter/config.py": "配置数据类、YAML 加载、车辆类别表",
        "vehicle_counter/geometry.py": "有符号垂距、线段求交、点在线段上的投影",
        "vehicle_counter/counter.py": "越线计数状态机、事件与汇总（核心自研）",
        "vehicle_counter/annotator.py": "检测框/计数线/HUD/越线动效绘制",
        "vehicle_counter/pipeline.py": "视频处理流水线、输出视频/CSV/JSON/拼图/报告",
        "vehicle_counter/analytics.py": "Matplotlib 图表与 HTML 报告生成",
        "vehicle_counter/gui.py": "Gradio 交互界面",
        "vehicle_counter/cli.py": "命令行入口",
    }
    rows = [[f, str(n), duty.get(f, "—")] for f, n in lines if f in duty]
    rows.append(["scripts/verify.py", str(dict(lines)["scripts/verify.py"]), "独立检测通道核验（近似真值对照）"])
    rows.append(["scripts/benchmark.py", str(dict(lines)["scripts/benchmark.py"]), "GPU/CPU 吞吐基准与参数扫描汇总"])
    rows.append(["scripts/make_report.py", str(dict(lines)["scripts/make_report.py"]), "自动生成本实验报告"])
    rows.append(["tests/test_counter.py", str(dict(lines)["tests/test_counter.py"]), "计数状态机单元测试（11 项）"])
    rows.append(["合计", str(vc + sc + ts), "其中应用包 %d 行、脚本 %d 行、测试 %d 行" % (vc, sc, ts)])
    three_line_table(doc, ["文件", "行数", "职责"], rows, widths=[0.30, 0.08, 0.62], font_size=8.5)
    add_caption(doc, "表 4  扩展应用代码结构")

    # ============ 4 实验与结果分析 ============
    H1(doc, "4  实验与结果分析")
    H2(doc, "4.1  实验设置")
    para(doc, f"实验视频为固定机位拍摄的双向高速公路视频（1280×720，30 fps，601 帧，时长 20.03 s；数据来源为开源交通计数示例仓库），左、右两幅车行道分别设置一条水平计数线（y = 560，左侧 x∈[60, 595]、右侧 x∈[700, 1140]），左侧车辆朝向镜头行驶（驶近），右侧车辆远离镜头行驶（驶离）。默认配置为 YOLO11n、conf=0.25、iou=0.5、imgsz=640、ByteTrack、anchor=bottom_center、deadband_px=5、cooldown_frames=15、max_step_px=120、min_track_frames=3、pixels_per_meter=65。")
    H2(doc, "4.2  计数结果")
    bl = s["by_line"]
    lname, rname = list(bl.keys())[0], list(bl.keys())[1]
    rows = []
    for key, zh in (("car", "小汽车"), ("truck", "卡车"), ("bus", "客车"), ("motorcycle", "摩托车"), ("bicycle", "自行车")):
        lv = bl[lname]["by_class"].get(key, 0)
        rv = bl[rname]["by_class"].get(key, 0)
        rows.append([zh, lv + rv, lv, rv])
    rows.append(["合计", s["total"], bl[lname]["total"], bl[rname]["total"]])
    three_line_table(doc, ["车型", "全网合计（辆）", f"{lname}（驶近 {bl[lname]['by_direction'].get('驶近', 0)}）", f"{rname}（驶离 {bl[rname]['by_direction'].get('驶离', 0)}）"], rows, widths=[0.24, 0.22, 0.27, 0.27])
    add_caption(doc, "表 5  分车型、分车道计数结果")
    para(doc, f"20.03 s 内共计数 **{s['total']} 辆**：驶近 {s['by_direction'].get('驶近', 0)} 辆、驶离 {s['by_direction'].get('驶离', 0)} 辆；小汽车 {s['by_class'].get('car', 0)} 辆、卡车 {s['by_class'].get('truck', 0)} 辆。左车道 15 辆全部为驶近方向、右车道 12 辆全部为驶离方向，方向判定与道路实际行驶方向完全一致，说明两条计数线的方向标签配置正确。流量折合每分钟约 {s['total'] / meta['duration'] * 60:.0f} 辆。")
    add_figure(doc, IMGS / "timeline.png", "图 2  车流量时间分布（每秒分方向柱状图）与累计曲线", 15.0)
    add_figure(doc, IMGS / "classes.png", "图 3  车型分布", 10.5)
    para(doc, f"时间分布上，0–2 s 流量较低（仅 2 辆），2–13 s 是车流主体，9–13 s 达到峰值（每秒 3 辆），最后 2 s 逐渐回落；累计曲线在 19 s 后保持在 27 辆不变。车型构成以小汽车为主（{s['by_class'].get('car', 0) / s['total'] * 100:.0f}%），卡车 {s['by_class'].get('truck', 0)} 辆（{s['by_class'].get('truck', 0) / s['total'] * 100:.0f}%）。")
    smin, smax, smean = ev["speed_kmh"].min(), ev["speed_kmh"].max(), ev["speed_kmh"].mean()
    add_figure(doc, IMGS / "speed.png", "图 4  基于像素/米标定的车速估计分布", 10.5)
    para(doc, f"以计数线附近约 65 px/m 的标定比例估计，27 辆车的平均估计车速为 {smean:.1f} km/h（最小 {smin:.1f}、最大 {smax:.1f} km/h），处于高速公路车流合理范围；该值仅作透视未校正的粗略估计，用于展示扩展功能的完整性，不作为测速精度的依据。")
    add_figure(doc, IMGS / "event_tiles.jpg", "图 5  越线事件截图核对表（每格对应一次计数，共 27 格）", 16.0)
    para(doc, "图 5 将 27 次计数对应的越线瞬间车辆截图按时间顺序排列，可直接目视核对：27 格均为真实车辆（小汽车、厢式货车、平板卡车、罐车等），未出现重影子或把同一辆车重复剪成两格的情况，直观支持“无多计”的判断。")

    H2(doc, "4.3  准确性核验")
    para(doc, "由于缺少带标注的真值，本实验设计了一个独立于跟踪器和计数状态机的参照方法（scripts/verify.py）：直接用 YOLO11 以更低阈值（conf=0.10）和更高分辨率（imgsz=1280）逐帧检测，收集锚点落在计数线 ±18 px 邻域带内且横向位于线段范围内的检测框，再按“帧间隔 ≤ 3 且横向位置差 ≤ 45 px”聚合成“过线片段（episode）”，每个 episode 视为一次真实过线；最后按“帧差 ≤ 30 且横向距离 ≤ 90 px”做贪心匹配，与计数事件比对，得到 TP / FP / FN。")
    vlines = ver["lines"]
    rows = []
    for ln in (lname, rname):
        info = vlines[ln]
        prec = info["precision"]
        rec = info["recall"]
        rows.append([ln, info["events"], info["ref_episodes"], info["tp"], len(info["fp"]), len(info["fn"]), f"{prec:.3f}", f"{rec:.3f}"])
    rows.append(["合计", sum(vlines[ln]["events"] for ln in vlines), sum(vlines[ln]["ref_episodes"] for ln in vlines), ver["tp"], ver["fp"], ver["fn"], f"{ver['precision']:.3f}", f"{ver['recall']:.3f}"])
    three_line_table(doc, ["计数线", "系统计数", "参考片段", "TP", "FP", "FN", "精确率", "召回率"], rows, widths=[0.16, 0.12, 0.12, 0.08, 0.08, 0.08, 0.18, 0.18], font_size=9)
    add_caption(doc, "表 6  与独立检测通道参考集的比对结果")
    para(doc, f"结果表明：系统计数结果与独立参考集高度一致，**精确率 100%（27/27 均为真实过线车辆，无重复计数），召回率 96.4%（27/28），F1 = {ver['f1']:.3f}**；左侧车道 15/15 完全一致，右侧车道 12/13。唯一漏计（FN）出现在右侧车道第 490 帧、x≈1114 px 处，参考通道连续 6 帧检出该目标但置信度仅 0.24：")
    add_figure(doc, IMGS / "fn_tanker.jpg", "图 6  唯一漏计目标：贴近画面右边缘、被严重截断的罐车（第 492 帧局部放大）", 8.0)
    para(doc, "对照原帧可见，该目标是一辆行驶在最右侧、车身大半已移出画面右边界的大型罐车。被截断的目标与“半截车身+护栏边缘”的形态使默认设置（conf=0.25、imgsz=640）下检测器未能稳定给出检测框，轨迹无法建立，从而漏计。这一漏计源于画面边界截断这一数据固有难点，而非计数状态机逻辑错误，属于可解释、可接受的误差。参考通道以更低阈值和高分辨率检出它，同时也会更易引入重复框，因此仅用作近似真值，用于衡量计数系统与“更敏感检测”之间的一致性。")

    H2(doc, "4.4  性能基准")
    sp_gpu, sp_cpu = bench["speeds"]["0"], bench["speeds"]["cpu"]
    three_line_table(
        doc,
        ["测试项", "设备", "处理帧数", "总耗时 (s)", "吞吐 (FPS)", "预处理/推理/后处理 (ms)"],
        [
            ["仅推理+跟踪（流式，不绘制/不编码）", "RTX 3060 Laptop (CUDA)", sp_gpu["frames"], sp_gpu["wall_s"], sp_gpu["fps"], f"{sp_gpu['preprocess_ms']} / {sp_gpu['inference_ms']} / {sp_gpu['postprocess_ms']}"],
            ["仅推理+跟踪（流式，不绘制/不编码）", "CPU", sp_cpu["frames"], sp_cpu["wall_s"], sp_cpu["fps"], f"{sp_cpu['preprocess_ms']} / {sp_cpu['inference_ms']} / {sp_cpu['postprocess_ms']}"],
            ["标注绘制（单帧）", "CPU", 30, "—", "—", f"标注 {bench['annotator']['annotator_ms_per_frame']} ms/帧"],
            ["端到端流水线（推理+跟踪+标注+编码）", "RTX 3060 Laptop (CUDA)", meta["frames"], meta["wall_time_s"], meta["fps_processing"], f"{meta['timing_ms']['preprocess']:.1f} / {meta['timing_ms']['inference']:.1f} / {meta['timing_ms']['postprocess']:.1f}"],
        ],
        widths=[0.34, 0.17, 0.09, 0.10, 0.10, 0.20],
        font_size=8.5,
    )
    add_caption(doc, "表 7  GPU / CPU 性能测试结果")
    para(doc, f"在 RTX 3060 Laptop GPU 上，仅推理+跟踪的流式吞吐为 {sp_gpu['fps']} FPS（耗时 {sp_gpu['wall_s']} s / 601 帧），是 CPU（{sp_cpu['fps']} FPS，推理 {sp_cpu['inference_ms']} ms/帧）的 {sp_gpu['fps'] / sp_cpu['fps']:.1f} 倍；端到端处理 601 帧共耗时 {meta['wall_time_s']} s，平均 {meta['fps_processing']} FPS，为视频原始帧率（30 fps）的 {meta['fps_processing'] / 30:.2f} 倍。端到端速度低于纯推理吞吐的主要原因是可视化开销：每帧标注绘制约 {bench['annotator']['annotator_ms_per_frame']} ms（OpenCV 几何绘制 + Pillow 中文文字渲染与整帧透明合成），占比超过一半；如需更高吞吐，可用 --no-video 关闭视频渲染（仅输出统计，实测约 45 FPS，超过原始帧率）。")

    H2(doc, "4.5  参数敏感性分析")
    rows = []
    for row in bench["sweep"]:
        if row["group"] == "conf":
            rows.append(["置信度 conf", f"{row['value']:.2f}", row["total"], f"驶近 {row['by_direction'].get('驶近', 0)} / 驶离 {row['by_direction'].get('驶离', 0)}", f"小汽车 {row['by_class'].get('car', 0)} / 卡车 {row['by_class'].get('truck', 0)}"])
    for row in bench["sweep"]:
        if row["group"] == "imgsz":
            rows.append(["推理尺寸 imgsz", f"{int(row['value'])}", row["total"], f"驶近 {row['by_direction'].get('驶近', 0)} / 驶离 {row['by_direction'].get('驶离', 0)}", f"小汽车 {row['by_class'].get('car', 0)} / 卡车 {row['by_class'].get('truck', 0)}"])
    three_line_table(doc, ["扫描参数", "取值", "总计数（辆）", "方向分布", "车型分布"], rows, widths=[0.20, 0.10, 0.15, 0.25, 0.30], font_size=9)
    add_caption(doc, "表 8  置信度阈值与输入尺寸敏感性（未列出的参数保持默认；imgsz 扫描时 conf=0.25）")
    para(doc, "（1）**conf 敏感性**：conf 在 0.10–0.45 的宽范围内，总计数稳定为 27 辆，方向与车型分布也完全不变。这说明对本视频而言，车辆在计数线附近尺寸较大、置信度较高，计数状态机对阈值不敏感，同时阈值放宽（0.10）也没有引入额外的误计，稳健性来自“跟踪 + 防抖规则”而不仅是阈值本身。")
    para(doc, "（2）**imgsz 敏感性**：imgsz=480 时总计数仍为 27 辆，但车型分类出现出入（小汽车 24、卡车 3），低分辨率下远处卡车的类别置信度下降，被错分为小汽车；imgsz=960 时总计数变为 29 辆（驶离方向多 2 辆），核对事件表发现多出的 2 次计数来自第 257–260 帧右车道同一辆卡车：高分辨率下同一目标出现多个相互重叠的候选框，ByteTrack 为其分配了 3 个轨迹 ID（#128、#139、#146），各自过线一次，造成重复计数。这提示在提升输入分辨率以改善小目标检出的同时，需要配合更严格的 NMS/框去重或按重叠度合并轨迹，才能避免重复计数。综合考虑，默认保持 imgsz=640、conf=0.25。")

    H2(doc, "4.6  单元测试")
    para(doc, "pytest 共运行 tests/test_counter.py 中 11 项测试，全部通过（0.1 s 内完成，无需 GPU 与模型），覆盖：向下越线单次计数与方向（驶近）、向上越线方向（驶离）、线段外不计数、滞回带内抖动仅计一次、越线后振荡被冷却帧抑制、冷却期后反向越线再计数、单帧跳变被剔除、最小轨迹年龄过滤、车速估计（10 px/帧、10 fps、10 px/m 时期望 36 km/h）与分车型汇总、双计数线独立计数、长时间失联轨迹状态清理。")

    # ============ 5 问题与讨论 ============
    H1(doc, "5  问题与讨论")
    H2(doc, "5.1  实验过程中的主要问题与解决")
    bullet(doc, "**环境层面**：CUDA 版本与老驱动不匹配、大文件下载中断、源码目录与包同名遮蔽、依赖版本上限约束，均在前文逐一给出解决方案并固化为一键脚本。")
    bullet(doc, "**算法层面**：最初仅用“前后帧符号变化”判定越线，单元测试推演时发现压线抖动（如锚点在计数线两侧 ±3 px 来回）会同向反复计数；改为“先武装、再冲出滞回带才计次”后解决，并补充了冷却帧、位移上限等防抖规则。")
    bullet(doc, "**效率层面**：初版对整帧做 Pillow 透明合成与 OpenCV 绘制，单帧标注约 20 ms，端到端仅约 15 FPS；对标注流程做了定位分析（几何绘制、字体渲染、整帧 RGBA 转换各占一部分），确认其主要受 Python 层绘制开销限制，在保留中文 HUD 与动效的前提下通过精简绘制层级使端到端达到 16–19 FPS，并提供 --no-video 模式用于纯统计的高吞吐场景（约 45 FPS）。")
    H2(doc, "5.2  局限性")
    bullet(doc, "锚点取检测框底边中点，适用于固定机位、车辆大致沿画面纵向行驶的场景；斜向大角度穿越时越线时刻会有偏差。")
    bullet(doc, "车速估计只使用计数线附近的单一像素/米比例，没有做完整单应性校正，仅可作粗略参考。")
    bullet(doc, "画面边缘被严重截断的大尺寸车辆可能低于检测阈值而漏计（本次核验的唯一漏计即此类情况）。")
    bullet(doc, "计数线需按场景在配置或 GUI 中手动设定，尚未支持自动检测车道/建议计数线位置。")
    H2(doc, "5.3  改进方向")
    bullet(doc, "接入 homography / 标定物实现真实车速与车头时距测量；增加排队长度、车型-车道分布、高峰小时系数等交通指标。")
    bullet(doc, "探索多目标跟踪后的跨线去重（同一车辆经过多条线时统一车辆 ID），以及重叠框/轨迹合并以支持更高分辨率推理。")
    bullet(doc, "将流水线改造为多进程（推理与渲染解耦）或半精度 TensorRT 部署，进一步提升端到端吞吐。")

    # ============ 6 结论 ============
    H1(doc, "6  结论")
    para(doc, f"本实验完成了 Ultralytics YOLO 开源项目的环境配置、文档阅读与官方示例运行，并在其检测与跟踪接口之上自行设计实现了车辆越线计数与流量统计系统。系统以 1 200 余行结构清晰的 Python 代码实现计数状态机、标注、统计报告、交互界面与验证基准，通过 11 项单元测试与独立检测通道核验（P=1.000、R=0.964、F1=0.982），在 RTX 3060 Laptop 上以 {meta['fps_processing']} FPS 的端到端速度完成 20 s 高速视频的处理并输出 27 辆的计数结果、分方向分车型统计、图表与网页报告。实验表明，基于成熟开源项目进行二次开发，重点在业务逻辑设计、防抖规则、可视化与定量验证上做增量创新，可以在有限时间内做出功能完整、结果可信的计算机视觉应用。")

    # ============ 参考文献 ============
    H1(doc, "参考文献")
    refs = [
        "[1] Ultralytics. Ultralytics YOLO repository (v8.4.240) [EB/OL]. https://github.com/ultralytics/ultralytics.",
        "[2] Ultralytics Docs. Model prediction / Track mode / Object counting [EB/OL]. https://docs.ultralytics.com.",
        "[3] Zhang Y, Sun P, Jiang Y, et al. ByteTrack: Multi-Object Tracking by Associating Every Detection Box [C]. ECCV, 2022.",
        "[4] Lin T Y, Maire M, Belongie S, et al. Microsoft COCO: Common Objects in Context [C]. ECCV, 2014.",
        "[5] Bradski G. The OpenCV Library [J]. Dr. Dobb's Journal of Software Tools, 2000.",
        "[6] Gradio. Gradio documentation [EB/OL]. https://www.gradio.app/docs.",
    ]
    for ref in refs:
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing = 1.35
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.left_indent = Cm(0.75)
        p.paragraph_format.first_line_indent = Cm(-0.75)
        r = p.add_run(ref)
        set_run_font(r, "Times New Roman", "宋体", 9.5, color=SLATE)

    # ============ 附录 ============
    H1(doc, "附录 A  运行命令与提交物清单")
    add_code(
        doc,
        ". .venv\\Scripts\\Activate.ps1\n"
        "python -m vehicle_counter run --config configs/default.yaml --out outputs/demo   # 主演示\n"
        "python -m vehicle_counter gui                                                   # 交互界面\n"
        "python scripts\\verify.py     --events outputs\\demo\\events.csv --out outputs\\verify\n"
        "python scripts\\benchmark.py  --sweep outputs\\sweep --out outputs\\benchmark\n"
        "pytest tests -q                                                                 # 11 passed",
    )
    three_line_table(
        doc,
        ["提交物", "位置"],
        [
            ["GitHub 仓库", REPO_URL],
            ["扩展代码", "vehicle_counter/、scripts/、tests/、configs/（README.md 说明安装与使用）"],
            ["运行演示", "outputs/demo/annotated.mp4（标注视频）、outputs/demo/report.html（网页报告）、outputs/demo/event_tiles.jpg"],
            ["实验结果数据", "outputs/demo/events.csv、summary.json、charts/；outputs/verify/；outputs/benchmark/；outputs/sweep/"],
            ["实验报告", "docs/实验报告.docx、docs/实验报告.md"],
        ],
        widths=[0.20, 0.80],
        font_size=9,
    )
    add_caption(doc, "表 A-1  提交物清单")

    doc.save(str(out_path))
    return out_path


# ----------------------------------------------------------------------------- Markdown 版本
def build_md(s, meta, ev, bench, ver, lines, out_path):
    bl = s["by_line"]
    lname, rname = list(bl.keys())[0], list(bl.keys())[1]
    sp_gpu, sp_cpu = bench["speeds"]["0"], bench["speeds"]["cpu"]
    vlines = ver["lines"]
    smin, smax, smean = ev["speed_kmh"].min(), ev["speed_kmh"].max(), ev["speed_kmh"].mean()

    def table(headers, rows):
        out = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
        out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
        return "\n".join(out)

    cls_rows = []
    for key, zh in (("car", "小汽车"), ("truck", "卡车"), ("bus", "客车"), ("motorcycle", "摩托车"), ("bicycle", "自行车")):
        cls_rows.append([zh, bl[lname]["by_class"].get(key, 0) + bl[rname]["by_class"].get(key, 0), bl[lname]["by_class"].get(key, 0), bl[rname]["by_class"].get(key, 0)])
    cls_rows.append(["合计", s["total"], bl[lname]["total"], bl[rname]["total"]])
    sweep_rows = []
    for row in bench["sweep"]:
        sweep_rows.append([("conf" if row["group"] == "conf" else "imgsz"), f"{row['value']:.2f}" if row["group"] == "conf" else f"{int(row['value'])}", row["total"], f"驶近 {row['by_direction'].get('驶近', 0)} / 驶离 {row['by_direction'].get('驶离', 0)}", f"小汽车 {row['by_class'].get('car', 0)} / 卡车 {row['by_class'].get('truck', 0)}"])
    ver_rows = []
    for ln in (lname, rname):
        info = vlines[ln]
        ver_rows.append([ln, info["events"], info["ref_episodes"], info["tp"], len(info["fp"]), len(info["fn"]), f"{info['precision']:.3f}", f"{info['recall']:.3f}"])
    ver_rows.append(["合计", sum(vlines[ln]["events"] for ln in vlines), sum(vlines[ln]["ref_episodes"] for ln in vlines), ver["tp"], ver["fp"], ver["fn"], f"{ver['precision']:.3f}", f"{ver['recall']:.3f}"])

    md = f"""# 基于 Ultralytics YOLO 的车辆越线计数与流量统计系统

**计算机视觉 · 课程实验报告** · {DATE_CN}

## 摘要

本实验以开源项目 Ultralytics YOLO（v8.4.240）为基础，完成阅读文档、环境配置与官方示例复现，并自主设计实现了一个具有实际功能的扩展应用——“车辆越线计数与流量统计系统”。系统复用 YOLO11 的检测能力与 ByteTrack 的多目标跟踪能力，自行实现了多计数线越线计数状态机（滞回带、冷却帧、位移约束、轨迹最小年龄、线段投影）、分方向分车型统计、车速估计、实时标注可视化、统计图表与 HTML 报告，并提供 Gradio 交互界面。在 1280×720、30 fps、20.03 s 的示例高速视频上，系统检出并计数 {s['total']} 辆车（驶近 {s['by_direction'].get('驶近', 0)}、驶离 {s['by_direction'].get('驶离', 0)}；小汽车 {s['by_class'].get('car', 0)}、卡车 {s['by_class'].get('truck', 0)}），以独立检测通道生成的过线参考集核验，精确率 100%、召回率 96.4%、F1 {ver['f1']:.3f}；RTX 3060 Laptop GPU 上纯推理跟踪吞吐 {sp_gpu['fps']} FPS，端到端处理 {meta['fps_processing']} FPS（原始帧率的 {meta['fps_processing'] / 30:.2f} 倍）。

**关键词**：计算机视觉；目标检测；多目标跟踪；YOLO11；ByteTrack；越线计数；车流量统计

## 1 实验概述

### 1.1 实验目的

1. 在 GitHub 上选择一个计算机视觉开源项目，阅读文档并独立完成环境配置，成功运行官方示例；
2. 在理解接口与数据流的基础上，自主设计并实现一个有实际功能的小型应用，对原项目做功能扩展而非仅运行示例；
3. 对扩展功能进行定量验证（准确性、性能、参数敏感性）与误差分析，整理代码、演示与实验报告。

### 1.2 选题与开源项目

- 方向：目标检测；基础项目：Ultralytics YOLO（https://github.com/ultralytics/ultralytics ），源码版本 8.4.240，权重 YOLO11n（yolo11n.pt，2.6 M 参数）。
- 扩展应用：**车辆越线计数与流量统计系统**——把逐帧检测/跟踪结果转化为通过某断面的车辆数、方向构成、车型构成、时间分布与估计车速，并以标注视频、CSV、图表和网页报告呈现。

### 1.3 实验环境

{table(["项目", "配置"], [
    ["硬件", "NVIDIA GeForce RTX 3060 Laptop GPU（6 GB，驱动 517.47）+ Intel Iris Xe"],
    ["操作系统", "Windows 11（PowerShell 7）"],
    ["Python", "3.13.16（虚拟环境 D:/CV-Vehicle-Count/.venv）"],
    ["深度学习框架", "PyTorch 2.7.1+cu118，torchvision 0.22.1+cu118"],
    ["开源项目", "Ultralytics 8.4.240（源码可编辑安装于 vendor/ultralytics）"],
    ["主要依赖", "OpenCV 4.11.0、NumPy 2.3.5、Pillow、Matplotlib、imageio-ffmpeg、Pandas、Gradio 6.33.1、pytest"],
])}

## 2 开源项目运行与基线实验

### 2.1 项目结构与关键接口

Ultralytics 仓库以 `ultralytics/` 包为核心，包含 tasks、engine、trackers、data、utils、solutions 等模块。本实验只使用其公开的检测与跟踪接口，不修改其源码：

{table(["接口 / 文件", "作用"], [
    ["YOLO('yolo11n.pt')", "加载模型权重，构建检测器"],
    ["model.track(source, stream=True, persist=True, tracker='bytetrack.yaml')", "逐帧流式推理并关联跟踪 ID，结果含 orig_img、boxes(.xyxy/.conf/.cls/.id) 与 speed"],
    ["ultralytics/trackers/bytetrack.yaml", "ByteTrack 跟踪器配置"],
    ["ultralytics/solutions/", "官方内置示例（含目标计数等），本实验未调用，计数逻辑全部自行实现"],
])}

### 2.2 环境配置过程与问题处理

- **GPU 驱动与 CUDA 版本匹配**：驱动 517.47 仅支持 CUDA 11.x，选择 torch 2.7.1+cu118 / torchvision 0.22.1+cu118；`torch.cuda.is_available()` 为 True。
- **依赖下载受限**：2.8 GB 的 torch 轮子采用分段并行、断点续传下载并做 SHA-256 校验；权重来自 ModelScope 镜像 Ultralytics/YOLO11；Python 依赖走国内镜像。
- **包名遮蔽**：源码目录 `ultralytics` 与包同名，在上级目录运行会遮蔽可编辑安装的包；移至 `vendor/ultralytics` 后重新 `pip install --no-deps -e` 解决。
- **依赖版本约束**：源码要求 numpy ≤ 2.3.5 且排除 opencv-python 4.13.0.90；Ultralytics 本体用 `--no-deps` 安装以免重装 CPU 版 torch。

配置步骤已固化为 `scripts/setup_env.ps1`。

### 2.3 官方示例运行结果

{table(["官方命令", "输出", "Ultralytics 报告的耗时（每帧）"], [
    ["yolo predict model=data/yolo11n.pt source=data/sample_video.mp4 device=0 conf=0.25 save=True", "outputs/official/predict_demo.mp4", "预处理 5.2 ms，推理 12.1 ms，后处理 1.6 ms"],
    ["yolo track ... tracker=bytetrack.yaml save=True", "outputs/official/track_demo.mp4", "预处理 5.0 ms，推理 12.2 ms，后处理 1.6 ms"],
])}

官方示例验证了环境与 GPU 推理链路可用，但只输出画框/画轨迹的视频，不含计数与统计功能，这是本扩展应用的着力点。

## 3 扩展应用设计

### 3.1 总体设计

```
视频源 → YOLO11 检测(vehicle classes) → ByteTrack 轨迹ID → 车辆锚点提取
      → 越线计数状态机(多计数线/方向/车型/车速) → 标注渲染(HUD/检测框/越线动效) → annotated.mp4
                                              ├─→ events.csv / summary.json
                                              ├─→ charts/*.png → report.html
                                              └─→ event_tiles.jpg（越线瞬间截图拼图）
```

### 3.2 越线计数状态机（核心自研模块）

锚点取检测框底边中点 P=(x, y)。对每条有向计数线 p1→p2（长度 L），定义有符号垂距：

`d(P) = [ (x₂−x₁)(y−y₁) − (y₂−y₁)(x−x₁) ] / L`

d 由负变正为 `labels[0]` 方向（如“驶近”），由正变负为 `labels[1]` 方向（如“驶离”）。五条防抖与计数规则：

1. **滞回带 deadband**：仅当 |d| > 5 px 才把轨迹“武装”到该侧，带内抖动不改变状态、不触发计数；
2. **外侧触发**：已武装在一侧的轨迹到达另一侧且 |d| 仍大于滞回带宽度时才计一次数；
3. **位移上限**：相邻帧锚点位移 > 120 px 视为 ID 跳变，不计数；
4. **冷却帧与轨迹年龄**：同一轨迹在同一条线 15 帧内至多一次；轨迹存活满 3 帧才参与计数；
5. **线段投影**：越线锚点垂直投影到计数线，投影必须落在线段内才计数。

```
对每个跟踪目标 (track_id, cls, conf, anchor) 在每帧执行:
  d_now ← signed_distance(line.p1, line.p2, anchor);  disp ← |anchor − last_anchor|
  if armed_side ≠ 0 and armed_side·d_now < 0 and |d_now| > deadband
     and frames+1 ≥ min_track_frames and frame − last_cross ≥ cooldown
     and disp ≤ max_step_px:
        proj ← 投影(anchor, line); if proj 在线段内: emit Event(方向 = labels[0] if d_now>0 else labels[1])
  if |d_now| > deadband: armed_side ← sign(d_now)
  last_anchor ← anchor; frames ← frames + 1
```

配置 `pixels_per_meter` 时用 `v = Δs·fps / ppm × 3.6` 估计车速并做 EMA 平滑。状态机不依赖深度学习库，`tests/test_counter.py` 11 项几何轨迹单元测试全部通过。

### 3.3 标注可视化

![标注效果](images/preview.jpg)

*图 1  标注效果（第 300 帧）：左上 HUD 统计、分车型配色检测框与轨迹 ID、双计数线及方向计数、越线“+1”动效*

### 3.4 统计分析与报告

处理完成后自动产出 `events.csv`、`summary.json`、`charts/`（流量时间分布、车型分布、车速分布）、`event_tiles.jpg`（越线瞬间截图拼图，便于人工复核）以及自包含的 `report.html`（指标卡、图表、事件明细表、参数表）。

### 3.5 交互界面

`python -m vehicle_counter gui` 启动 Gradio 界面：上传视频、滑块调整两条计数线 y 坐标与置信度，点击“开始计数”即可查看标注视频、统计摘要与可下载的报告/CSV（已通过本地启动 HTTP 200 与函数级冒烟测试）。

### 3.6 代码结构与模块划分

{table(["文件", "行数", "职责"], [
    ["vehicle_counter/counter.py", dict(lines)["vehicle_counter/counter.py"], "越线计数状态机、事件与汇总（核心自研）"],
    ["vehicle_counter/pipeline.py", dict(lines)["vehicle_counter/pipeline.py"], "视频处理流水线、输出视频/CSV/JSON/拼图/报告"],
    ["vehicle_counter/annotator.py", dict(lines)["vehicle_counter/annotator.py"], "检测框/计数线/HUD/越线动效绘制"],
    ["vehicle_counter/analytics.py", dict(lines)["vehicle_counter/analytics.py"], "Matplotlib 图表与 HTML 报告生成"],
    ["vehicle_counter/config.py", dict(lines)["vehicle_counter/config.py"], "配置数据类、YAML 加载、车辆类别表"],
    ["vehicle_counter/geometry.py", dict(lines)["vehicle_counter/geometry.py"], "有符号垂距、线段求交、投影"],
    ["vehicle_counter/gui.py", dict(lines)["vehicle_counter/gui.py"], "Gradio 交互界面"],
    ["vehicle_counter/cli.py", dict(lines)["vehicle_counter/cli.py"], "命令行入口"],
    ["scripts/verify.py", dict(lines)["scripts/verify.py"], "独立检测通道核验"],
    ["scripts/benchmark.py", dict(lines)["scripts/benchmark.py"], "GPU/CPU 基准与参数扫描汇总"],
    ["scripts/make_report.py", dict(lines)["scripts/make_report.py"], "自动生成本报告"],
    ["tests/test_counter.py", dict(lines)["tests/test_counter.py"], "计数状态机单元测试（11 项）"],
])}

## 4 实验与结果分析

### 4.1 实验设置

示例视频 1280×720、30 fps、601 帧、20.03 s；左、右车行道各一条水平计数线（y = 560；左侧 x∈[60, 595]、右侧 x∈[700, 1140]），左侧驶近、右侧驶离。默认配置：YOLO11n，conf=0.25，iou=0.5，imgsz=640，ByteTrack，anchor=bottom_center，deadband_px=5，cooldown_frames=15，max_step_px=120，min_track_frames=3，pixels_per_meter=65。

### 4.2 计数结果

{table(["车型", "全网合计（辆）", f"{lname}（驶近 {bl[lname]['by_direction'].get('驶近', 0)}）", f"{rname}（驶离 {bl[rname]['by_direction'].get('驶离', 0)}）"], cls_rows)}

20.03 s 内共计数 **{s['total']} 辆**：驶近 {s['by_direction'].get('驶近', 0)}、驶离 {s['by_direction'].get('驶离', 0)}；小汽车 {s['by_class'].get('car', 0)}、卡车 {s['by_class'].get('truck', 0)}。左车道 15 辆全部驶近、右车道 12 辆全部驶离，方向判定与道路实际方向完全一致。折合每分钟约 {s['total'] / meta['duration'] * 60:.0f} 辆。

![流量时间分布](images/timeline.png)

*图 2  车流量时间分布（每秒分方向柱状图）与累计曲线*

![车型分布](images/classes.png)

*图 3  车型分布*

时间分布上 0–2 s 流量较低，2–13 s 为车流主体，9–13 s 达到峰值（每秒 3 辆），最后 2 s 回落；累计曲线 19 s 后保持 27 辆不变。

![车速分布](images/speed.png)

*图 4  基于像素/米标定的车速估计分布*

以 65 px/m 粗略标定，平均估计车速 {smean:.1f} km/h（{smin:.1f}–{smax:.1f} km/h），处于高速公路合理范围，仅作功能展示，不作为测速精度依据。

![越线事件截图](images/event_tiles.jpg)

*图 5  越线事件截图核对表（27 格对应 27 次计数）*

### 4.3 准确性核验

方法（`scripts/verify.py`）：以 conf=0.10、imgsz=1280 的低阈值高分辨率检测（不经过跟踪器）收集锚点落在计数线 ±18 px 邻域带内的检测框，按“帧间隔 ≤ 3 且横向位置差 ≤ 45 px”聚合为过线片段（episode）作为近似真值，再按“帧差 ≤ 30 且横向距离 ≤ 90 px”与计数事件贪心匹配，统计 TP / FP / FN。

{table(["计数线", "系统计数", "参考片段", "TP", "FP", "FN", "精确率", "召回率"], ver_rows)}

**精确率 100%、召回率 96.4%、F1 = {ver['f1']:.3f}**：左车道 15/15 完全一致，右车道 12/13。唯一漏计（FN）在第 490 帧、右侧 x≈1114 px：参考通道连续 6 帧检出但置信度仅 0.24。

![漏计目标](images/fn_tanker.jpg)

*图 6  唯一漏计目标：贴近画面右边缘、被严重截断的罐车（第 492 帧局部放大）*

该目标是一辆大半车身已移出画面右边界的大型罐车，被截断的形态使默认设置下检测器未能稳定给出检测框，轨迹无法建立而漏计。该误差源于画面边界截断这一数据固有难点，而非计数状态机逻辑错误，属于可解释误差。

### 4.4 性能基准

{table(["测试项", "设备", "处理帧数", "总耗时 (s)", "吞吐 (FPS)", "预处理/推理/后处理 (ms)"], [
    ["仅推理+跟踪（流式）", "RTX 3060 Laptop (CUDA)", sp_gpu["frames"], sp_gpu["wall_s"], sp_gpu["fps"], f"{sp_gpu['preprocess_ms']} / {sp_gpu['inference_ms']} / {sp_gpu['postprocess_ms']}"],
    ["仅推理+跟踪（流式）", "CPU", sp_cpu["frames"], sp_cpu["wall_s"], sp_cpu["fps"], f"{sp_cpu['preprocess_ms']} / {sp_cpu['inference_ms']} / {sp_cpu['postprocess_ms']}"],
    ["标注绘制（单帧）", "CPU", 30, "—", "—", f"标注 {bench['annotator']['annotator_ms_per_frame']} ms/帧"],
    ["端到端流水线（含标注与编码）", "RTX 3060 Laptop (CUDA)", meta["frames"], meta["wall_time_s"], meta["fps_processing"], f"{meta['timing_ms']['preprocess']:.1f} / {meta['timing_ms']['inference']:.1f} / {meta['timing_ms']['postprocess']:.1f}"],
])}

GPU 流式吞吐 {sp_gpu['fps']} FPS，是 CPU（{sp_cpu['fps']} FPS）的 {sp_gpu['fps'] / sp_cpu['fps']:.1f} 倍；端到端 601 帧耗时 {meta['wall_time_s']} s、平均 {meta['fps_processing']} FPS，为原始帧率的 {meta['fps_processing'] / 30:.2f} 倍。瓶颈在于每帧约 {bench['annotator']['annotator_ms_per_frame']} ms 的可视化绘制；`--no-video` 模式实测约 45 FPS。

### 4.5 参数敏感性分析

{table(["扫描参数", "取值", "总计数（辆）", "方向分布", "车型分布"], sweep_rows)}

- **conf**：0.10–0.45 范围内总计数恒为 27，方向与车型分布不变，说明计数对阈值不敏感，阈值放宽也未引入误计。
- **imgsz**：480 时总数仍为 27，但车型分类偏差（小汽车 24、卡车 3）；960 时变为 29 辆——多出的 2 次来自第 257–260 帧右车道同一辆卡车，高分辨率下重叠候选框使 ByteTrack 分配了 3 个轨迹 ID（#128、#139、#146）导致重复计数。默认保持 imgsz=640、conf=0.25。

### 4.6 单元测试

`pytest tests -q` 11 项全部通过：向下越线（驶近）、向上越线（驶离）、线段外不计数、滞回带抖动仅一次、越线后振荡被冷却抑制、冷却后反向再计、单帧跳变剔除、最小轨迹年龄过滤、车速估计（期望 36 km/h）与汇总、双计数线独立计数、过期轨迹清理。

## 5 问题与讨论

- **环境层面**：CUDA 与老驱动匹配、大文件下载中断、源码目录遮蔽、依赖版本约束，均已解决并固化为 `scripts/setup_env.ps1`。
- **算法层面**：最初仅用“前后帧符号变化”判定，推演发现压线抖动会反复计数；改为“先武装、冲出滞回带才计次”并补充冷却帧、位移上限后解决。
- **效率层面**：初版标注约 20 ms/帧，端到端约 15 FPS；定位瓶颈后精简绘制层级，端到端达到 16–19 FPS，并提供 `--no-video` 高吞吐模式（约 45 FPS）。

**局限性**：底边中点锚点适用于固定机位、纵向行驶场景；车速仅用单一像素/米比例，未做单应性校正；画面边缘被截断的大型车辆可能漏计；计数线需手动设定。

**改进方向**：单应性校正测速与车头时距；跨线去重与重叠轨迹合并；多进程解耦推理与渲染或 TensorRT 半精度部署。

## 6 结论

本实验完成了 Ultralytics YOLO 的环境配置、示例运行与扩展开发，自行实现了多计数线越线计数状态机、标注、统计报告、交互界面与验证基准，通过 11 项单元测试和独立通道核验（P=1.000、R=0.964、F1 {ver['f1']:.3f}），在 RTX 3060 Laptop 上以 {meta['fps_processing']} FPS 端到端处理 20 s 高速视频并输出 27 辆的计数结果与完整报告，验证了基于成熟开源项目进行业务逻辑增量扩展的可行性与工程价值。

## 参考文献

[1] Ultralytics. Ultralytics YOLO repository (v8.4.240). https://github.com/ultralytics/ultralytics  
[2] Ultralytics Docs. Model prediction / Track mode / Object counting. https://docs.ultralytics.com  
[3] Zhang Y, Sun P, Jiang Y, et al. ByteTrack: Multi-Object Tracking by Associating Every Detection Box. ECCV, 2022.  
[4] Lin T Y, Maire M, Belongie S, et al. Microsoft COCO: Common Objects in Context. ECCV, 2014.  
[5] Bradski G. The OpenCV Library. Dr. Dobb's Journal of Software Tools, 2000.  
[6] Gradio documentation. https://www.gradio.app/docs

## 附录 A  运行命令与提交物

```powershell
python -m vehicle_counter run --config configs/default.yaml --out outputs/demo   # 主演示
python -m vehicle_counter gui                                                   # 交互界面
python scripts\\verify.py     --events outputs\\demo\\events.csv --out outputs\\verify
python scripts\\benchmark.py  --sweep outputs\\sweep --out outputs\\benchmark
pytest tests -q                                                                 # 11 passed
```

- GitHub 仓库：{REPO_URL}
- 运行演示：`outputs/demo/annotated.mp4`、`outputs/demo/report.html`、`outputs/demo/event_tiles.jpg`
- 数据与核验：`outputs/demo/events.csv`、`summary.json`、`outputs/verify/`、`outputs/benchmark/`、`outputs/sweep/`
"""
    out_path.write_text(md, encoding="utf-8")
    return out_path


def main():
    s, meta, ev, bench, ver = load_data()
    lines = code_lines()
    p1 = build_docx(s, meta, ev, bench, ver, lines, DOCS / "实验报告.docx")
    p2 = build_md(s, meta, ev, bench, ver, lines, DOCS / "实验报告.md")
    print("generated:", p1, p2)


if __name__ == "__main__":
    main()