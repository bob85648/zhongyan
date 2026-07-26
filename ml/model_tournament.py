"""
文件名称：model_tournament
文件说明：多算法模型擂台。在现有归档批次上，让 7 类模型在完全相同的留一批次
折上同场考试：persistence 基线、Ridge、HGBDT（现役经典组），DLinear、GRU、
CNN-TCN、PatchTST 轻量版（深度组，按"少训几轮"原则用小轮数）。输出各工序
的对比总表，谁赢谁有资格进候选池——结论由交叉验证说话，不偏向任何一方。
主要职责：
1. 统一样本构造：相对历史窗口（水平不变式）+ t+h 增量目标，与现役体系同源。
2. 深度组四模型小轮数训练；经典组与基线在同折上复算，保证同卷同分制。
3. 报告落盘 ml/reports/model_tournament.json，模型不入库（赢者另行接入）。
开发者：czd
运行方式：python -m ml.model_tournament [工序key ...]（默认全部四工序）
依赖：pip install torch（CPU 即可；可选试验依赖，不列入 requirements.txt）
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from ml.closed_loop.real_data import PROCESS_SPECS, load_directory, normal_segment
from ml.deep_trial import LOOKBACK, build_windows, ridge_reference
from ml.train_process import build_batch_samples

ARCHIVE_DIR = Path(__file__).parent / "data" / "archive"
REPORT_PATH = Path(__file__).parent / "reports" / "model_tournament.json"

HORIZON_STEPS = 6   # 60 秒
N_FOLDS = 3         # 均匀抽 3 个批次留出考试（深度组全量 LOBO 太慢）
EPOCHS = 6          # "少训几轮"
BATCH_SIZE = 256
LR = 1e-3
SEED = 42


class DLinearLite(nn.Module):
    """DLinear 简化版：直接对相对历史窗口做线性回归到增量。"""

    def __init__(self) -> None:
        super().__init__()
        self.linear = nn.Linear(LOOKBACK, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.linear(x).squeeze(-1)


class GRULite(nn.Module):
    """单层 GRU + 回归头。"""

    def __init__(self) -> None:
        super().__init__()
        self.gru = nn.GRU(1, 64, batch_first=True)
        self.head = nn.Linear(64, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x.unsqueeze(-1))
        return self.head(out[:, -1]).squeeze(-1)


class CNNLite(nn.Module):
    """两层膨胀因果卷积（TCN 思路）+ 回归头。"""

    def __init__(self) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv1d(1, 32, kernel_size=5, padding=4, dilation=2),
            nn.ReLU(),
            nn.Conv1d(32, 32, kernel_size=5, padding=8, dilation=4),
            nn.ReLU(),
            nn.AdaptiveAvgPool1d(8),
            nn.Flatten(),
            nn.Linear(32 * 8, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x.unsqueeze(1)).squeeze(-1)


def make_patchtst() -> nn.Module:
    from ml.deep_trial import PatchTSTLite

    return PatchTSTLite()


DEEP_MODELS: dict[str, callable] = {
    "dlinear": DLinearLite,
    "gru": GRULite,
    "cnn_tcn": CNNLite,
    "patchtst": make_patchtst,
}


def hgbdt_reference(train_frames, test_frame) -> float:
    """同折 HGBDT 参照：与 train_process 相同特征体系。"""
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingRegressor

    train_df = pd.concat(train_frames)
    feat_cols = sorted(set(train_df.columns) - {"__y_delta", "y_now"})
    model = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.06, random_state=0)
    model.fit(train_df.reindex(columns=feat_cols), train_df["__y_delta"])
    delta = model.predict(test_frame.reindex(columns=feat_cols))
    y_true = test_frame["y_now"] + test_frame["__y_delta"]
    return float(np.mean(np.abs(test_frame["y_now"] + delta - y_true)))


def train_deep(model: nn.Module, x_train: np.ndarray, d_train: np.ndarray, scale: float) -> nn.Module:
    torch.manual_seed(SEED)
    optimizer = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=1e-4)
    loss_fn = nn.L1Loss()
    inputs = torch.from_numpy(x_train / scale)
    targets = torch.from_numpy(d_train)
    n = len(inputs)
    for _ in range(EPOCHS):
        perm = torch.randperm(n)
        for i in range(0, n, BATCH_SIZE):
            idx = perm[i : i + BATCH_SIZE]
            optimizer.zero_grad()
            loss = loss_fn(model(inputs[idx]), targets[idx])
            loss.backward()
            optimizer.step()
    return model


def tournament(process_key: str) -> dict:
    print(f"\n############ 模型擂台：{process_key} 60 秒 ############", flush=True)
    datasets = [d for d in load_directory(ARCHIVE_DIR / process_key) if d.spec.key == process_key]
    target = datasets[0].spec.target
    windows, frames = {}, {}
    for data in datasets:
        segment = normal_segment(data)
        x, delta, now = build_windows(segment, target)
        frame = build_batch_samples(data, HORIZON_STEPS)
        if len(x) >= 200 and frame is not None:
            windows[data.batch_no] = (x, delta, now)
            frames[data.batch_no] = frame
    batches = sorted(windows)
    held_out = batches[:: max(1, len(batches) // N_FOLDS)][:N_FOLDS]
    print(f"批次 {len(batches)} 个，留出考试：{held_out}", flush=True)

    fold_maes: dict[str, list[float]] = {}
    for hold in held_out:
        x_train = np.concatenate([windows[b][0] for b in batches if b != hold])
        d_train = np.concatenate([windows[b][1] for b in batches if b != hold])
        x_test, d_test, now_test = windows[hold]
        y_true = now_test + d_test
        scale = float(np.std(x_train)) or 1.0

        results = {"persistence": float(np.mean(np.abs(d_test)))}
        results["ridge"] = ridge_reference(
            [frames[b] for b in batches if b != hold], frames[hold])
        results["hgbdt"] = hgbdt_reference(
            [frames[b] for b in batches if b != hold], frames[hold])
        for name, factory in DEEP_MODELS.items():
            t0 = time.time()
            model = train_deep(factory(), x_train, d_train, scale)
            with torch.no_grad():
                pred_delta = model(torch.from_numpy(x_test / scale)).numpy()
            results[name] = float(np.mean(np.abs(now_test + pred_delta - y_true)))
            print(f"  [{hold}] {name}: MAE {results[name]:.4f} ({time.time() - t0:.0f}s)", flush=True)
        for algo, mae in results.items():
            fold_maes.setdefault(algo, []).append(mae)

    mean_mae = {algo: round(float(np.mean(v)), 4) for algo, v in fold_maes.items()}
    base = mean_mae["persistence"]
    skill = {algo: round((1 - mae / base) * 100, 1) for algo, mae in mean_mae.items()}
    ranking = sorted(mean_mae, key=mean_mae.get)
    print(f"排名: {ranking}", flush=True)
    for algo in ranking:
        print(f"  {algo:12s} MAE {mean_mae[algo]:.4f}  技能 {skill[algo]:+.1f}%", flush=True)
    return {
        "processKey": process_key,
        "horizonSeconds": 60,
        "folds": held_out,
        "meanMae": mean_mae,
        "skillPct": skill,
        "ranking": ranking,
        "winner": ranking[0],
    }


def main() -> None:
    keys = sys.argv[1:] or [s.key for s in PROCESS_SPECS]
    report = {
        "trainedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "config": {"folds": N_FOLDS, "epochs": EPOCHS, "lookback": LOOKBACK,
                   "note": "深度组小轮数试炼；同折同卷对比，模型不入库"},
        "results": [tournament(k) for k in keys],
    }
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已写入 {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
