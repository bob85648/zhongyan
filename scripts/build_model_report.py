from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "ml" / "models"
EXPERIMENT_PATH = ROOT / "ml" / "data" / "experiments" / "exp-20260906-162855-7b43c4.json"
OUTPUT_DIR = ROOT / "reports"
ASSET_DIR = OUTPUT_DIR / ".model_report_assets"
OUTPUT_PATH = OUTPUT_DIR / "武汉中烟历史数据预测模型技术报告.docx"

SOURCE_ROOT = Path(r"E:\桌面\07230数据")
HOLDOUT_PATH = SOURCE_ROOT / "薄板烘丝" / "07230-4-A-2512-026.xlsx"

NAVY = "1F4E78"
BLUE = "5B9BD5"
PALE_BLUE = "EAF2F8"
PALE_GRAY = "F4F6F8"
MID_GRAY = "667085"
LIGHT_BORDER = "D9D9D9"
GREEN = "2E7D32"
ORANGE = "C56A19"
RED = "B42318"
BLACK = "000000"

FONT_REGULAR = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_BOLD = Path(r"C:\Windows\Fonts\msyhbd.ttc")


PROCESS_NAMES = {
    "loosening": "松散回潮",
    "casing": "叶片加料",
    "drying": "叶丝干燥",
    "flavoring": "叶丝加香",
}

SOURCE_NAMES = {
    "loosening": "松散回潮",
    "casing": "叶片加料",
    "drying": "薄板烘丝",
    "flavoring": "烟丝加香",
}


def set_font(run, name: str = "Microsoft YaHei", size: float | None = None,
             bold: bool | None = None, color: str | None = None) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_border(cell, color: str = LIGHT_BORDER, size: str = "6") -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        el = borders.find(qn(tag))
        if el is None:
            el = OxmlElement(tag)
            borders.append(el)
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), size)
        el.set(qn("w:color"), color)


def set_cell_margins(cell, top: int = 90, start: int = 100,
                     bottom: int = 90, end: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_row_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def set_table_cell_width(cell, width_inches: float) -> None:
    cell.width = Inches(width_inches)
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(int(width_inches * 1440)))
    tc_w.set(qn("w:type"), "dxa")


def style_table(table, widths: list[float] | None = None,
                font_size: float = 8.5, first_col_left: bool = True) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_repeat_table_header(table.rows[0])
    for row_index, row in enumerate(table.rows):
        set_row_cant_split(row)
        for col_index, cell in enumerate(row.cells):
            set_cell_border(cell)
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if widths and col_index < len(widths):
                set_table_cell_width(cell, widths[col_index])
            if row_index == 0:
                set_cell_shading(cell, NAVY)
            elif row_index % 2 == 0:
                set_cell_shading(cell, PALE_BLUE)
            else:
                set_cell_shading(cell, "FFFFFF")
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.line_spacing = 1.08
                paragraph.alignment = (
                    WD_ALIGN_PARAGRAPH.LEFT
                    if row_index > 0 and first_col_left and col_index == 0
                    else WD_ALIGN_PARAGRAPH.CENTER
                )
                for run in paragraph.runs:
                    set_font(
                        run,
                        size=font_size,
                        bold=(row_index == 0),
                        color=("FFFFFF" if row_index == 0 else BLACK),
                    )


def add_table(doc: Document, headers: list[str], rows: list[list[str]],
              widths: list[float] | None = None, font_size: float = 8.5,
              first_col_left: bool = True):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for i, header in enumerate(headers):
        table.rows[0].cells[i].text = str(header)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = str(value)
    style_table(table, widths=widths, font_size=font_size, first_col_left=first_col_left)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.keep_with_next = False
    r = p.add_run(text)
    set_font(r, size=8.5, color=MID_GRAY)


def add_body(doc: Document, text: str, bold_lead: str | None = None) -> None:
    p = doc.add_paragraph(style="Normal")
    if bold_lead and text.startswith(bold_lead):
        r1 = p.add_run(bold_lead)
        set_font(r1, size=10.5, bold=True)
        r2 = p.add_run(text[len(bold_lead):])
        set_font(r2, size=10.5)
    else:
        r = p.add_run(text)
        set_font(r, size=10.5)


def add_bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Cm(0.65)
    p.paragraph_format.first_line_indent = Cm(-0.25)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(text)
    set_font(run, size=10)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph(text, style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    for run in p.runs:
        set_font(run, size=(15 if level == 1 else 12), bold=True, color=BLACK)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run("第 ")
    set_font(run, size=8.5, color=MID_GRAY)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_separate = OxmlElement("w:fldChar")
    fld_separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r = OxmlElement("w:r")
    r.append(fld_begin)
    r.append(instr)
    r.append(fld_separate)
    r.append(text)
    r.append(fld_end)
    paragraph._p.append(r)
    tail = paragraph.add_run(" 页")
    set_font(tail, size=8.5, color=MID_GRAY)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def version_key(version: str) -> tuple[int, int]:
    date, seq = version.removeprefix("v").split("-")
    return int(date), int(seq)


def active_models() -> list[dict]:
    active_path = MODELS_DIR / "active_models.json"
    active = load_json(active_path) if active_path.exists() else {}
    groups: dict[tuple[str, int], list[dict]] = {}
    for path in MODELS_DIR.glob("*_v*.json"):
        meta = load_json(path)
        if "process_key" not in meta or "horizon_seconds" not in meta:
            continue
        groups.setdefault((meta["process_key"], int(meta["horizon_seconds"])), []).append(meta)
    rows = []
    for (process_key, horizon), metas in sorted(groups.items()):
        pointer = active.get(f"{process_key}:{horizon}")
        chosen = next((m for m in metas if m["version"] == pointer), None)
        if chosen is None:
            chosen = max(metas, key=lambda m: version_key(m["version"]))
        rows.append(chosen)
    return rows


def archive_count(process_key: str) -> int:
    folder = ROOT / "ml" / "data" / "archive" / process_key
    return len(list(folder.glob("*.xlsx"))) if folder.exists() else 0


def source_count(process_key: str) -> int:
    folder = SOURCE_ROOT / SOURCE_NAMES[process_key]
    return len(list(folder.glob("*.xlsx"))) if folder.exists() else 0


def font(size: int, bold: bool = False):
    path = FONT_BOLD if bold and FONT_BOLD.exists() else FONT_REGULAR
    return ImageFont.truetype(str(path), size=size)


def rounded_box(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int],
                fill: str, outline: str, title: str, subtitle: str = "") -> None:
    draw.rounded_rectangle(box, radius=22, fill=fill, outline=outline, width=3)
    x1, y1, x2, y2 = box
    title_font = font(31, True)
    sub_font = font(22)
    title_box = draw.textbbox((0, 0), title, font=title_font)
    title_w = title_box[2] - title_box[0]
    draw.text(((x1 + x2 - title_w) / 2, y1 + 30), title, fill="#102A43", font=title_font)
    if subtitle:
        lines = subtitle.split("\n")
        y = y1 + 82
        for line in lines:
            b = draw.textbbox((0, 0), line, font=sub_font)
            w = b[2] - b[0]
            draw.text(((x1 + x2 - w) / 2, y), line, fill="#486581", font=sub_font)
            y += 31


def arrow(draw: ImageDraw.ImageDraw, start: tuple[int, int], end: tuple[int, int], color: str = "#5B7895") -> None:
    draw.line([start, end], fill=color, width=5)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    length = 18
    for delta in (2.55, -2.55):
        p = (end[0] + length * math.cos(angle + delta), end[1] + length * math.sin(angle + delta))
        draw.line([end, p], fill=color, width=5)


def make_system_diagram(path: Path) -> None:
    img = Image.new("RGB", (1800, 720), "white")
    d = ImageDraw.Draw(img)
    title = font(38, True)
    d.text((70, 45), "数据接入到预测展示的系统链路", fill="#102A43", font=title)
    boxes = [
        (60, 180, 300, 410, "原始批次", "宽表 Excel\n时间和测点"),
        (350, 180, 610, 410, "Spring Boot", "导入和 API\n预测结果入库"),
        (660, 180, 940, 410, "FastAPI 服务", "识别和清洗\n特征与推理"),
        (990, 115, 1260, 315, "模型仓库", "joblib 或 pt\nJSON 元数据"),
        (990, 365, 1260, 565, "PostgreSQL", "预测点和批次\n统计结果"),
        (1310, 180, 1740, 410, "Vue 预测分析", "实际值与预测值\n误差和预警"),
    ]
    for x1, y1, x2, y2, t, s in boxes:
        rounded_box(d, (x1, y1, x2, y2), "#F4F8FB", "#8FB6D8", t, s)
    arrow(d, (300, 295), (350, 295))
    arrow(d, (610, 295), (660, 295))
    arrow(d, (940, 245), (990, 215))
    arrow(d, (940, 345), (990, 455))
    arrow(d, (1260, 215), (1310, 265))
    arrow(d, (1260, 455), (1310, 335))
    d.text((70, 625), "训练链路读取归档批次，比较七种算法，完整验证通过后写入模型仓库并更新使用版本。",
           fill="#486581", font=font(24))
    img.save(path, quality=95)


def make_horizontal_bar_chart(path: Path, title_text: str, labels: list[str], values: list[float],
                              value_format: str, color: str = "#5B9BD5", lower_better: bool = False) -> None:
    width = 1800
    row_h = 88
    height = 190 + len(labels) * row_h + 80
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    d.text((70, 38), title_text, fill="#102A43", font=font(38, True))
    if lower_better:
        d.text((70, 92), "数值越小越好", fill="#667085", font=font(23))
    max_value = max(values) if values else 1
    left = 430
    right = 1670
    bar_max = right - left
    for i, (label, value) in enumerate(zip(labels, values)):
        y = 155 + i * row_h
        d.text((70, y + 10), label, fill="#344054", font=font(24))
        d.rounded_rectangle((left, y, right, y + 46), radius=12, fill="#EEF2F6")
        length = max(10, int(bar_max * value / max_value))
        fill = color
        if not lower_better and value < 0:
            fill = "#B42318"
        d.rounded_rectangle((left, y, left + length, y + 46), radius=12, fill=fill)
        text = value_format.format(value)
        d.text((min(left + length + 14, right - 130), y + 6), text, fill="#102A43", font=font(23, True))
    img.save(path, quality=95)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.7)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)
    section.header_distance = Cm(0.8)
    section.footer_distance = Cm(0.8)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string(BLACK)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.widow_control = True

    title = doc.styles["Title"]
    title.font.name = "Microsoft YaHei"
    title._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    title.font.size = Pt(25)
    title.font.bold = True
    title.font.color.rgb = RGBColor.from_string(BLACK)
    title.paragraph_format.space_after = Pt(18)

    for level, size in ((1, 15), (2, 12)):
        style = doc.styles[f"Heading {level}"]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(BLACK)
        style.paragraph_format.space_before = Pt(15 if level == 1 else 10)
        style.paragraph_format.space_after = Pt(7)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.keep_together = True

    list_style = doc.styles["List Bullet"]
    list_style.font.name = "Microsoft YaHei"
    list_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    list_style.font.size = Pt(10)

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hr = hp.add_run("武汉中烟历史数据预测模型技术报告")
    set_font(hr, size=8.5, color=MID_GRAY)
    add_page_number(section.footer.paragraphs[0])

    doc.core_properties.title = "武汉中烟历史数据预测模型技术报告"
    doc.core_properties.subject = "当前模型清单 底层架构 验证与应用"
    doc.core_properties.author = "武汉中烟历史数据分析系统项目组"
    doc.core_properties.keywords = "时间序列 叶丝干燥 CNN TCN HGBDT Ridge 模型验证"


def add_title_page(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(65)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("技术报告")
    set_font(r, size=11, bold=True, color=NAVY)

    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(25)
    p.add_run("武汉中烟历史数据预测模型技术报告")

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(35)
    r = p.add_run("当前模型状态 底层架构 验证结果与应用建议")
    set_font(r, size=13, color="344054")

    meta = doc.add_table(rows=4, cols=2)
    meta.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta.autofit = False
    values = [
        ("报告对象", "历史传感器数据分析与展示系统"),
        ("模型范围", "四个工序 两个预测时域 七种候选算法"),
        ("重点版本", "叶丝干燥提前60秒 CNN TCN v20260914 1"),
        ("状态日期", "2026年9月14日"),
    ]
    for row, (left, right) in zip(meta.rows, values):
        row.cells[0].text = left
        row.cells[1].text = right
    for row_index, row in enumerate(meta.rows):
        set_row_cant_split(row)
        for idx, cell in enumerate(row.cells):
            set_cell_border(cell, color="DDE3EA")
            set_cell_margins(cell, top=120, bottom=120, start=140, end=140)
            set_table_cell_width(cell, 1.35 if idx == 0 else 4.55)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if idx == 0:
                set_cell_shading(cell, PALE_BLUE)
            for par in cell.paragraphs:
                par.alignment = WD_ALIGN_PARAGRAPH.LEFT
                par.paragraph_format.space_after = Pt(0)
                for run in par.runs:
                    set_font(run, size=9.5, bold=(idx == 0), color=BLACK)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(38)
    p.paragraph_format.line_spacing = 1.45
    r = p.add_run(
        "本报告梳理系统当前使用的全部模型、统一训练与发布流程及预测服务架构。"
        "当前八个工序时域组合由 Ridge、HGBDT 和 CNN TCN 三类模型承担；训练平台同时保留"
        "Persistence、DLinear、GRU 和 PatchTST 作为基线或候选模型。叶丝干燥提前60秒的"
        "CNN TCN 已完成23批留一批次验证，并在一个未参加训练的薄板烘丝批次上完成独立测试。"
    )
    set_font(r, size=10.5)
    doc.add_page_break()


def build_document() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ASSET_DIR.mkdir(parents=True, exist_ok=True)

    experiment = load_json(EXPERIMENT_PATH)
    active = active_models()
    cnn_meta = load_json(MODELS_DIR / "drying_60s_v20260914-1.json")

    system_diagram = ASSET_DIR / "system_architecture.png"
    active_chart = ASSET_DIR / "active_model_skill.png"
    comparison_chart = ASSET_DIR / "seven_algorithm_mae.png"
    make_system_diagram(system_diagram)

    active_labels = [f"{PROCESS_NAMES[m['process_key']]} {m['horizon_seconds']}秒" for m in active]
    active_values = [float(m.get("cv_skill_pct") or 0) for m in active]
    make_horizontal_bar_chart(
        active_chart,
        "当前使用模型相对 Persistence 的技能分",
        active_labels,
        active_values,
        "{:.2f}%",
        color="#4F81BD",
    )

    quick_rows = experiment["result"]["rankingRows"]
    make_horizontal_bar_chart(
        comparison_chart,
        "叶丝干燥提前60秒七算法快速比较",
        [r["algorithm"].replace("cnn_tcn", "CNN TCN").replace("patchtst", "PatchTST").upper()
         if r["algorithm"] in {"gru", "hgbdt"} else
         r["algorithm"].replace("cnn_tcn", "CNN TCN").replace("patchtst", "PatchTST").title()
         for r in quick_rows],
        [float(r["mae"]) for r in quick_rows],
        "{:.6f}",
        color="#6B93B8",
        lower_better=True,
    )

    doc = Document()
    configure_document(doc)
    add_title_page(doc)

    add_heading(doc, "报告摘要")
    add_body(
        doc,
        "系统当前覆盖松散回潮、叶片加料、叶丝干燥和叶丝加香四个工序，并为每个工序维护提前60秒和提前300秒两档模型。"
        "八个当前使用组合中，HGBDT承担四个组合，Ridge承担三个组合，CNN TCN承担叶丝干燥提前60秒组合。"
    )
    add_body(
        doc,
        "叶丝干燥提前60秒 CNN TCN v20260914 1 是当前唯一明确写入激活指针的深度模型。"
        "完整留一批次验证覆盖23批和14444个样本，MAE为0.054319，相对Persistence提升10.38%。"
        "在未参加训练的批次07230 4 A 2512 026上，模型取得0.035667的MAE和19.02%的技能分。"
        "这一结果支持继续试用，但单个独立批次不足以证明长期泛化能力。"
    )
    add_body(
        doc,
        "平台已具备数据导入、模型比较、完整验证、发布、预测展示和预警能力。当前主要缺口是缺少独立测试集管理、"
        "300秒新批次自动测试、历史预测按模型版本隔离以及全模型显式激活指针。"
    )

    add_heading(doc, "当前使用模型")
    active_rows = []
    for m in active:
        fmt = "PyTorch" if m.get("model_format") == "torch" else "joblib"
        algo = str(m.get("algo", "")).replace("cnn_tcn", "CNN TCN").upper() if m.get("algo") in {"gru", "hgbdt"} else str(m.get("algo", "")).replace("cnn_tcn", "CNN TCN").title()
        active_rows.append([
            PROCESS_NAMES[m["process_key"]],
            f"{m['horizon_seconds']}秒",
            algo,
            m["version"],
            fmt,
            str(len(m.get("train_batches", []))),
            f"{float(m.get('cv_mae_best') or 0):.6f}",
            f"{float(m.get('cv_skill_pct') or 0):+.2f}%",
        ])
    add_table(
        doc,
        ["工序", "时域", "算法", "版本", "格式", "训练批次", "验证MAE", "技能分"],
        active_rows,
        widths=[1.05, 0.60, 0.78, 1.12, 0.68, 0.68, 0.78, 0.65],
        font_size=7.8,
    )
    add_body(
        doc,
        "说明：技能分以Persistence为基线，正值表示模型MAE低于保持当前值不变的简单预测。"
        "除叶丝干燥60秒外，其余组合未写入active_models显式指针，服务按同一工序和时域的最新版本回退为当前使用模型。"
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(active_chart), width=Inches(6.55))
    add_caption(doc, "图一 当前使用模型的交叉验证技能分")

    add_heading(doc, "系统与部署架构")
    add_body(
        doc,
        "前端采用Vue 3和TypeScript，Java后端采用Spring Boot 3，预测服务采用FastAPI和Python，"
        "预测结果写入PostgreSQL。模型以文件形式保存在ml/models目录，传统模型使用joblib，深度模型使用PyTorch权重和JSON元数据。"
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(system_diagram), width=Inches(6.65))
    add_caption(doc, "图二 系统训练和预测链路")
    add_body(
        doc,
        "原始Excel进入预测服务后，系统根据目标测点识别工序，按有效性标签和物理范围提取正常生产段。"
        "推理服务优先加载当前发布模型；没有跨批次模型时，才退回单批次70比30时间切分建模。"
        "后端保存预测时间、预测值、实际值、算法和模型版本，前端据此绘制曲线并计算误差和预警。"
    )

    add_heading(doc, "数据来源与预处理")
    mapping_rows = []
    targets = {
        "loosening": "A松散回潮回潮机出口含水率",
        "casing": "A叶片加料出口烟叶含水率",
        "drying": "A叶丝干燥出口叶丝含水率",
        "flavoring": "A叶丝加香加香后含水率",
    }
    for key in ("loosening", "casing", "drying", "flavoring"):
        trained = max(
            (len(m.get("train_batches", [])) for m in active if m["process_key"] == key),
            default=0,
        )
        mapping_rows.append([
            SOURCE_NAMES[key], PROCESS_NAMES[key], key, targets[key],
            str(source_count(key)), str(archive_count(key)), str(trained),
        ])
    add_table(
        doc,
        ["源目录", "系统工序", "内部键", "预测目标", "源批次", "当前归档", "模型训练批次"],
        mapping_rows,
        widths=[0.88, 0.88, 0.70, 2.45, 0.55, 0.60, 0.72],
        font_size=7.5,
    )
    add_body(
        doc,
        "叶丝干燥数据来自E盘07230数据目录中的薄板烘丝文件夹。系统不依赖文件夹名称，而是通过表头中的"
        "A叶丝干燥出口叶丝含水率识别drying工序。模型训练使用的23个归档文件与源目录对应文件内容一致。"
    )
    add_body(
        doc,
        "清洗阶段保留目标测点有效性为正常的记录，并按工序物理范围剔除异常值。数据按10秒间隔形成规则时间网格。"
        "传统模型构造目标滞后差分、60秒滚动标准差、60秒趋势以及驱动测点相对滚动均值的偏移量。"
        "深度模型直接使用64个连续目标历史点，每个窗口先减去当前值，再使用训练集标准差进行缩放。"
    )

    add_heading(doc, "七种模型底层架构")
    model_rows = [
        ["Persistence", "基线", "当前值直接作为未来值", "无训练参数", "衡量模型是否真正增加预测能力"],
        ["Ridge", "传统模型", "中位数插补 标准化 L2线性回归", "alpha 1.0 特征数按工序变化", "稳定 快速 可解释 适合近线性变化"],
        ["HGBDT", "传统模型", "直方图梯度提升回归树", "200轮 学习率0.06 随机种子0", "处理非线性和缺失值 当前承担四个组合"],
        ["DLinear", "深度模型", "64点历史窗口直接线性映射到未来增量", "65个可训练参数", "轻量基线 对复杂动态表达有限"],
        ["GRU", "深度模型", "单变量GRU隐藏层64 后接线性输出层", "12929个可训练参数", "适合顺序依赖 训练时间较长"],
        ["CNN TCN", "深度模型", "两层空洞一维卷积 池化 线性输出", "5601个可训练参数", "当前叶丝干燥60秒使用 速度与精度平衡较好"],
        ["PatchTST", "深度模型", "8个时间片 64维嵌入 两层Transformer编码器", "68545个可训练参数", "表达能力强 当前样本规模下未胜出"],
    ]
    add_table(
        doc,
        ["模型", "类别", "核心结构", "主要配置", "在本系统中的作用"],
        model_rows,
        widths=[0.92, 0.75, 2.15, 1.55, 1.65],
        font_size=7.8,
    )

    add_heading(doc, "传统模型输入结构", 2)
    add_body(
        doc,
        "Ridge和HGBDT预测未来含水率相对当前值的变化量。模型输入不包含未来目标，也不直接使用批次的绝对稳态水平。"
        "目标侧包含10秒、30秒、60秒和120秒滞后差分，以及60秒滚动波动和趋势；驱动侧使用各测点当前值减去60秒滚动均值。"
        "当前模型特征数分别为松散回潮25项、叶片加料31项、叶丝干燥29项和叶丝加香11项。"
    )

    add_heading(doc, "深度模型输入结构", 2)
    add_body(
        doc,
        "DLinear、GRU、CNN TCN和PatchTST共享64点单变量相对历史窗口。64个点按10秒采样，覆盖约10分30秒的历史跨度。"
        "模型输出未来增量，再与当前含水率相加得到60秒或300秒后的预测值。验证阶段训练6轮，最终发布模型训练10轮；"
        "优化器为AdamW，学习率0.001，权重衰减0.0001，损失函数为平均绝对误差对应的L1Loss，批大小为256。"
    )

    add_heading(doc, "CNN TCN当前实现", 2)
    cnn_rows = [
        ["输入", "1通道 64个历史点", "每个点为历史值减去窗口当前值"],
        ["卷积层一", "32通道 核大小5 空洞率2 填充4", "ReLU激活 保持序列长度"],
        ["卷积层二", "32通道 核大小5 空洞率4 填充8", "ReLU激活 扩大时间感受野"],
        ["汇聚", "自适应平均池化到8点", "输出32乘8的特征"],
        ["输出", "展平后线性层256到1", "预测未来含水率增量"],
        ["参数规模", "5601个可训练参数", "PyTorch权重文件约25KB"],
    ]
    add_table(doc, ["层级", "配置", "作用"], cnn_rows,
              widths=[1.05, 2.65, 3.05], font_size=8.4)
    add_body(
        doc,
        "当前代码名称为CNN TCN，但结构是简化的空洞卷积网络，没有标准TCN常见的残差块、因果裁剪和多层归一化。"
        "所有输入点仍来自预测时刻以前，因此不会引入未来数据泄漏；从技术命名看，将其称为简化CNN TCN或空洞一维CNN更准确。"
    )

    doc.add_page_break()
    add_heading(doc, "训练验证与发布流程")
    add_body(
        doc,
        "模型比较分为快速比较、完整验证和最终训练三个阶段。快速比较在批次超过3个时选取3个留出批次，"
        "七种算法使用相同测试批次、时间点和预测目标。用户确认发布后，候选模型对全部有效批次执行留一批次验证。"
    )
    validation_rows = [
        ["快速比较", "最多3个留出批次", "每折用其余批次训练 留出批次测试", "选择推荐候选"],
        ["完整验证", "全部有效批次", "23批时完成23折 每批轮流作为未见测试批次", "决定是否允许发布"],
        ["发布闸门", "技能分与现版对比", "必须超过Persistence 且不得较现版退化超过3个百分点", "阻止明显退化模型上岗"],
        ["最终训练", "全部有效批次", "验证通过后使用全部数据重新训练并保存", "生成实际推理模型"],
    ]
    add_table(doc, ["阶段", "数据范围", "处理方式", "目的"], validation_rows,
              widths=[1.05, 1.35, 2.75, 1.55], font_size=8.3)
    add_body(
        doc,
        "最终模型使用全部23批训练属于正常部署做法。模型精度必须引用此前的留一批次验证结果，不能使用最终模型在这23批上的拟合误差。"
        "当前流程能够降低同批训练和测试造成的预习问题，但多次使用相同历史批次选择模型仍可能使验证结果逐步乐观。"
    )

    add_heading(doc, "七算法比较结果")
    compare_rows = []
    for i, row in enumerate(quick_rows, 1):
        name = row["algorithm"].replace("cnn_tcn", "CNN TCN").replace("patchtst", "PatchTST")
        if name in {"gru", "hgbdt"}:
            name = name.upper()
        else:
            name = name.title() if name not in {"CNN TCN", "PatchTST"} else name
        compare_rows.append([
            str(i), name, f"{row['mae']:.6f}", f"{row['rmse']:.6f}",
            f"{row['skillPct']:+.2f}%", f"{row['seconds']:.2f}",
        ])
    add_table(doc, ["排名", "算法", "MAE", "RMSE", "技能分", "耗时秒"], compare_rows,
              widths=[0.50, 1.20, 1.15, 1.15, 1.10, 1.05], font_size=8.2,
              first_col_left=False)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(comparison_chart), width=Inches(6.55))
    add_caption(doc, "图三 七算法快速比较结果")
    add_body(
        doc,
        "快速比较中CNN TCN以0.045481的MAE排名第一，GRU以0.045603紧随其后。"
        "两者差距很小，但CNN TCN三折总耗时6.16秒，明显低于GRU的44.90秒。"
        "DLinear弱于Persistence，说明单一线性历史窗口不足以表达当前数据中的短期动态。"
    )

    add_heading(doc, "CNN TCN完整验证结果")
    full = experiment["publication"]["validation"]
    full_cnn = next(r for r in full["rankingRows"] if r["algorithm"] == "cnn_tcn")
    full_p = next(r for r in full["rankingRows"] if r["algorithm"] == "persistence")
    fold_map: dict[str, dict[str, dict]] = {}
    for row in full["foldRows"]:
        fold_map.setdefault(row["heldOut"], {})[row["algorithm"]] = row
    fold_skills = []
    for batch, values in fold_map.items():
        p_mae = values["persistence"]["mae"]
        c_mae = values["cnn_tcn"]["mae"]
        fold_skills.append((batch, p_mae, c_mae, (1 - c_mae / p_mae) * 100))
    improved = sum(1 for _, p_mae, c_mae, _ in fold_skills if c_mae < p_mae)
    worst = min(fold_skills, key=lambda x: x[3])
    best = max(fold_skills, key=lambda x: x[3])
    full_rows = [
        ["有效批次", "23", "全部批次完成留一批次验证"],
        ["共同评估样本", "14444", "各批次深度模型测试点合计"],
        ["CNN TCN MAE", f"{full_cnn['mae']:.6f}", "平均绝对误差"],
        ["CNN TCN RMSE", f"{full_cnn['rmse']:.6f}", "均方根误差"],
        ["Persistence MAE", f"{full_p['mae']:.6f}", "保持当前值不变的基线"],
        ["总体技能分", f"{full_cnn['skillPct']:+.2f}%", "相对Persistence的MAE改善"],
        ["改善批次数", f"{improved}比23", "2个批次未超过基线"],
        ["最好批次", f"{best[0]}  {best[3]:+.2f}%", "相对基线改善最高"],
        ["最弱批次", f"{worst[0]}  {worst[3]:+.2f}%", "需重点复核工况和数据分布"],
    ]
    add_table(doc, ["指标", "结果", "解释"], full_rows,
              widths=[1.55, 2.15, 3.15], font_size=8.5)
    add_body(
        doc,
        "CNN TCN在21个批次上优于Persistence，在2个批次上未超过基线。批次07230 4 A 2505 008的"
        "技能分约为负40.67%，是当前最明显的失败案例，建议检查该批次的工况切换、有效性标签和分布偏移。"
    )

    add_heading(doc, "未见批次独立测试")
    independent_rows = [
        ["测试批次", "07230 4 A 2512 026", "不在23个训练批次列表中"],
        ["源数据", "薄板烘丝", "系统识别为叶丝干燥"],
        ["评估点数", "632", "64点历史窗口后的共同有效点"],
        ["CNN TCN MAE", "0.035667", "低于完整验证平均值0.054319"],
        ["CNN TCN RMSE", "0.045470", "未见批次均方根误差"],
        ["最大绝对误差", "0.164608", "单个时间点最大误差"],
        ["Persistence MAE", "0.044044", "同批次基线"],
        ["技能分", "+19.02%", "相对Persistence改善"],
        ["实际值均值", "13.037516%", "目标含水率平均值"],
        ["预测值均值", "13.042766%", "平均偏差约0.00525个百分点"],
    ]
    add_table(doc, ["项目", "结果", "说明"], independent_rows,
              widths=[1.55, 2.10, 3.20], font_size=8.4)
    add_body(
        doc,
        "本次独立测试直接加载已发布权重执行离线推理，没有上传文件、写入归档或重新训练。"
        "结果表明当前CNN TCN能够泛化到这个新批次，但结论只覆盖一个批次。正式验收应保留多个按时间后移的新批次，"
        "并预先确定通过阈值后再统一评估。"
    )

    add_heading(doc, "预测预警与模型失准")
    alert_rows = [
        ["松散回潮", "稳态基准正负1.0个百分点", "预测值持续越界约30秒触发"],
        ["叶片加料", "稳态基准正负0.8个百分点", "预测值持续越界约30秒触发"],
        ["叶丝干燥", "稳态基准正负0.5个百分点", "预测值持续越界约30秒触发"],
        ["叶丝加香", "稳态基准正负0.5个百分点", "预测值持续越界约30秒触发"],
    ]
    add_table(doc, ["工序", "工艺预警容差", "页面规则"], alert_rows,
              widths=[1.35, 2.35, 3.10], font_size=8.5)
    add_body(
        doc,
        "工艺预警和模型失准是两套规则。工艺预警判断预测轨迹是否偏离本批次实际值中位数形成的稳态基准；"
        "模型失准判断预测值与实际值之间的误差是否过大。模型失准带取交叉验证MAE的4倍，并设置0.2个百分点的下限。"
        "对于当前CNN TCN，4倍MAE约为0.2173个百分点，因此页面橙色散点表示误差超过约0.217个百分点。"
    )

    add_heading(doc, "模型文件与使用方式")
    package_rows = [
        ["传统模型", "joblib和同名JSON", "模型对象 特征清单 训练批次 验证指标"],
        ["深度模型", "pt和同名JSON", "PyTorch state dict 网络类型 窗口和缩放参数"],
        ["下载压缩包", "ZIP", "权重 元数据 preprocessing evaluation summary README"],
        ["激活配置", "active_models.json", "按工序和预测时域保存使用版本"],
    ]
    add_table(doc, ["对象", "文件形式", "主要内容"], package_rows,
              widths=[1.35, 1.70, 3.75], font_size=8.5)
    add_body(
        doc,
        "模型下载用于其他电脑或生产服务部署，不能直接双击运行。外部推理必须复用项目中的工序识别、正常段清洗、"
        "10秒网格、特征或64点窗口、缩放和增量重构逻辑。平台内测试不需要下载模型。"
    )
    add_body(
        doc,
        "发布新模型只更新后续推理所使用的版本，不会自动重算数据库中已有历史预测。当前预测序列下拉框中的Ridge记录"
        "是旧模型生成的结果，不代表CNN TCN未激活。"
    )

    doc.add_page_break()
    add_heading(doc, "风险与改进建议")
    recommendations = [
        "增加独立测试集角色。上传时允许选择仅测试，文件不进入训练归档，并锁定模型版本和测试报告。",
        "增加60秒和300秒统一测试入口。当前原始批次自动清洗预测固定为60秒，300秒缺少同等的新批次评估流程。",
        "修正预测结果查询主键。查询和前端选项应同时使用工序、批次、时域、算法和模型版本，避免重算后不同模型数据混合。",
        "为八个工序时域组合写入显式激活指针。当前只有叶丝干燥60秒写入active_models，其余组合依赖最新版本回退。",
        "建立未来批次监测。按月汇总每个模型的MAE、技能分、失准点比例和预警命中率，发现数据漂移后再触发重训。",
        "保留多个未见批次用于验收。07230 4 A 2512 026可以作为第一批独立测试数据，不应在验收完成前参与重训。",
        "复核最弱批次。优先分析07230 4 A 2505 008的异常工况、标签和测点变化，避免总体平均值掩盖局部失效。",
        "明确CNN TCN技术命名。当前实现是两层空洞一维卷积，可保留轻量方案，也可增加标准TCN残差块后重新对比。",
        "冻结可复现版本。当前模型与实验代码存在未提交文件，应将代码提交号、依赖版本、数据指纹和模型哈希写入发布元数据。",
    ]
    for item in recommendations:
        add_bullet(doc, item)

    add_heading(doc, "建议验收标准")
    acceptance_rows = [
        ["数据范围", "至少3至5个按时间后移且未参加训练的批次", "避免单批次偶然性"],
        ["模型版本", "测试前冻结权重和元数据哈希", "确保评估期间模型不变化"],
        ["主要指标", "MAE RMSE 技能分 每批次胜率", "同时看总体和最弱批次"],
        ["基线要求", "总体技能分大于0", "必须优于Persistence"],
        ["稳定性要求", "多数批次优于基线且无不可接受退化", "阈值需由业务和工艺共同确认"],
        ["过程要求", "测试批次不自动进入训练池", "验收后再决定是否回流训练"],
    ]
    add_table(doc, ["验收项", "建议要求", "目的"], acceptance_rows,
              widths=[1.25, 3.00, 2.55], font_size=8.4)

    add_heading(doc, "结论")
    add_body(
        doc,
        "当前系统已经形成从四工序数据归档、七算法比较、跨批次验证到模型发布和预测预警的完整技术链路。"
        "八个当前使用组合由HGBDT、Ridge和CNN TCN承担，其中叶丝干燥提前60秒CNN TCN在完整验证和一个未见批次上均优于Persistence。"
        "下一阶段的重点不是继续增加模型数量，而是完善独立测试集、模型版本隔离、300秒测试和上线后漂移监测，"
        "使模型精度能够被持续复核并与具体工艺风险对应。"
    )

    add_heading(doc, "技术依据")
    sources = [
        "ml/experiment_engine.py  七算法网络结构 训练 验证 发布与深度模型推理",
        "ml/train_process.py  传统模型因果特征 留一批次验证与全量训练",
        "ml/closed_loop/within_batch.py  10秒网格 滞后 滚动统计与时间切分",
        "ml/closed_loop/model_store.py  模型版本 保存 加载和激活指针",
        "ml/closed_loop/real_data.py  工序识别 目标测点 物理范围和预警容差",
        "ml/service.py  原始批次清洗预测 模型管理 下载与预览接口",
        "ml/models/drying_60s_v20260914-1.json  当前CNN TCN元数据和完整验证结果",
        "ml/data/experiments/exp-20260906-162855-7b43c4.json  七算法实验和发布记录",
        "E盘07230数据/薄板烘丝/07230-4-A-2512-026.xlsx  未见批次独立测试数据",
    ]
    for item in sources:
        add_bullet(doc, item)

    doc.save(OUTPUT_PATH)
    return OUTPUT_PATH


if __name__ == "__main__":
    output = build_document()
    print(output)
