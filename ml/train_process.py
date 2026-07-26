"""
文件名称：train_process
文件说明：单工序跨批次训练入口。加载数据目录中指定工序的全部批次文件，以留一批次
交叉验证（轮流留出一个批次做测试）评估跨批次泛化能力，再用全部批次训练最终模型并
持久化到 ml/models/，供清洗预测服务直接加载推理。对应实施方案"单工序分步模型
离线训练优化"任务在真实数据上的落地。
主要职责：
1. 汇集同一工序多批次的清洗后特征样本。
2. 留一批次交叉验证：persistence / Ridge / HGBDT 三档对比。
3. 全量训练 HGBDT 最终模型（对缺失特征鲁棒），落盘模型文件与元数据。
开发者：czd
运行方式：python -m ml.train_process <数据目录> [工序key，默认 drying]
"""

import sys
from datetime import datetime, timezone

import pandas as pd

from ml.closed_loop.model_store import save_model
from ml.closed_loop.models import evaluate, model_zoo
from ml.closed_loop.real_data import load_directory, normal_segment
from ml.closed_loop.within_batch import build_invariant_features

HORIZONS = (6, 30)  # 60 秒 / 300 秒
MIN_ROWS_PER_BATCH = 120
# 发布闸门：新版交叉验证技能分低于现版超过该幅度（百分点）判定为异常退化
# （如训练池被低质量数据污染），自动回退不上岗；幅度内的正常波动允许发布
PUBLISH_TOLERANCE_PCT = 3.0


def _latest_meta(process_key: str, horizon_seconds: int) -> dict | None:
    """读取当前最新版本模型的元数据（无模型时返回 None）。"""
    import json

    from ml.closed_loop.model_store import MODELS_DIR

    if not MODELS_DIR.exists():
        return None
    candidates = sorted(MODELS_DIR.glob(f"{process_key}_{horizon_seconds}s_v*.json"))
    if not candidates:
        return None
    return json.loads(candidates[-1].read_text(encoding="utf-8"))


def build_batch_samples(data, horizon_steps: int) -> pd.DataFrame | None:
    """单批次：清洗 -> 水平不变式因果特征 -> t+h 增量样本对。

    跨批次泛化的关键是消除批次间稳态水平差异：
    - 目标特征全部差分化（当前值与各滞后的差、趋势、滑窗波动）；
    - 驱动特征取"当前值 - 滑窗均值"的异常量，不保留绝对水平；
    - 预测目标为增量（t+h 相对当前的变化量），y_now 仅用于结果重构不入特征。
    """
    segment = normal_segment(data)
    target = data.spec.target
    feats, y = build_invariant_features(segment, target)
    feats["__y_delta"] = y.shift(-horizon_steps) - feats["y_now"]
    feats = feats.dropna(subset=["__y_delta", "y_now", "y_rstd", "y_trend"])
    if len(feats) < MIN_ROWS_PER_BATCH:
        return None
    return feats


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python -m ml.train_process <数据目录> [工序key]")
        sys.exit(1)
    data_dir = sys.argv[1]
    process_key = sys.argv[2] if len(sys.argv) > 2 else "drying"

    datasets = [d for d in load_directory(data_dir) if d.spec.key == process_key]
    if len(datasets) < 2:
        print(f"工序 {process_key} 批次不足 2 个，无法跨批次训练")
        sys.exit(1)

    for horizon_steps in HORIZONS:
        train_horizon(datasets, horizon_steps)


def train_process_dir(data_dir: str, process_key: str) -> list[dict]:
    """供服务调用的训练入口：训练指定工序全部时域，返回各时域结果摘要。"""
    datasets = [d for d in load_directory(data_dir) if d.spec.key == process_key]
    if len(datasets) < 2:
        raise ValueError(f"工序 {process_key} 归档批次不足 2 个，无法跨批次训练")
    return [train_horizon(datasets, h) for h in HORIZONS]


def train_horizon(datasets, horizon_steps: int) -> dict:
    print(f"\n############ 预测时域 {horizon_steps * 10} 秒 ############")
    batches: dict[str, pd.DataFrame] = {}
    for data in datasets:
        samples = build_batch_samples(data, horizon_steps)
        if samples is None:
            print(f"[跳过] {data.batch_no}: 有效样本不足")
            continue
        batches[data.batch_no] = samples
        print(f"[{data.batch_no}] 样本 {len(samples)} 行, 特征 {samples.shape[1] - 2} 个")

    feat_cols = sorted(
        set().union(*(set(b.columns) for b in batches.values())) - {"__y_delta", "y_now"})

    # ---------------- 留一批次交叉验证 ----------------
    print(f"=== 留一批次交叉验证（预测 {horizon_steps * 10} 秒后出口含水率, MAE）===")
    rows = []
    for held_out in batches:
        train_df = pd.concat([b for k, b in batches.items() if k != held_out])
        test_df = batches[held_out]
        x_train = train_df.reindex(columns=feat_cols)
        x_test = test_df.reindex(columns=feat_cols)
        y_true = (test_df["y_now"] + test_df["__y_delta"]).to_numpy()
        fold = {"held_out": held_out, "n_test": len(test_df)}
        fold["persistence"] = evaluate(y_true, test_df["y_now"].to_numpy())["mae"]
        for algo, model in model_zoo().items():
            if algo == "naive_mean":
                continue
            if algo == "ridge":
                # Ridge 不支持 NaN，特征以训练集中位数填充
                med = x_train.median()
                model.fit(x_train.fillna(med), train_df["__y_delta"])
                delta = model.predict(x_test.fillna(med))
            else:
                model.fit(x_train, train_df["__y_delta"])
                delta = model.predict(x_test)
            fold[algo] = evaluate(y_true, test_df["y_now"].to_numpy() + delta)["mae"]
        rows.append(fold)
        print(f"  留出 {held_out}: persistence {fold['persistence']:.4f}  "
              f"ridge {fold['ridge']:.4f}  hgbdt {fold['hgbdt']:.4f}")

    report = pd.DataFrame(rows)
    means = report[["persistence", "ridge", "hgbdt"]].mean()
    skill = (1 - means["hgbdt"] / means["persistence"]) * 100
    print(f"\n均值: persistence {means['persistence']:.4f}  ridge {means['ridge']:.4f}  "
          f"hgbdt {means['hgbdt']:.4f}  (HGBDT 技能分 {skill:+.1f}%)")

    # ---------------- 全量训练最终模型并持久化 ----------------
    all_df = pd.concat(batches.values())
    best_algo = "ridge" if means["ridge"] <= means["hgbdt"] else "hgbdt"
    if best_algo == "ridge":
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
        final_model = Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scaler", StandardScaler()),
            ("model", Ridge(alpha=1.0)),
        ])
    else:
        final_model = model_zoo()["hgbdt"]
    final_model.fit(all_df.reindex(columns=feat_cols), all_df["__y_delta"])

    meta = {
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "algo": best_algo,
        "target_type": "delta",
        "feature_style": "level-invariant",
        "features": feat_cols,
        "target": datasets[0].spec.target,
        "train_batches": sorted(batches.keys()),
        "train_rows": int(len(all_df)),
        "cv_mae_best": round(float(means[best_algo]), 4),
        "cv_mae_persistence": round(float(means["persistence"]), 4),
        "cv_skill_pct": round(float((1 - means[best_algo] / means["persistence"]) * 100), 1),
    }
    # 发布闸门：与现版技能分比较，异常退化则不落盘、现版继续在岗
    process_key = datasets[0].spec.key
    previous = _latest_meta(process_key, horizon_steps * 10)
    if previous is not None:
        prev_skill = float(previous.get("cv_skill_pct", -999.0))
        if meta["cv_skill_pct"] < prev_skill - PUBLISH_TOLERANCE_PCT:
            note = (
                f"新版技能分 {meta['cv_skill_pct']:+.1f}% 较现版 "
                f"{previous['version']}（{prev_skill:+.1f}%）退化超过 "
                f"{PUBLISH_TOLERANCE_PCT} 个百分点，判定训练数据异常，自动回退不上岗"
            )
            print(f"\n[发布闸门] {note}")
            return {
                **meta,
                "published": False,
                "note": note,
                "version": previous["version"],
                "horizon_seconds": horizon_steps * 10,
            }

    path = save_model(process_key, horizon_steps * 10, final_model, meta)
    print(f"\n最终模型已保存: {path}")
    print(f"训练批次: {meta['train_batches']}")
    return {
        **meta,
        "published": True,
        "version": path.stem.split("_")[-1],
        "horizon_seconds": horizon_steps * 10,
        "model_path": str(path),
    }


if __name__ == "__main__":
    main()
