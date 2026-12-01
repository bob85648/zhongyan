# -*- coding: utf-8 -*-
"""
数据清洗：在不动原始副本的前提下，生成目录结构相同的「清洗后数据集」。

剔除规则：
1. 名称规则：水分仪修正值占位列、跨工序水分预测占位列、条码/均匀性列；
   （A回潮预测加水量属于加水量信号，保留）
2. 数据规则：整列全空，或整列全为 0 / 单一恒定值 → 判为无效测点剔除。
3. 恒定非零列保留，但在报告中标注「恒定设定值待复核」。

原始目录：襄阳卷烟厂数据/襄阳卷烟厂各工艺流程数据
清洗目录：zhongyan/data/cleaned/各工艺流程数据（工序/月份/批次 目录结构与原始一致）

用法：
  python clean_dataset.py --process 松散回潮 --limit 5
  python clean_dataset.py            # 四工序全量
"""
import argparse
import os
import sys
import warnings

import pandas as pd

warnings.filterwarnings("ignore")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BASE_DATA = os.environ.get("XIANGYANG_RAW_DATA", os.path.join(os.path.dirname(ROOT), "襄阳卷烟厂数据"))
PROC_ROOT = os.path.join(BASE_DATA, "襄阳卷烟厂各工艺流程数据")
CLEAN_ROOT = os.path.join(ROOT, "data", "cleaned", "各工艺流程数据")
REPORT_CSV = os.path.join(ROOT, "data", "cleaned", "clean_report.csv")

PROCESS_ORDER = ["松散回潮", "烟片加料", "烟丝加香", "叶丝干燥"]

# 名称规则剔除：返回命中原因，未命中返回 None
def name_rule_reason(name: str):
    if "修正值" in name:
        return "修正值占位列（真实修正值在台账表）"
    if ("预测值" in name or "水分预测" in name or "入口水分预测" in name) and "加水量" not in name:
        return "跨工序水分预测占位列"
    if "条码" in name or "均匀性" in name:
        return "条码/均匀性无效列"
    return None


def core_and_aux(cols):
    core, valid_map, batch_map = [], {}, {}
    for c in cols:
        if c == "时间":
            continue
        if c.endswith("-有效性"):
            valid_map[strip_suffix(c, "-有效性")] = c
        elif c.endswith("-批次"):
            batch_map[strip_suffix(c, "-批次")] = c
        else:
            core.append(c)
    return core, valid_map, batch_map


def strip_suffix(col, suffix):
    return col[: -len(suffix)] if col.endswith(suffix) else col


def list_files(proc, limit):
    pdir = os.path.join(PROC_ROOT, proc)
    files = []
    for month in sorted(os.listdir(pdir)):
        mpath = os.path.join(pdir, month)
        if not os.path.isdir(mpath):
            continue
        for f in sorted(os.listdir(mpath)):
            if f.lower().endswith(".xlsx"):
                files.append(os.path.join(mpath, f))
    return files[:limit] if limit else files


def profile_files(proc, files):
    """返回每测点统计：nonnull / zero / uniq 样本集合。"""
    stats = {}
    for f in files:
        df = pd.read_excel(f)
        core, _, _ = core_and_aux(df.columns)
        for col in core:
            s = pd.to_numeric(df[col], errors="coerce")
            st = stats.setdefault(col, {"nonnull": 0, "zero": 0, "uniq": set()})
            valid = s.dropna()
            st["nonnull"] += len(valid)
            st["zero"] += int((valid == 0).sum())
            for v in valid.unique()[:50]:
                st["uniq"].add(float(v))
    return stats


def decide_keep(col, stats):
    """返回 (是否保留, 原因)。"""
    reason = name_rule_reason(col)
    if reason:
        return False, reason
    st = stats[col]
    if st["nonnull"] == 0:
        return False, "整列全空"
    if len(st["uniq"]) <= 1 and st["zero"] == st["nonnull"]:
        return False, "整列全 0 / 恒定零值"
    if len(st["uniq"]) <= 1:
        return True, "恒定设定值待复核"
    return True, "有效测点"


def write_cleaned(proc, files, keep_cols, valid_map, batch_map):
    for f in files:
        df = pd.read_excel(f)
        keep = ["时间"]
        for m in keep_cols:
            keep.append(m)
            if m in valid_map:
                keep.append(valid_map[m])
            if m in batch_map:
                keep.append(batch_map[m])
        keep = [c for c in keep if c in df.columns]
        rel = os.path.relpath(f, PROC_ROOT)
        out_path = os.path.join(CLEAN_ROOT, rel)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        df[keep].to_excel(out_path, index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--process", help="只清洗指定工序")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    targets = [args.process] if args.process else PROCESS_ORDER
    report_rows = []

    for proc in targets:
        files = list_files(proc, args.limit)
        if not files:
            continue
        stats = profile_files(proc, files)
        keep_cols = []
        for col in sorted(stats):
            keep, reason = decide_keep(col, stats)
            report_rows.append({
                "工序": proc, "测点": col, "是否保留": "保留" if keep else "剔除",
                "原因": reason, "非空数": stats[col]["nonnull"],
                "零值数": stats[col]["zero"], "唯一值数(样本)": len(stats[col]["uniq"]),
            })
            if keep:
                keep_cols.append(col)
        sample_df = pd.read_excel(files[0], nrows=1)
        _, valid_map, batch_map = core_and_aux(sample_df.columns)
        write_cleaned(proc, files, keep_cols, valid_map, batch_map)
        removed = sum(1 for r in report_rows if r["工序"] == proc and r["是否保留"] == "剔除")
        print(f"[{proc}] 批次 {len(files)}，测点 {len(stats)}，保留 {len(keep_cols)}，剔除 {removed}")

    os.makedirs(os.path.dirname(REPORT_CSV), exist_ok=True)
    pd.DataFrame(report_rows).to_csv(REPORT_CSV, index=False, encoding="utf-8-sig")
    print(f"\n清洗报告: {REPORT_CSV}")
    print(f"清洗目录: {CLEAN_ROOT}")


if __name__ == "__main__":
    sys.exit(main())
