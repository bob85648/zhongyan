"""统一七算法比较、完整验证、发布及深度模型推理。"""

from __future__ import annotations

import math
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml.closed_loop.model_store import load_latest, save_model, save_torch_model, set_active_model
from ml.closed_loop.real_data import PROCESS_SPECS, load_directory, normal_segment
from ml.train_process import build_batch_samples
from ml.experiment_store import ARCHIVE_DIR, read_state, update_state

LOOKBACK = 64
MIN_SAMPLES = 200
DEEP_ALGORITHMS = ("dlinear", "gru", "cnn_tcn", "patchtst")
ALL_ALGORITHMS = ("persistence", "ridge", "hgbdt", *DEEP_ALGORITHMS)


def _torch():
    import torch
    import torch.nn as nn
    return torch, nn


def build_deep_model(algo: str):
    torch, nn = _torch()

    class DLinear(nn.Module):
        def __init__(self):
            super().__init__()
            self.linear = nn.Linear(LOOKBACK, 1)

        def forward(self, x):
            return self.linear(x).squeeze(-1)

    class GRUModel(nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(1, 64, batch_first=True)
            self.head = nn.Linear(64, 1)

        def forward(self, x):
            out, _ = self.gru(x.unsqueeze(-1))
            return self.head(out[:, -1]).squeeze(-1)

    class CNNModel(nn.Module):
        def __init__(self):
            super().__init__()
            self.net = nn.Sequential(
                nn.Conv1d(1, 32, 5, padding=4, dilation=2), nn.ReLU(),
                nn.Conv1d(32, 32, 5, padding=8, dilation=4), nn.ReLU(),
                nn.AdaptiveAvgPool1d(8), nn.Flatten(), nn.Linear(32 * 8, 1),
            )

        def forward(self, x):
            return self.net(x.unsqueeze(1)).squeeze(-1)

    class PatchTST(nn.Module):
        def __init__(self):
            super().__init__()
            patch_len, d_model = 8, 64
            n_patch = LOOKBACK // patch_len
            self.proj = nn.Linear(patch_len, d_model)
            self.pos = nn.Parameter(torch.zeros(1, n_patch, d_model))
            layer = nn.TransformerEncoderLayer(
                d_model=d_model, nhead=4, dim_feedforward=128, dropout=0.1,
                batch_first=True, norm_first=True,
            )
            self.encoder = nn.TransformerEncoder(layer, num_layers=2)
            self.head = nn.Linear(n_patch * d_model, 1)
            self.patch_len = patch_len

        def forward(self, x):
            tokens = self.proj(x.unfold(1, self.patch_len, self.patch_len)) + self.pos
            return self.head(self.encoder(tokens).flatten(1)).squeeze(-1)

    factories = {"dlinear": DLinear, "gru": GRUModel, "cnn_tcn": CNNModel, "patchtst": PatchTST}
    if algo not in factories:
        raise ValueError(f"未知深度算法: {algo}")
    return factories[algo]()


def _windows(segment: pd.DataFrame, target: str, horizon_steps: int):
    grid = segment.reindex(pd.date_range(segment.index.min(), segment.index.max(), freq="10s"))
    values = grid[target].to_numpy(dtype=np.float64)
    xs, deltas, nows, indexes = [], [], [], []
    for pos in range(LOOKBACK - 1, len(values) - horizon_steps):
        window = values[pos - LOOKBACK + 1: pos + 1]
        future = values[pos + horizon_steps]
        if np.isnan(window).any() or np.isnan(future):
            continue
        xs.append(window - window[-1])
        deltas.append(future - window[-1])
        nows.append(window[-1])
        indexes.append(grid.index[pos])
    return (
        np.asarray(xs, np.float32), np.asarray(deltas, np.float32),
        np.asarray(nows, np.float64), pd.DatetimeIndex(indexes),
    )


def _prepare(process_key: str, horizon_seconds: int):
    horizon_steps = horizon_seconds // 10
    datasets = [
        data for data in load_directory(ARCHIVE_DIR / process_key)
        if data.spec.key == process_key
    ]
    prepared, skipped = {}, []
    for data in datasets:
        segment = normal_segment(data)
        frame = build_batch_samples(data, horizon_steps)
        x, delta, now, indexes = _windows(segment, data.spec.target, horizon_steps)
        if frame is None or len(x) < MIN_SAMPLES:
            skipped.append({"batchNo": data.batch_no, "reason": "共同有效样本不足 200"})
            continue
        positions = {timestamp: index for index, timestamp in enumerate(indexes)}
        common = frame.index.intersection(indexes)
        if len(common) < MIN_SAMPLES:
            skipped.append({"batchNo": data.batch_no, "reason": "算法共同测试时间点不足 200"})
            continue
        selected = np.asarray([positions[timestamp] for timestamp in common])
        prepared[data.batch_no] = {
            "x": x[selected], "delta": delta[selected], "now": now[selected],
            "frame": frame.loc[common].copy(), "index": common,
        }
    if len(prepared) < 2:
        raise ValueError(f"清洗后有效批次不足 2 个；跳过详情: {skipped}")
    return prepared, skipped


def _classic_model(algo: str):
    if algo == "ridge":
        return Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scaler", StandardScaler()), ("model", Ridge(alpha=1.0)),
        ])
    if algo == "hgbdt":
        return HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, random_state=0)
    raise ValueError(algo)


def _train_deep(algo: str, x_train: np.ndarray, y_train: np.ndarray, epochs: int,
                epoch_callback: Callable[[int], None] | None = None):
    torch, nn = _torch()
    torch.manual_seed(42)
    np.random.seed(42)
    scale = float(np.std(x_train)) or 1.0
    model = build_deep_model(algo)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.L1Loss()
    inputs = torch.from_numpy(x_train / scale)
    targets = torch.from_numpy(y_train)
    model.train()
    for epoch in range(epochs):
        for start in range(0, len(inputs), 256):
            batch = slice(start, start + 256)
            optimizer.zero_grad()
            loss = loss_fn(model(inputs[batch]), targets[batch])
            loss.backward()
            optimizer.step()
        if epoch_callback:
            epoch_callback(epoch + 1)
    model.eval()
    return model, scale


def _metrics(pred: np.ndarray, truth: np.ndarray) -> tuple[float, float]:
    errors = pred - truth
    return float(np.mean(np.abs(errors))), float(np.sqrt(np.mean(errors ** 2)))


def _folds(batches: list[str], full: bool) -> list[str]:
    if full or len(batches) <= 3:
        return batches
    indexes = np.linspace(0, len(batches) - 1, 3, dtype=int)
    return [batches[index] for index in indexes]


def _check_cancel(experiment_id: str) -> None:
    if read_state(experiment_id).get("cancelRequested"):
        raise InterruptedError("任务已取消")


def run_tournament(experiment_id: str, full_validation: bool = False,
                   algorithms: tuple[str, ...] | None = None) -> dict:
    state = read_state(experiment_id)
    process_key, horizon = state["processKey"], int(state["horizonSeconds"])
    prepared, skipped = _prepare(process_key, horizon)
    batches = sorted(prepared)
    held_out = _folds(batches, full_validation)
    algorithms = algorithms or ALL_ALGORITHMS
    total = len(held_out) * len(algorithms)
    completed = 0
    fold_rows, errors = [], {}
    update_state(experiment_id, totalFolds=len(held_out), totalEpochs=6,
                 stage="按相同批次和时间点进行交叉验证")

    for fold_index, hold in enumerate(held_out, 1):
        train_keys = [key for key in batches if key != hold]
        test = prepared[hold]
        x_train = np.concatenate([prepared[key]["x"] for key in train_keys])
        delta_train = np.concatenate([prepared[key]["delta"] for key in train_keys])
        truth = test["now"] + test["delta"]
        train_frames = [prepared[key]["frame"] for key in train_keys]
        train_frame = pd.concat(train_frames)
        feature_columns = sorted(set().union(*(set(frame.columns) for frame in train_frames))
                                 - {"__y_delta", "y_now"})
        for algo in algorithms:
            _check_cancel(experiment_id)
            started = time.perf_counter()
            update_state(experiment_id, currentAlgorithm=algo, currentFold=fold_index,
                         currentEpoch=0, stage=f"验证批次 {hold}")
            try:
                if algo == "persistence":
                    pred = test["now"]
                elif algo in ("ridge", "hgbdt"):
                    model = _classic_model(algo)
                    model.fit(train_frame.reindex(columns=feature_columns), train_frame["__y_delta"])
                    delta_pred = model.predict(test["frame"].reindex(columns=feature_columns))
                    pred = test["now"] + delta_pred
                else:
                    def epoch_progress(epoch: int) -> None:
                        _check_cancel(experiment_id)
                        update_state(experiment_id, currentEpoch=epoch)
                    model, scale = _train_deep(algo, x_train, delta_train, 6, epoch_progress)
                    torch, _ = _torch()
                    with torch.no_grad():
                        delta_pred = model(torch.from_numpy(test["x"] / scale)).cpu().numpy()
                    pred = test["now"] + delta_pred
                mae, rmse = _metrics(np.asarray(pred), truth)
                fold_rows.append({
                    "heldOut": hold, "algorithm": algo, "samples": len(truth),
                    "mae": mae, "rmse": rmse, "seconds": round(time.perf_counter() - started, 2),
                })
            except InterruptedError:
                raise
            except Exception as exc:
                errors.setdefault(algo, str(exc))
            completed += 1
            update_state(experiment_id, progressPct=round(completed / total * 100, 1))

    valid_algorithms = [algo for algo in algorithms if algo not in errors]
    grouped = {}
    for algo in valid_algorithms:
        rows = [row for row in fold_rows if row["algorithm"] == algo]
        if len(rows) != len(held_out):
            errors[algo] = "部分验证折失败"
            continue
        grouped[algo] = {
            "mae": float(np.mean([row["mae"] for row in rows])),
            "rmse": float(np.mean([row["rmse"] for row in rows])),
            "seconds": round(sum(row["seconds"] for row in rows), 2),
        }
    if "persistence" not in grouped:
        raise RuntimeError("Persistence 基线计算失败")
    baseline = grouped["persistence"]["mae"]
    ranking = sorted(grouped, key=lambda algo: grouped[algo]["mae"])
    ranking_rows = []
    for algo in ranking:
        row = grouped[algo]
        ranking_rows.append({
            "algorithm": algo, "mae": round(row["mae"], 6),
            "rmse": round(row["rmse"], 6),
            "skillPct": round((1 - row["mae"] / baseline) * 100, 2),
            "seconds": row["seconds"],
        })
    return {
        "winner": ranking[0], "ranking": ranking, "rankingRows": ranking_rows,
        "foldRows": [{**row, "mae": round(row["mae"], 6), "rmse": round(row["rmse"], 6)}
                     for row in fold_rows],
        "folds": held_out, "validBatches": batches, "skippedBatches": skipped,
        "algorithmErrors": errors,
        "config": {"mode": "full" if full_validation else "quick", "epochs": 6,
                   "lookback": LOOKBACK, "sameTestPoints": True,
                   "note": "传统模型使用因果工程特征，深度模型使用相对历史窗口；测试批次、时间点与目标完全一致"},
    }


def _full_fit(experiment_id: str, algo: str, prepared: dict, horizon: int, validation: dict):
    state = read_state(experiment_id)
    batches = sorted(prepared)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    winner_row = next(row for row in validation["rankingRows"] if row["algorithm"] == algo)
    base_row = next(row for row in validation["rankingRows"] if row["algorithm"] == "persistence")
    meta = {
        "trained_at": now, "algo": algo, "target_type": "delta",
        "target": next(spec.target for spec in PROCESS_SPECS if spec.key == state["processKey"]),
        "train_batches": batches, "train_rows": int(sum(len(item["frame"]) for item in prepared.values())),
        "cv_mae_best": winner_row["mae"], "cv_mae_persistence": base_row["mae"],
        "cv_skill_pct": winner_row["skillPct"], "source_experiment_id": experiment_id,
        "validation": validation, "lookback": LOOKBACK,
    }
    if algo in ("ridge", "hgbdt"):
        all_frame = pd.concat([item["frame"] for item in prepared.values()])
        columns = sorted(set(all_frame.columns) - {"__y_delta", "y_now"})
        model = _classic_model(algo)
        model.fit(all_frame.reindex(columns=columns), all_frame["__y_delta"])
        meta.update(features=columns, model_format="joblib", feature_style="level-invariant")
        return save_model(state["processKey"], horizon, model, meta)
    x = np.concatenate([item["x"] for item in prepared.values()])
    delta = np.concatenate([item["delta"] for item in prepared.values()])
    model, scale = _train_deep(algo, x, delta, 10)
    meta.update(model_format="torch", scale=scale, model_config={"lookback": LOOKBACK})
    return save_torch_model(state["processKey"], horizon, model, meta)


def publish_winner(experiment_id: str) -> dict:
    state = read_state(experiment_id)
    winner = state["result"]["winner"]
    active = load_latest(state["processKey"], int(state["horizonSeconds"]))
    current_algo = active.meta.get("algo") if active else None
    algorithms = tuple(dict.fromkeys(("persistence", winner, current_algo))) if current_algo else ("persistence", winner)
    algorithms = tuple(algo for algo in algorithms if algo in ALL_ALGORITHMS)
    update_state(experiment_id, stage="完整留一批次验证", currentAlgorithm=winner)
    validation = run_tournament(experiment_id, full_validation=True, algorithms=algorithms)
    winner_row = next(row for row in validation["rankingRows"] if row["algorithm"] == winner)
    reason = None
    if winner_row["skillPct"] <= 0:
        reason = f"获胜模型技能分 {winner_row['skillPct']:+.2f}% 未超过 Persistence"
    if current_algo and current_algo != winner:
        current = next((row for row in validation["rankingRows"] if row["algorithm"] == current_algo), None)
        if current and winner_row["skillPct"] < current["skillPct"] - 3:
            reason = f"获胜模型较当前 {current_algo} 退化超过 3 个百分点"
    if reason:
        return {"published": False, "reason": reason, "validation": validation}
    prepared, _ = _prepare(state["processKey"], int(state["horizonSeconds"]))
    update_state(experiment_id, stage="使用全部批次训练并保存模型", progressPct=95)
    model_path = _full_fit(experiment_id, winner, prepared, int(state["horizonSeconds"]), validation)
    version = model_path.stem.split("_")[-1]
    set_active_model(state["processKey"], int(state["horizonSeconds"]), version)
    return {"published": True, "algorithm": winner, "version": version,
            "validation": validation, "modelPath": str(model_path)}


def predict_deep_series(stored, segment: pd.DataFrame, target: str, horizon_seconds: int):
    x, delta, now, indexes = _windows(segment, target, horizon_seconds // 10)
    if not len(x):
        raise ValueError("连续有效窗口不足，深度模型至少需要 64 个十秒采样点")
    torch, _ = _torch()
    stored.model.eval()
    with torch.no_grad():
        pred_delta = stored.model(torch.from_numpy(x / float(stored.meta["scale"]))).cpu().numpy()
    return indexes, now + pred_delta, now + delta, now


def predict_deep_latest(stored, frame: pd.DataFrame, target: str):
    grid = frame.reindex(pd.date_range(frame.index.min(), frame.index.max(), freq="10s"))
    values = grid[target].to_numpy(dtype=np.float64)
    if len(values) < LOOKBACK or np.isnan(values[-LOOKBACK:]).any():
        raise ValueError("深度模型需要连续 64 个有效的 10 秒采样点")
    window = (values[-LOOKBACK:] - values[-1]).astype(np.float32)[None, :]
    torch, _ = _torch()
    stored.model.eval()
    with torch.no_grad():
        delta = float(stored.model(torch.from_numpy(window / float(stored.meta["scale"]))).item())
    return grid.index[-1], float(values[-1]), delta
