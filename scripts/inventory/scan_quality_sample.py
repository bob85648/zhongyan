# -*- coding: utf-8 -*-
"""
M0 抽样质量初查：每个工序抽 3 个批次，统计核心测点的缺失率、零值率、唯一值数，
并汇总有效性标记分布；全量质量检查在 M1 清洗阶段落地。只读原始文件。
"""
import csv
import os
import warnings
from collections import Counter, defaultdict

import pandas as pd

warnings.filterwarnings("ignore")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BASE_DATA = os.environ.get("XIANGYANG_RAW_DATA", os.path.join(os.path.dirname(ROOT), "襄阳卷烟厂数据"))
BASE = os.path.join(BASE_DATA, "襄阳卷烟厂各工艺流程数据")
OUT_DIR = os.path.join(ROOT, "data", "inventory")
SAMPLE_PER_PROC = 3

PROCESS_DIRS = ["松散回潮", "烟片加料", "烟丝加香", "叶丝干燥"]


def core_metrics(cols):
    core = []
    for c in cols:
        if c == "时间":
            continue
        for s in ("-有效性", "-批次"):
            if c.endswith(s):
                break
        else:
            core.append(c)
    return core


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    rows = []
    validity_summary = defaultdict(Counter)

    for proc in PROCESS_DIRS:
        pdir = os.path.join(BASE, proc)
        files = []
        for month in sorted(os.listdir(pdir)):
            mpath = os.path.join(pdir, month)
            if not os.path.isdir(mpath):
                continue
            for f in sorted(os.listdir(mpath)):
                if f.lower().endswith(".xlsx"):
                    files.append(os.path.join(mpath, f))
        sample = files[:SAMPLE_PER_PROC]
        for fpath in sample:
            df = pd.read_excel(fpath)
            core = core_metrics(df.columns)
            validity_cols = [c for c in df.columns if c.endswith("-有效性")]
            for vc in validity_cols:
                validity_summary[proc].update(df[vc].dropna().astype(str).tolist())
            for m in core:
                s = pd.to_numeric(df[m], errors="coerce")
                rows.append({
                    "工序": proc,
                    "批次号": os.path.splitext(os.path.basename(fpath))[0],
                    "测点": m,
                    "样本行数": len(s),
                    "缺失率": round(float(s.isna().mean()), 4),
                    "零值率": round(float((s == 0).mean()), 4),
                    "唯一值数": int(s.nunique()),
                    "最小值": None if s.dropna().empty else round(float(s.min()), 3),
                    "最大值": None if s.dropna().empty else round(float(s.max()), 3),
                })

    out = os.path.join(OUT_DIR, "quality_sample.csv")
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("=== 抽样有效性标记分布（各工序合并） ===")
    for proc, cnt in validity_summary.items():
        total = sum(cnt.values())
        top = ", ".join(f"{k}:{v}({v/total:.1%})" for k, v in cnt.most_common(6))
        print(f"  {proc}  共 {total} 行  {top}")

    dfq = pd.DataFrame(rows)
    print("\n=== 测点缺失率概览 ===")
    print(dfq.groupby("工序")["缺失率"].agg(["mean", "max"]).round(4).to_string())
    print("\n=== 疑似无效测点（唯一值<=1 且 非空） ===")
    const = dfq[(dfq["唯一值数"] <= 1)]
    if len(const):
        print(const[["工序", "批次号", "测点", "唯一值数", "零值率"]].to_string(index=False))
    else:
        print("  抽样批次中未发现全恒定测点")
    print(f"\n明细: {out}")


if __name__ == "__main__":
    main()
