"""
文件名称：model_store
文件说明：持久化模型仓库模块。训练完成的模型以 joblib 文件落盘到 ml/models/ 目录，
并配套 JSON 元数据（特征清单、训练批次、评估指标、版本号），供清洗预测服务加载
推理。模型文件体积小（数百 KB）且不含原始生产数据，可随仓库提交流转。
主要职责：
1. 保存模型 + 元数据（版本号按日期与序号自动生成）。
2. 按工序加载最新版本模型。
3. 预测时按元数据特征清单对齐输入列，缺失特征以 NaN 填充（HGBDT 原生支持），
   从而对未来数据格式变动保持鲁棒。
开发者：czd
"""

import json
from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd

MODELS_DIR = Path(__file__).parent.parent / "models"


@dataclass
class StoredModel:
    """已加载的持久化模型及其元数据。"""

    model: object
    meta: dict

    @property
    def version(self) -> str:
        return self.meta["version"]

    @property
    def features(self) -> list[str]:
        return self.meta["features"]

    def predict_aligned(self, feats: pd.DataFrame) -> pd.Series:
        """按训练期特征清单对齐列后推理。

        新数据缺失的特征列以 NaN 填充（HGBDT 原生处理缺失），多出的列忽略，
        因此测点增删或改名时模型仍可推理，仅损失对应特征的信息量。
        """
        aligned = feats.reindex(columns=self.features)
        return pd.Series(self.model.predict(aligned), index=feats.index)


def save_model(process_key: str, horizon_seconds: int, model: object, meta: dict) -> Path:
    """保存模型与元数据，返回模型文件路径。版本号：v<日期>-<当日序号>。"""
    MODELS_DIR.mkdir(exist_ok=True)
    date_tag = meta["trained_at"][:10].replace("-", "")
    seq = 1
    while True:
        version = f"v{date_tag}-{seq}"
        stem = f"{process_key}_{horizon_seconds}s_{version}"
        if not (MODELS_DIR / f"{stem}.joblib").exists():
            break
        seq += 1
    meta = {**meta, "version": version, "process_key": process_key,
            "horizon_seconds": horizon_seconds}
    model_path = MODELS_DIR / f"{stem}.joblib"
    joblib.dump(model, model_path, compress=3)
    (MODELS_DIR / f"{stem}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return model_path


def load_latest(process_key: str, horizon_seconds: int) -> StoredModel | None:
    """加载指定工序与时域的最新版本模型；不存在时返回 None。"""
    if not MODELS_DIR.exists():
        return None
    candidates = sorted(MODELS_DIR.glob(f"{process_key}_{horizon_seconds}s_v*.json"))
    if not candidates:
        return None
    meta_path = candidates[-1]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    model = joblib.load(meta_path.with_suffix(".joblib"))
    return StoredModel(model=model, meta=meta)
