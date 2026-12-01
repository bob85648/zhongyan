# -*- coding: utf-8 -*-
"""
襄阳卷烟厂制丝数据离线入库脚本（M1）。

职责：
1. 四工序过程 Excel 宽表转长表入库（fact_batch / fact_sensor_value）；
2. 成品烟支水分、水分仪修正值台账、车间温湿度入库；
3. 批次链路对齐标记（工序批次是否匹配到成品水分）。

只读原始 Excel，不修改原始文件。

用法示例：
  # 先建表（psql 执行 xiangyang_schema.sql）后，跑松散回潮前 5 个批次样本验证
  python import_xiangyang.py --process 松散回潮 --limit 5 --reset

  # 全量入库
  python import_xiangyang.py --reset
"""
import argparse
import os
import re
import sys
import warnings
from collections import defaultdict

import numpy as np
import pandas as pd
import psycopg2
from psycopg2.extras import execute_values

warnings.filterwarnings("ignore")

# ============ 连接与路径配置 ============
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PG = dict(
    host=os.environ.get("HBZY_DB_HOST", "localhost"),
    port=int(os.environ.get("HBZY_DB_PORT", "5434")),
    dbname=os.environ.get("HBZY_DB_NAME", "hbzy"),
    user=os.environ.get("HBZY_DB_USERNAME", "postgres"),
    password=os.environ.get("HBZY_DB_PASSWORD"),
)
BASE_DATA = os.environ.get("XIANGYANG_RAW_DATA", os.path.join(os.path.dirname(ROOT), "襄阳卷烟厂数据"))
# M2 起：工序明细只从清洗后数据集入库（无效测点已在清洗阶段剔除）
PROC_ROOT = os.path.join(ROOT, "data", "cleaned", "各工艺流程数据")
FINISHED_XLSX = os.path.join(BASE_DATA, "成品烟支水分.xlsx")
METER_XLSX = os.path.join(BASE_DATA, "07230批次水分仪修正值.xlsx")
ENV_XLSX = os.path.join(BASE_DATA, "制丝车间温湿度数据.xlsx")

PROCESS_ORDER = ["松散回潮", "烟片加料", "烟丝加香", "叶丝干燥"]

CATEGORY_RULES = [
    ("水分湿度", ["含水率", "水分", "湿度"]),
    ("温度", ["温度"]),
    ("流量累计", ["流量", "累计量", "累积量", "总量", "秤量"]),
    ("压力", ["压力", "负压"]),
    ("转速频率", ["转速", "频率"]),
    ("阀门开度", ["开度", "风门", "阀"]),
    ("重量数量", ["重量", "数量", "包数", "件数"]),
]

STEADY_FLAGS = {"正常"}
CHUNK = 2000


def classify(name: str) -> str:
    for cat, kws in CATEGORY_RULES:
        if any(k in name for k in kws):
            return cat
    return "其他"


def strip_suffix(col: str, suffix: str) -> str:
    return col[: -len(suffix)] if col.endswith(suffix) else col


def connect():
    password = PG.get("password") or os.environ.get("PGPASSWORD")
    if not password:
        raise RuntimeError("请先设置环境变量 HBZY_DB_PASSWORD（或 PGPASSWORD）后再运行入库脚本。")
    return psycopg2.connect(**{**PG, "password": password})


def reset_tables(conn):
    cur = conn.cursor()
    for t in ["agg_env_daily", "agg_finished_moisture", "agg_batch_metric",
              "fact_batch_link", "fact_env_humidity", "fact_finished_moisture",
              "fact_sensor_value", "fact_batch", "dim_moisture_meter", "dim_metric"]:
        cur.execute(f"TRUNCATE TABLE {t} RESTART IDENTITY CASCADE;")
    conn.commit()
    print("[reset] 已清空事实表、聚合表与测点字典")


def season_of(month: int) -> str:
    if month in (12, 1, 2):
        return "冬"
    if month in (3, 4, 5):
        return "春"
    if month in (6, 7, 8):
        return "夏"
    return "秋"


def parse_year_month(batch_no: str):
    """从批次号 07230-4-A-2510-001 解析 YYMM -> (YYYY-MM, 季节)；解析不到返回 (None, None)。"""
    for tok in str(batch_no).split("-"):
        if len(tok) == 4 and tok.isdigit():
            yy, mm = tok[:2], int(tok[2:])
            if 1 <= mm <= 12:
                return f"20{yy}-{mm:02d}", season_of(mm)
    return None, None


def ensure_processes(conn):
    cur = conn.cursor()
    for pid, name in enumerate(PROCESS_ORDER, start=1):
        cur.execute(
            "INSERT INTO dim_process (id, process_code, process_name, stage_order) VALUES "
            "(%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING;",
            (pid, f"PROC_{pid}", name, pid),
        )
    conn.commit()


def upsert_metrics(conn, process_id: int, metric_names: list) -> dict:
    """返回 metric_name -> metric_id 映射。"""
    cur = conn.cursor()
    mapping = {}
    for seq, name in enumerate(sorted(metric_names), start=1):
        code = f"M{process_id}-{seq:03d}"
        cur.execute(
            "INSERT INTO dim_metric (process_id, metric_code, metric_name, category) "
            "VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (process_id, metric_name) DO UPDATE SET category = EXCLUDED.category "
            "RETURNING id;",
            (process_id, code, name, classify(name)),
        )
        mapping[name] = cur.fetchone()[0]
    conn.commit()
    return mapping


def list_batch_files(process_name: str, limit: int | None):
    pdir = os.path.join(PROC_ROOT, process_name)
    files = []
    for month in sorted(os.listdir(pdir)):
        mpath = os.path.join(pdir, month)
        if not os.path.isdir(mpath):
            continue
        for f in sorted(os.listdir(mpath)):
            if f.lower().endswith(".xlsx"):
                files.append(os.path.join(mpath, f))
    if limit:
        files = files[:limit]
    return files


def import_batch_file(conn, process_id: int, fpath: str, metric_map: dict):
    batch_no = os.path.splitext(os.path.basename(fpath))[0]
    brand_code = batch_no.split("-")[0]
    df = pd.read_excel(fpath)

    time_col = "时间"
    validity_cols = [c for c in df.columns if c.endswith("-有效性")]
    core_cols = [c for c in df.columns
                 if c != time_col and not c.endswith("-有效性") and not c.endswith("-批次")]

    # 有效性列对齐到测点名
    vmap = {strip_suffix(c, "-有效性"): c for c in validity_cols}
    vdf = pd.DataFrame({strip_suffix(c, "-有效性"): df[c] for c in validity_cols})
    vdf.insert(0, time_col, df[time_col])

    # 宽转长
    long_df = df.melt(id_vars=[time_col], value_vars=core_cols,
                      var_name="metric_name", value_name="metric_value")
    long_v = vdf.melt(id_vars=[time_col], value_vars=list(vmap.keys()),
                      var_name="metric_name", value_name="validity_flag")
    long_df = long_df.merge(long_v, on=[time_col, "metric_name"], how="left")

    long_df[time_col] = pd.to_datetime(long_df[time_col], errors="coerce")
    long_df["metric_value"] = pd.to_numeric(long_df["metric_value"], errors="coerce")
    long_df["validity_flag"] = long_df["validity_flag"].astype("object").where(
        long_df["validity_flag"].notna(), None)
    long_df = long_df.dropna(subset=[time_col])

    sample_count = int(df[time_col].notna().sum())
    steady = int((long_df["validity_flag"].isin(STEADY_FLAGS)).sum())
    nonsteady = int((~long_df["validity_flag"].isin(STEADY_FLAGS) & long_df["validity_flag"].notna()).sum())
    missing = int(long_df["metric_value"].isna().sum())

    cur = conn.cursor()
    cur.execute(
        "INSERT INTO fact_batch (batch_no, process_id, brand_code, source_file, start_time, end_time, "
        "sample_count, steady_count, nonsteady_count, missing_count) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (process_id, batch_no) DO UPDATE SET "
        "brand_code=EXCLUDED.brand_code, source_file=EXCLUDED.source_file, start_time=EXCLUDED.start_time, "
        "end_time=EXCLUDED.end_time, sample_count=EXCLUDED.sample_count, steady_count=EXCLUDED.steady_count, "
        "nonsteady_count=EXCLUDED.nonsteady_count, missing_count=EXCLUDED.missing_count;",
        (batch_no, process_id, brand_code, os.path.basename(fpath),
         long_df[time_col].min(), long_df[time_col].max(),
         sample_count, steady, nonsteady, missing),
    )

    # 明细只入库稳态段（料头/料尾/断料/未生产不进正式明细）
    steady_df = long_df[long_df["validity_flag"].isin(STEADY_FLAGS)].copy()
    rows = []
    for r in steady_df.itertuples(index=False):
        rows.append((
            batch_no, process_id, metric_map.get(r.metric_name), r.metric_name,
            getattr(r, time_col), r.metric_value, r.validity_flag, os.path.basename(fpath),
        ))
    for i in range(0, len(rows), CHUNK):
        execute_values(
            cur,
            "INSERT INTO fact_sensor_value (batch_no, process_id, metric_id, metric_name, process_time, "
            "metric_value, validity_flag, source_file) VALUES %s",
            rows[i:i + CHUNK],
        )

    # 批次 × 测点 稳态聚合
    ym, season = parse_year_month(batch_no)
    agg_rows = []
    if not steady_df.empty:
        stat = steady_df.groupby("metric_name")["metric_value"].agg(["count", "min", "mean", "max", "std"])
        miss = long_df[long_df["metric_value"].isna()].groupby("metric_name").size()
        for mname, s in stat.iterrows():
            std = None if pd.isna(s["std"]) else float(s["std"])
            agg_rows.append((
                batch_no, process_id, metric_map.get(mname), mname, brand_code, ym, season,
                int(s["count"]),
                None if pd.isna(s["min"]) else float(s["min"]),
                None if pd.isna(s["mean"]) else float(s["mean"]),
                None if pd.isna(s["max"]) else float(s["max"]),
                std, int(miss.get(mname, 0)),
            ))
    if agg_rows:
        execute_values(
            cur,
            "INSERT INTO agg_batch_metric (batch_no, process_id, metric_id, metric_name, brand_code, "
            "year_month, season, steady_count, steady_min, steady_mean, steady_max, steady_std, missing_count) "
            "VALUES %s ON CONFLICT (batch_no, metric_name) DO UPDATE SET "
            "process_id=EXCLUDED.process_id, metric_id=EXCLUDED.metric_id, brand_code=EXCLUDED.brand_code, "
            "year_month=EXCLUDED.year_month, season=EXCLUDED.season, steady_count=EXCLUDED.steady_count, "
            "steady_min=EXCLUDED.steady_min, steady_mean=EXCLUDED.steady_mean, steady_max=EXCLUDED.steady_max, "
            "steady_std=EXCLUDED.steady_std, missing_count=EXCLUDED.missing_count",
            agg_rows,
        )
    conn.commit()
    return sample_count, len(rows)


def import_finished(conn):
    if not os.path.exists(FINISHED_XLSX):
        print("[skip] 成品水分文件不存在")
        return
    df = pd.read_excel(FINISHED_XLSX)
    df.columns = [c.strip() for c in df.columns]
    df["烟丝批次"] = df["烟丝批次"].astype(str).str.strip()
    df["牌号编码"] = df["牌号编码"].astype(str).str.strip()
    df = df[~df["烟丝批次"].isin(["", "nan", "None"])]
    df = df.drop_duplicates(subset=["牌号编码", "烟丝批次"], keep="first")
    cur = conn.cursor()
    rows = []
    for i, (_, r) in enumerate(df.iterrows(), start=1):
        rows.append((r["牌号编码"], r["烟丝批次"],
                     pd.to_numeric(r.get("含水率"), errors="coerce"), i))
    execute_values(
        cur,
        "INSERT INTO fact_finished_moisture (brand_code, batch_no, moisture, row_no) VALUES %s "
        "ON CONFLICT (brand_code, batch_no) DO UPDATE SET moisture=EXCLUDED.moisture",
        rows,
    )
    conn.commit()
    print(f"[finished] 成品水分入库 {len(rows)} 条")


def import_meter(conn):
    if not os.path.exists(METER_XLSX):
        print("[skip] 修正值台账文件不存在")
        return
    df = pd.read_excel(METER_XLSX)
    df.columns = [c.strip() for c in df.columns]
    df = df.drop_duplicates(subset=["生产单元", "参数下发编码", "修改时间"], keep="first")
    cur = conn.cursor()
    rows = []
    for _, r in df.iterrows():
        rows.append((
            str(r.get("生产单元", "")).strip(),
            str(r.get("参数下发编码", "")).strip(),
            pd.to_numeric(r.get("基准值"), errors="coerce"),
            pd.to_numeric(r.get("修正值"), errors="coerce"),
            str(r.get("状态", "")).strip(),
            pd.to_datetime(r.get("修改时间"), errors="coerce"),
        ))
    execute_values(
        cur,
        "INSERT INTO dim_moisture_meter (production_unit, param_code, baseline_value, adjust_value, status, modified_at) "
        "VALUES %s ON CONFLICT (production_unit, param_code, modified_at) DO NOTHING",
        rows,
    )
    conn.commit()
    print(f"[meter] 修正值台账入库 {len(rows)} 条")


def import_env(conn):
    if not os.path.exists(ENV_XLSX):
        print("[skip] 车间温湿度文件不存在")
        return
    xl = pd.ExcelFile(ENV_XLSX)
    cur = conn.cursor()
    total = 0
    for sheet in xl.sheet_names:
        df = pd.read_excel(xl, sheet)
        df.columns = [c.strip() for c in df.columns]
        if "采集时间" not in df.columns:
            continue
        rows = []
        for _, r in df.iterrows():
            t = pd.to_datetime(r.get("采集时间"), errors="coerce")
            if pd.isna(t):
                continue
            rows.append((sheet, t, pd.to_numeric(r.get("平均温度"), errors="coerce"),
                         pd.to_numeric(r.get("平均湿度"), errors="coerce")))
        execute_values(
            cur,
            "INSERT INTO fact_env_humidity (room_name, collect_time, avg_temp, avg_humidity) VALUES %s",
            rows,
        )
        total += len(rows)
    conn.commit()
    print(f"[env] 车间温湿度入库 {total} 条")


# 成品水分合格带（暂按 YS207 加香后含水率 12.60±0.50%，成品烟支口径待厂方复核）
FINISHED_LOW, FINISHED_HIGH = 12.10, 13.10


def build_finished_agg(conn):
    cur = conn.cursor()
    cur.execute("SELECT brand_code, batch_no, moisture FROM fact_finished_moisture")
    rows = cur.fetchall()
    if not rows:
        return
    df = pd.DataFrame(rows, columns=["brand_code", "batch_no", "moisture"]).dropna(subset=["moisture"])
    parsed = df["batch_no"].apply(lambda x: pd.Series(parse_year_month(x)))
    df["year_month"], df["season"] = parsed[0], parsed[1]
    g = df.groupby(["brand_code", "year_month"], dropna=False)["moisture"].agg(
        ["count", "min", "mean", "max", "std"])
    out_mask = (df["moisture"] < FINISHED_LOW) | (df["moisture"] > FINISHED_HIGH)
    out = df[out_mask].groupby(["brand_code", "year_month"]).size()
    season_map = df.groupby(["brand_code", "year_month"])["season"].first()
    agg_rows = []
    for (brand, ym), s in g.iterrows():
        agg_rows.append((
            brand, ym, season_map.get((brand, ym)), int(s["count"]),
            float(s["min"]), float(s["mean"]), float(s["max"]),
            None if pd.isna(s["std"]) else float(s["std"]),
            int(out.get((brand, ym), 0)),
        ))
    execute_values(
        cur,
        "INSERT INTO agg_finished_moisture (brand_code, year_month, season, batch_count, "
        "moisture_min, moisture_mean, moisture_max, moisture_std, out_of_spec_count) VALUES %s "
        "ON CONFLICT (brand_code, year_month) DO UPDATE SET "
        "season=EXCLUDED.season, batch_count=EXCLUDED.batch_count, moisture_min=EXCLUDED.moisture_min, "
        "moisture_mean=EXCLUDED.moisture_mean, moisture_max=EXCLUDED.moisture_max, "
        "moisture_std=EXCLUDED.moisture_std, out_of_spec_count=EXCLUDED.out_of_spec_count",
        agg_rows,
    )
    conn.commit()
    print(f"[agg] 成品水分聚合 {len(agg_rows)} 组")


def build_env_daily(conn):
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO agg_env_daily (room_name, day, temp_mean, temp_min, temp_max, "
        "humidity_mean, humidity_min, humidity_max, sample_count) "
        "SELECT room_name, collect_time::date, avg(avg_temp), min(avg_temp), max(avg_temp), "
        "avg(avg_humidity), min(avg_humidity), max(avg_humidity), count(*) "
        "FROM fact_env_humidity GROUP BY room_name, collect_time::date "
        "ON CONFLICT (room_name, day) DO UPDATE SET "
        "temp_mean=EXCLUDED.temp_mean, temp_min=EXCLUDED.temp_min, temp_max=EXCLUDED.temp_max, "
        "humidity_mean=EXCLUDED.humidity_mean, humidity_min=EXCLUDED.humidity_min, "
        "humidity_max=EXCLUDED.humidity_max, sample_count=EXCLUDED.sample_count"
    )
    conn.commit()
    print(f"[agg] 环境日聚合 {cur.rowcount} 组")


def link_batches(conn):
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT batch_no FROM fact_finished_moisture")
    finished = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT batch_no, process_id FROM fact_batch")
    rows = [(b, p, b in finished) for b, p in cur.fetchall()]
    execute_values(
        cur,
        "INSERT INTO fact_batch_link (batch_no, process_id, matched_finished) VALUES %s "
        "ON CONFLICT (batch_no, process_id) DO UPDATE SET matched_finished=EXCLUDED.matched_finished",
        rows,
    )
    conn.commit()
    matched = sum(1 for _, _, m in rows if m)
    print(f"[link] 批次链路对齐 {len(rows)} 条，匹配到成品水分 {matched} 条")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--process", help="只导入指定工序名称")
    ap.add_argument("--limit", type=int, default=None, help="每工序最多导入批次文件数")
    ap.add_argument("--reset", action="store_true", help="入库前清空事实表与测点字典")
    args = ap.parse_args()

    conn = connect()
    if args.reset:
        reset_tables(conn)
    ensure_processes(conn)

    targets = [args.process] if args.process else PROCESS_ORDER
    for pid, proc in enumerate(PROCESS_ORDER, start=1):
        if proc not in targets:
            continue
        files = list_batch_files(proc, args.limit)
        if not files:
            continue
        # 先扫描本工序全部列名，建立测点字典
        metric_names = set()
        for f in files:
            head = pd.read_excel(f, nrows=1)
            metric_names.update(c for c in head.columns
                                if c != "时间" and not c.endswith("-有效性") and not c.endswith("-批次"))
        metric_map = upsert_metrics(conn, pid, sorted(metric_names))

        total_rows = 0
        for f in files:
            sample, rows = import_batch_file(conn, pid, f, metric_map)
            total_rows += rows
        print(f"[{proc}] 批次 {len(files)} 个，时序明细 {total_rows} 行")

    import_finished(conn)
    import_meter(conn)
    import_env(conn)
    link_batches(conn)
    build_finished_agg(conn)
    build_env_daily(conn)
    conn.close()
    print("入库完成。")


if __name__ == "__main__":
    sys.exit(main())
