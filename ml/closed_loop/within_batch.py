"""
文件名称：within_batch
文件说明：批次内时序预测模块。面向真实批次数据（批次数量尚少、跨批次建模不可行阶段），
以"t 时刻工况预测 t+h 时刻出口含水率"为任务构建因果特征（滞后、滑窗统计、趋势），
按时间顺序切分训练/评估段，对比 persistence 基线与 Ridge / HGBDT，量化不同预测时域
下的模型技能。该任务对应实时预警场景：预测值与实际值的偏差即过程异常信号。
主要职责：
1. 在规整 10 秒网格上构造严格因果的滞后/滑窗特征（仅使用 t 及更早信息）。
2. 构造 t+h 预测样本对，仅保留目标未来值真实存在的时刻。
3. 时间顺序 70/30 切分，输出各算法 MAE/RMSE 与相对 persistence 的技能分。
开发者：czd
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .models import evaluate, model_zoo

STEP_SECONDS = 10
TRAIN_RATIO = 0.7
# 特征滞后与滑窗（单位：步，1 步 = 10 秒）
TARGET_LAGS = (1, 3, 6, 12)
ROLL_WINDOW = 6
DRIVER_ROLL = 6
MAX_NAN_RATIO = 0.4


@dataclass
class HorizonResult:
    """单（工序, 时域）的评估结果。"""

    horizon_steps: int
    n_train: int
    n_eval: int
    metrics: dict[str, dict[str, float]]  # algo -> {mae, rmse, r2, skill}
    eval_frame: pd.DataFrame  # index=时间, columns=[y_true, persistence, ridge, hgbdt]


def build_features(
    segment: pd.DataFrame, target: str
) -> tuple[pd.DataFrame, pd.Series]:
    """在规整 10 秒网格上构造因果特征。返回（特征表, 目标当前值序列）。"""
    grid = segment.reindex(
        pd.date_range(segment.index.min(), segment.index.max(), freq=f"{STEP_SECONDS}s")
    )
    y = grid[target]

    feats = pd.DataFrame(index=grid.index)
    feats["y_now"] = y
    for lag in TARGET_LAGS:
        feats[f"y_lag{lag}"] = y.shift(lag)
    roll = y.rolling(ROLL_WINDOW, min_periods=3)
    feats["y_rmean"] = roll.mean()
    feats["y_rstd"] = roll.std()
    feats["y_trend"] = y - y.shift(ROLL_WINDOW)

    drivers = [c for c in grid.columns if c != target]
    for col in drivers:
        series = grid[col]
        if series.notna().mean() < 1.0 - MAX_NAN_RATIO:
            continue
        feats[f"d_{col}"] = series
        feats[f"d_{col}_rmean"] = series.rolling(DRIVER_ROLL, min_periods=3).mean()

    return feats, y


def build_invariant_features(
    segment: pd.DataFrame, target: str
) -> tuple[pd.DataFrame, pd.Series]:
    """构造水平不变式因果特征（跨批次模型专用）。

    目标特征全部差分化，驱动特征取"当前值 - 滑窗均值"异常量，不保留绝对水平，
    从而消除批次间稳态水平差异；y_now 列仅用于增量重构，不作为模型输入。
    """
    raw, y = build_features(segment, target)
    feats = pd.DataFrame(index=raw.index)
    feats["y_now"] = raw["y_now"]
    for col in raw.columns:
        if col.startswith("y_lag"):
            feats[f"dy_{col[5:]}"] = raw["y_now"] - raw[col]
    feats["y_rstd"] = raw["y_rstd"]
    feats["y_trend"] = raw["y_trend"]
    for col in raw.columns:
        if col.startswith("d_") and not col.endswith("_rmean"):
            rmean = f"{col}_rmean"
            if rmean in raw.columns:
                feats[f"a_{col[2:]}"] = raw[col] - raw[rmean]
    return feats, y


def evaluate_horizon(
    segment: pd.DataFrame, target: str, horizon_steps: int
) -> HorizonResult | None:
    """构造 t+h 样本对并按时间顺序切分评估。样本不足时返回 None。"""
    feats, y = build_features(segment, target)
    y_future = y.shift(-horizon_steps)

    data = feats.copy()
    data["__y_future"] = y_future
    data = data.dropna()
    if len(data) < 120:
        return None

    split = int(len(data) * TRAIN_RATIO)
    train, test = data.iloc[:split], data.iloc[split:]
    feat_cols = [c for c in data.columns if c != "__y_future"]

    eval_frame = pd.DataFrame(index=test.index)
    eval_frame["y_true"] = test["__y_future"]
    # persistence 基线：认为 h 步后仍是当前值
    eval_frame["persistence"] = test["y_now"]

    metrics: dict[str, dict[str, float]] = {
        "persistence": evaluate(
            eval_frame["y_true"].to_numpy(), eval_frame["persistence"].to_numpy()
        )
    }
    for algo, model in model_zoo().items():
        if algo == "naive_mean":
            continue
        model.fit(train[feat_cols], train["__y_future"])
        pred = model.predict(test[feat_cols])
        eval_frame[algo] = pred
        metrics[algo] = evaluate(eval_frame["y_true"].to_numpy(), pred)

    persistence_mae = metrics["persistence"]["mae"]
    for algo in metrics:
        metrics[algo]["skill"] = (
            1.0 - metrics[algo]["mae"] / persistence_mae if persistence_mae > 0 else 0.0
        )

    return HorizonResult(
        horizon_steps=horizon_steps,
        n_train=len(train),
        n_eval=len(test),
        metrics=metrics,
        eval_frame=eval_frame,
    )
