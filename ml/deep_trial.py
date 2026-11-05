"""
文件名称：deep_trial
文件说明：深度时序模型试炼（PatchTST 轻量版）。在现有归档批次上，与当前冠军
算法（Ridge/HGBDT）及 persistence 基线做同折留一批次对比，回答"当前数据量下
深度模型是否值得进入候选算法池"。设计要点与现有体系保持一致：
1. 水平不变式：输入窗口锚定当前值（相对历史），预测目标为 t+h 增量；
2. PatchTST 核心思想的轻量实现：历史窗口分块 -> 线性投影 -> Transformer
   编码器 -> 增量回归头（单变量通道独立，即 PatchTST 论文的 channel-independent）；
3. 诚实对比：同一批次划分下与 Ridge（同特征体系）、persistence 同场考试，
   输给基线就明说，不为"用了深度模型"而上线。
结果落盘 ml/reports/deep_trial.json，模型不入库（除非未来赢过冠军算法）。
开发者：czd
运行方式：python -m ml.deep_trial [工序key ...]（默认 drying flavoring）
依赖：pip install torch（CPU 即可；未列入 requirements.txt，属可选试验依赖）
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

from ml.closed_loop.real_data import load_directory, normal_segment
from ml.train_process import build_batch_samples

ARCHIVE_DIR = Path(__file__).parent / "data" / "archive"
REPORT_PATH = Path(__file__).parent / "reports" / "deep_trial.json"

HORIZON_STEPS = 6      # 60 秒
LOOKBACK = 64          # 输入窗口 640 秒
PATCH_LEN = 8          # 每块 8 步
D_MODEL = 64
N_HEAD = 4
N_LAYERS = 2
EPOCHS = 8             # "少训几轮"：固定 8 轮
BATCH_SIZE = 256
LR = 1e-3
N_FOLDS = 5            # 从全部批次中均匀抽 5 个留出考试（全量 LOBO 深度模型太慢）
SEED = 42


class PatchTSTLite(nn.Module):
    """PatchTST 轻量版：分块 + 位置编码 + Transformer 编码器 + 增量回归头。"""

    def __init__(self) -> None:
        super().__init__()
        n_patch = LOOKBACK // PATCH_LEN
        self.proj = nn.Linear(PATCH_LEN, D_MODEL)
        self.pos = nn.Parameter(torch.zeros(1, n_patch, D_MODEL))
        layer = nn.TransformerEncoderLayer(
            d_model=D_MODEL, nhead=N_HEAD, dim_feedforward=D_MODEL * 2,
            dropout=0.1, batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, num_layers=N_LAYERS)
        self.head = nn.Linear(n_patch * D_MODEL, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # x: (B, LOOKBACK)
        patches = x.unfold(1, PATCH_LEN, PATCH_LEN)      # (B, n_patch, PATCH_LEN)
        tokens = self.proj(patches) + self.pos
        encoded = self.encoder(tokens)
        return self.head(encoded.flatten(1)).squeeze(-1)


def build_windows(segment: pd.DataFrame, target: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """构造（相对历史窗口, t+h 增量, 当前值）样本组。窗口锚定当前值实现水平不变。"""
    grid = segment.reindex(
        pd.date_range(segment.index.min(), segment.index.max(), freq="10s"))
    y = grid[target].to_numpy(dtype=np.float64)
    xs, deltas, nows = [], [], []
    for t in range(LOOKBACK - 1, len(y) - HORIZON_STEPS):
        window = y[t - LOOKBACK + 1 : t + 1]
        future = y[t + HORIZON_STEPS]
        if np.isnan(window).any() or np.isnan(future):
            continue
        xs.append(window - window[-1])
        deltas.append(future - window[-1])
        nows.append(window[-1])
    if not xs:
        return np.empty((0, LOOKBACK)), np.empty(0), np.empty(0)
    return np.asarray(xs, np.float32), np.asarray(deltas, np.float32), np.asarray(nows, np.float64)


def train_patchtst(x_train: np.ndarray, d_train: np.ndarray) -> tuple[PatchTSTLite, float]:
    """固定轮数训练，返回模型与输入缩放系数。"""
    torch.manual_seed(SEED)
    scale = float(np.std(x_train)) or 1.0
    model = PatchTSTLite()
    optimizer = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=1e-4)
    loss_fn = nn.L1Loss()
    inputs = torch.from_numpy(x_train / scale)
    targets = torch.from_numpy(d_train)
    n = len(inputs)
    for epoch in range(EPOCHS):
        perm = torch.randperm(n)
        total = 0.0
        for i in range(0, n, BATCH_SIZE):
            idx = perm[i : i + BATCH_SIZE]
            optimizer.zero_grad()
            pred = model(inputs[idx])
            loss = loss_fn(pred, targets[idx])
            loss.backward()
            optimizer.step()
            total += loss.item() * len(idx)
        print(f"    epoch {epoch + 1}/{EPOCHS} 训练 MAE {total / n:.4f}")
    return model, scale


def ridge_reference(train_frames: list[pd.DataFrame], test_frame: pd.DataFrame) -> float:
    """同折 Ridge 参照：与 train_process 相同的特征体系与管线。"""
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    train_df = pd.concat(train_frames)
    feat_cols = sorted(set(train_df.columns) - {"__y_delta", "y_now"})
    model = Pipeline([
        ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("scaler", StandardScaler()),
        ("model", Ridge(alpha=1.0)),
    ])
    model.fit(train_df.reindex(columns=feat_cols), train_df["__y_delta"])
    delta = model.predict(test_frame.reindex(columns=feat_cols))
    y_true = test_frame["y_now"] + test_frame["__y_delta"]
    return float(np.mean(np.abs(test_frame["y_now"] + delta - y_true)))


def trial_process(process_key: str) -> dict:
    print(f"\n############ 深度试炼：{process_key} 60 秒 ############")
    datasets = [d for d in load_directory(ARCHIVE_DIR / process_key) if d.spec.key == process_key]
    target = datasets[0].spec.target
    windows = {}
    frames = {}
    for data in datasets:
        segment = normal_segment(data)
        x, delta, now = build_windows(segment, target)
        frame = build_batch_samples(data, HORIZON_STEPS)
        if len(x) >= 200 and frame is not None:
            windows[data.batch_no] = (x, delta, now)
            frames[data.batch_no] = frame
    batches = sorted(windows)
    held_out = batches[:: max(1, len(batches) // N_FOLDS)][:N_FOLDS]
    print(f"批次 {len(batches)} 个，留出考试：{held_out}")

    folds = []
    for hold in held_out:
        t0 = time.time()
        x_train = np.concatenate([windows[b][0] for b in batches if b != hold])
        d_train = np.concatenate([windows[b][1] for b in batches if b != hold])
        print(f"  留出 {hold}: 训练窗口 {len(x_train)}")
        model, scale = train_patchtst(x_train, d_train)
        x_test, d_test, now_test = windows[hold]
        with torch.no_grad():
            pred_delta = model(torch.from_numpy(x_test / scale)).numpy()
        y_true = now_test + d_test
        mae_deep = float(np.mean(np.abs(now_test + pred_delta - y_true)))
        mae_persist = float(np.mean(np.abs(d_test)))
        mae_ridge = ridge_reference(
            [frames[b] for b in batches if b != hold], frames[hold])
        folds.append({
            "heldOut": hold, "nTest": int(len(x_test)),
            "maePersistence": round(mae_persist, 4),
            "maeRidge": round(mae_ridge, 4),
            "maePatchTST": round(mae_deep, 4),
            "seconds": round(time.time() - t0, 1),
        })
        print(f"    persistence {mae_persist:.4f}  ridge {mae_ridge:.4f}  "
              f"patchtst {mae_deep:.4f}  (耗时 {folds[-1]['seconds']}s)")

    mean = {k: round(float(np.mean([f[k] for f in folds])), 4)
            for k in ("maePersistence", "maeRidge", "maePatchTST")}
    skill_deep = round((1 - mean["maePatchTST"] / mean["maePersistence"]) * 100, 1)
    skill_ridge = round((1 - mean["maeRidge"] / mean["maePersistence"]) * 100, 1)
    print(f"均值: persistence {mean['maePersistence']}  ridge {mean['maeRidge']}"
          f"(技能 {skill_ridge:+.1f}%)  patchtst {mean['maePatchTST']}(技能 {skill_deep:+.1f}%)")
    return {
        "processKey": process_key, "horizonSeconds": 60,
        "config": {"lookback": LOOKBACK, "patchLen": PATCH_LEN, "dModel": D_MODEL,
                   "layers": N_LAYERS, "epochs": EPOCHS, "folds": len(folds)},
        "folds": folds, "mean": mean,
        "skillPctPatchTST": skill_deep, "skillPctRidge": skill_ridge,
        "verdict": "patchtst" if mean["maePatchTST"] < mean["maeRidge"] else "ridge",
    }


def main() -> None:
    keys = sys.argv[1:] or ["drying", "flavoring"]
    report = {"trainedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
              "note": "PatchTST 轻量版试炼；模型未入库，仅评估是否值得进入候选池",
              "results": [trial_process(k) for k in keys]}
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已写入 {REPORT_PATH}")


if __name__ == "__main__":
    main()
