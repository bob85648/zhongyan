# -*- coding: utf-8 -*-
"""
M0 只读盘点脚本：遍历四道工序批次 Excel，生成文件清单与测点字典。
只读原始文件，不做任何修改；产物输出到 zhongyan/data/inventory。
"""
import csv
import os
import re
import sys
import warnings
from collections import defaultdict

import openpyxl

warnings.filterwarnings("ignore")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BASE = os.environ.get("XIANGYANG_RAW_DATA", os.path.join(os.path.dirname(ROOT), "襄阳卷烟厂数据"))
PROC_DIR = os.path.join(BASE, "襄阳卷烟厂各工艺流程数据")
OUT_DIR = os.path.join(ROOT, "data", "inventory")

PROCESS_MAP = {
    "松散回潮": "松散回潮",
    "烟片加料": "烟片加料",
    "烟丝加香": "烟丝加香",
    "叶丝干燥": "叶丝干燥",
}

# 测点类别按关键词归类（按优先级顺序匹配）
CATEGORY_RULES = [
    ("水分湿度", ["含水率", "水分", "湿度"]),
    ("温度", ["温度"]),
    ("流量累计", ["流量", "累计量", "累积量", "总量", "秤量"]),
    ("压力", ["压力", "负压"]),
    ("转速频率", ["转速", "频率", "转速"]),
    ("阀门开度", ["开度", "风门", "阀"]),
    ("重量数量", ["重量", "数量", "包数", "件数"]),
]


def classify_metric(name: str) -> str:
    for cat, kws in CATEGORY_RULES:
        if any(k in name for k in kws):
            return cat
    return "其他"


def clean_metric(col: str) -> str:
    for suffix in ("-有效性", "-批次"):
        if col.endswith(suffix):
            return col[: -len(suffix)]
    return col


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    file_rows = []
    metric_set = {}  # (process, metric_name) -> category

    for dir_name, proc_name in PROCESS_MAP.items():
        proc_path = os.path.join(PROC_DIR, dir_name)
        if not os.path.isdir(proc_path):
            print(f"[跳过] 目录不存在: {proc_path}")
            continue
        for month in sorted(os.listdir(proc_path)):
            month_path = os.path.join(proc_path, month)
            if not os.path.isdir(month_path):
                continue
            for fname in sorted(os.listdir(month_path)):
                if not fname.lower().endswith(".xlsx"):
                    continue
                fpath = os.path.join(month_path, fname)
                stem = os.path.splitext(fname)[0]
                try:
                    wb = openpyxl.load_workbook(fpath, read_only=True, data_only=True)
                    ws = wb[wb.sheetnames[0]]
                    max_row = ws.max_row or 0
                    max_col = ws.max_column or 0
                    header = [str(c.value).strip() if c.value is not None else "" for c in next(ws.iter_rows(min_row=1, max_row=1))]
                    core = []
                    for col in header:
                        if not col or col == "时间":
                            continue
                        m = clean_metric(col)
                        if m not in core:
                            core.append(m)
                    for m in core:
                        metric_set.setdefault((proc_name, m), classify_metric(m))
                    file_rows.append({
                        "工序": proc_name,
                        "月份目录": month,
                        "批次号": stem,
                        "文件名": fname,
                        "列数": max_col,
                        "核心测点数": len(core),
                        "数据行数": max_row,
                    })
                    wb.close()
                except Exception as e:
                    file_rows.append({
                        "工序": proc_name,
                        "月份目录": month,
                        "批次号": stem,
                        "文件名": fname,
                        "列数": "",
                        "核心测点数": "",
                        "数据行数": "",
                        "读取错误": str(e)[:200],
                    })

    # 文件清单
    inv_path = os.path.join(OUT_DIR, "file_inventory.csv")
    with open(inv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["工序", "月份目录", "批次号", "文件名", "列数", "核心测点数", "数据行数", "读取错误"])
        writer.writeheader()
        for r in file_rows:
            writer.writerow({k: r.get(k, "") for k in writer.fieldnames})

    # 测点字典
    dict_path = os.path.join(OUT_DIR, "metric_dictionary.csv")
    with open(dict_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["工序", "测点中文名", "测点类别"])
        for (proc, metric), cat in sorted(metric_set.items()):
            writer.writerow([proc, metric, cat])

    # 汇总输出
    by_proc = defaultdict(int)
    for r in file_rows:
        by_proc[r["工序"]] += 1
    print("=== 文件清单汇总 ===")
    for proc, cnt in by_proc.items():
        print(f"  {proc}: {cnt} 个批次文件")
    print(f"  合计: {len(file_rows)}")
    print(f"=== 测点字典 ===")
    print(f"  去重测点条目: {len(metric_set)}")
    print(f"清单文件: {inv_path}")
    print(f"字典文件: {dict_path}")


if __name__ == "__main__":
    sys.exit(main())
