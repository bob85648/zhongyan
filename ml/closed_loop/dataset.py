"""
文件名称：dataset
文件说明：闭环建模数据处理模块，对应实施方案中的数据清洗与标准化处理环节。将分钟级
长表数据经过缺失值填充、MAD 离群点剔除、批次内插值后，聚合为批次级特征表（控制量
均值/波动/趋势 + 入口状态 + 环境条件），并按批次时间顺序划分训练/验证/测试集，
杜绝未来批次信息泄漏到训练集。
主要职责：
1. 数据清洗：MAD 离群点剔除 -> 缺失标记 -> 批次内时间插值。
2. 批次级特征构建：每个工序生成控制量统计特征、入口特征、环境特征与出口目标值。
3. 按批次时间顺序划分数据集（默认 60/20/20），返回工序级特征表字典。
开发者：czd
"""

import numpy as np
import pandas as pd

from .process_chain import CHAIN

# MAD 离群点判定倍数（约等价于 4.5 个标准差，保守剔除明显尖刺）
MAD_THRESHOLD = 6.0


def clean_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """按（工序, 变量）分组做 MAD 离群点剔除，再按批次做时间插值补缺。"""
    df = frame.copy()

    group_keys = [df["stage"], df["variable"]]
    median = df.groupby(group_keys)["value"].transform("median")
    abs_dev = (df["value"] - median).abs()
    mad = abs_dev.groupby(group_keys).transform("median").replace(0.0, np.nan)
    robust_z = 0.6745 * abs_dev / mad
    df.loc[robust_z > MAD_THRESHOLD, "value"] = np.nan

    df = df.sort_values(["batch_no", "stage", "variable", "minute"])
    df["value"] = df.groupby(["batch_no", "stage", "variable"])["value"].transform(
        lambda s: s.interpolate(method="linear", limit_direction="both")
    )
    return df.reset_index(drop=True)


def _slope(series: pd.Series) -> float:
    """批次内变量的线性趋势斜率（单位：值/分钟），刻画批次内漂移。"""
    y = series.to_numpy(dtype=float)
    if len(y) < 3 or np.all(np.isnan(y)):
        return 0.0
    x = np.arange(len(y), dtype=float)
    mask = ~np.isnan(y)
    if mask.sum() < 3:
        return 0.0
    coef = np.polyfit(x[mask], y[mask], 1)
    return float(coef[0])


def build_stage_tables(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """将清洗后的长表聚合为每个工序的批次级特征表。

    行索引为 batch_index（时间顺序），列包含：
    - ctrl_<name>_mean / _std / _slope：控制量统计特征
    - in_moisture_mean / in_moisture_std / in_temp_mean：入口状态特征
    - amb_temp / amb_rh：环境特征
    - target_out_moisture / target_out_temp：出口目标（批次均值）
    """
    tables: dict[str, pd.DataFrame] = {}
    for stage in CHAIN:
        sub = frame[frame["stage"] == stage.key]
        pivot_rows: list[dict[str, float]] = []
        for batch_index, batch_group in sub.groupby("batch_index"):
            row: dict[str, float] = {"batch_index": int(batch_index)}
            row["amb_temp"] = float(batch_group["amb_temp"].iloc[0])
            row["amb_rh"] = float(batch_group["amb_rh"].iloc[0])
            for variable, var_group in batch_group.groupby("variable"):
                values = var_group.sort_values("minute")["value"]
                if variable.startswith("ctrl_"):
                    row[f"{variable}_mean"] = float(values.mean())
                    row[f"{variable}_std"] = float(values.std())
                    row[f"{variable}_slope"] = _slope(values)
                elif variable == "in_moisture":
                    row["in_moisture_mean"] = float(values.mean())
                    row["in_moisture_std"] = float(values.std())
                elif variable == "in_temp":
                    row["in_temp_mean"] = float(values.mean())
                elif variable == "out_moisture":
                    row["target_out_moisture"] = float(values.mean())
                elif variable == "out_temp":
                    row["target_out_temp"] = float(values.mean())
            pivot_rows.append(row)
        table = pd.DataFrame(pivot_rows).set_index("batch_index").sort_index()
        tables[stage.key] = table
    return tables


def feature_columns(table: pd.DataFrame) -> list[str]:
    """特征列 = 除目标列以外的全部列。"""
    return [c for c in table.columns if not c.startswith("target_")]


def target_columns(table: pd.DataFrame) -> list[str]:
    return [c for c in table.columns if c.startswith("target_")]


def chrono_split(
    table: pd.DataFrame, train_ratio: float = 0.6, val_ratio: float = 0.2
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """按批次时间顺序划分数据集，避免随机划分引入的未来信息泄漏。"""
    n = len(table)
    train_end = int(n * train_ratio)
    val_end = int(n * (train_ratio + val_ratio))
    return (
        table.iloc[:train_end],
        table.iloc[train_end:val_end],
        table.iloc[val_end:],
    )
