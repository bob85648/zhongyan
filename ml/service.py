"""
文件名称：service
文件说明：清洗预测微服务。接收后端转发的原始批次宽表 Excel，自动完成模板解析、
工序识别、正常段清洗（有效性标签 + 物理范围）、批次内时序模型训练与 60 秒时域
预测，以 JSON 返回清洗统计、模型指标与预测数据点，由 Java 后端负责入库与展示。
主要职责：
1. POST /clean-predict：单文件清洗 + 预测，同步返回结果。
2. GET /health：服务健康检查。
开发者：czd
运行方式：python -m uvicorn ml.service:app --port 8001（仓库根目录）
"""

import json
import re
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from pydantic import BaseModel

from ml.closed_loop.model_store import MODELS_DIR, load_latest
from ml.closed_loop.real_chain import analyze_chain
from ml.closed_loop.real_data import NORMAL_LABEL, normal_segment, parse_wide_excel
from ml.closed_loop.within_batch import build_invariant_features, evaluate_horizon
from ml.closed_loop.real_data import PROCESS_SPECS
from ml.train_process import train_process_dir

ARCHIVE_DIR = Path(__file__).parent / "data" / "archive"

HORIZON_STEPS = 6  # 60 秒
MODEL_VERSION = "auto-clean-v1"

app = FastAPI(title="hbzy-ml-service")


@app.get("/health")
def health() -> dict:
    return {"status": "UP"}


@app.post("/clean-predict")
async def clean_predict(file: UploadFile) -> dict:
    content = await file.read()
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=True) as tmp:
        tmp.write(content)
        tmp.flush()
        try:
            data = parse_wide_excel(Path(tmp.name))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # 原始文件按 工序/批次 归档，作为后续前端触发训练的数据积累
    safe_batch = re.sub(r"[^0-9A-Za-z_-]", "_", data.batch_no or "unknown")
    archive_path = ARCHIVE_DIR / data.spec.key / f"{safe_batch}.xlsx"
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    archive_path.write_bytes(content)

    target = data.spec.target
    labels = data.validity[target].value_counts().to_dict()
    lo, hi = data.spec.target_range
    normal_mask = data.validity[target] == NORMAL_LABEL
    out_of_range = int(
        (~data.values[target].between(lo, hi) & normal_mask).sum()
    )
    segment = normal_segment(data)

    # 优先使用已训练的跨批次持久化模型（增量式，全段推理）；无模型时退回批次内建模
    stored = load_latest(data.spec.key, HORIZON_STEPS * 10)
    if stored is not None:
        feats, y = build_invariant_features(segment, target)
        y_future = y.shift(-HORIZON_STEPS)
        mask = feats["y_now"].notna() & feats["y_rstd"].notna() & y_future.notna()
        feats, y_future = feats.loc[mask], y_future.loc[mask]
        if len(feats) < 60:
            raise HTTPException(status_code=400, detail="正常段样本不足，无法完成预测")
        pred = feats["y_now"] + stored.predict_aligned(feats.drop(columns=["y_now"]))
        err = (pred - y_future).abs()
        err_persist = (feats["y_now"] - y_future).abs()
        algo = stored.meta.get("algo", "ridge")
        model_version = stored.version
        metrics_payload = {
            "maePersistence": round(float(err_persist.mean()), 4),
            "maeModel": round(float(err.mean()), 4),
            "skill": round(float(1 - err.mean() / max(err_persist.mean(), 1e-9)), 4),
        }
        forecast = [
            {
                "forecastTime": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "horizonSeconds": HORIZON_STEPS * 10,
                "predictedValue": round(float(p_), 4),
                "actualValue": round(float(a_), 4),
            }
            for ts, p_, a_ in zip(feats.index, pred, y_future)
        ]
    else:
        result = evaluate_horizon(segment, target, HORIZON_STEPS)
        if result is None:
            raise HTTPException(status_code=400, detail="正常段样本不足，无法完成批次内建模")
        algo = "hgbdt"
        model_version = MODEL_VERSION
        metrics_payload = {
            "maePersistence": round(result.metrics["persistence"]["mae"], 4),
            "maeModel": round(result.metrics["hgbdt"]["mae"], 4),
            "skill": round(result.metrics["hgbdt"]["skill"], 4),
        }
        forecast = [
            {
                "forecastTime": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "horizonSeconds": HORIZON_STEPS * 10,
                "predictedValue": round(float(row["hgbdt"]), 4),
                "actualValue": round(float(row["y_true"]), 4),
            }
            for ts, row in result.eval_frame.iterrows()
        ]

    return {
        "processKey": data.spec.key,
        "processName": data.spec.name,
        "metricCode": target,
        "metricName": target,
        "batchNo": data.batch_no,
        "algo": algo,
        "modelVersion": model_version,
        "cleaning": {
            "totalRows": int(len(data.values)),
            "normalRows": int(len(segment)),
            "headRows": int(labels.get("料头", 0)),
            "tailRows": int(labels.get("料尾", 0)),
            "outOfRangeRows": out_of_range,
        },
        "metrics": metrics_payload,
        "forecast": forecast,
    }


# 失准带 = 模型交叉验证 MAE × 倍数（低于下限时取下限）：|预测-实际| 超出即视为
# 模型输出不可信的失准点，随每次重新训练自动收紧或放宽
MODEL_ERROR_MULTIPLIER = 4.0
MODEL_ERROR_FLOOR = 0.2

# 传递链分析需解析全部归档文件（百批次约一分多钟），按归档目录指纹缓存：
# 归档不变时命中缓存即时返回，新导入批次后自动重算
_chain_cache: dict = {"signature": None, "result": None}


def _archive_signature() -> int:
    entries = []
    for spec in PROCESS_SPECS:
        folder = ARCHIVE_DIR / spec.key
        if folder.exists():
            for path in sorted(folder.glob("*.xlsx")):
                stat = path.stat()
                entries.append((spec.key, path.name, stat.st_mtime_ns, stat.st_size))
    return hash(tuple(entries))


@app.get("/chain-analysis")
def chain_analysis() -> dict:
    """工序间传递链分析（批次级稳态传递），供前端传递链卡片展示。"""
    signature = _archive_signature()
    if _chain_cache["signature"] != signature:
        _chain_cache["result"] = analyze_chain(ARCHIVE_DIR)
        _chain_cache["signature"] = signature
    return _chain_cache["result"]


@app.get("/alert-config")
def alert_config() -> list[dict]:
    """各工序预警阈值：工艺容差带（配置于 PROCESS_SPECS）+ 按最新模型
    交叉验证误差自校准的失准带，供前端预测页计算预警标红。"""
    rows = []
    for spec in PROCESS_SPECS:
        model_error = {}
        for horizon in (60, 300):
            metas = (
                sorted(MODELS_DIR.glob(f"{spec.key}_{horizon}s_v*.json"))
                if MODELS_DIR.exists()
                else []
            )
            if metas:
                meta = json.loads(metas[-1].read_text(encoding="utf-8"))
                cv_mae = float(meta.get("cv_mae_best") or 0.0)
                model_error[str(horizon)] = round(
                    max(MODEL_ERROR_FLOOR, MODEL_ERROR_MULTIPLIER * cv_mae), 3
                )
            else:
                model_error[str(horizon)] = None
        rows.append({
            "processKey": spec.key,
            "processName": spec.name,
            "target": spec.target,
            "alertBand": spec.alert_band,
            "modelErrorBand": model_error,
        })
    return rows


class TrainRequest(BaseModel):
    processKey: str


@app.get("/train-status")
def train_status() -> list[dict]:
    """各工序的归档批次数与最新模型信息，供前端训练管理卡片展示。"""
    rows = []
    for spec in PROCESS_SPECS:
        archive = ARCHIVE_DIR / spec.key
        batches = sorted(p.stem for p in archive.glob("*.xlsx")) if archive.exists() else []
        latest = None
        metas = sorted(MODELS_DIR.glob(f"{spec.key}_60s_v*.json")) if MODELS_DIR.exists() else []
        if metas:
            meta = json.loads(metas[-1].read_text(encoding="utf-8"))
            latest = {
                "version": meta["version"],
                "algo": meta["algo"],
                "trainBatches": len(meta["train_batches"]),
                "cvSkillPct": meta.get("cv_skill_pct"),
            }
        rows.append({
            "processKey": spec.key,
            "processName": spec.name,
            "archivedBatches": len(batches),
            "batchNos": batches,
            "latestModel": latest,
        })
    return rows


@app.post("/train")
def train(req: TrainRequest) -> dict:
    """跨批次训练指定工序（60s 与 300s 两档），返回各时域结果摘要。"""
    archive = ARCHIVE_DIR / req.processKey
    if not archive.exists():
        raise HTTPException(status_code=400, detail="该工序尚无归档批次，请先在页面导入原始批次数据")
    try:
        results = train_process_dir(str(archive), req.processKey)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "processKey": req.processKey,
        "results": [
            {
                "horizonSeconds": r["horizon_seconds"],
                "version": r["version"],
                "algo": r["algo"],
                "trainBatches": len(r["train_batches"]),
                "cvMaeBest": r["cv_mae_best"],
                "cvMaePersistence": r["cv_mae_persistence"],
                "cvSkillPct": r["cv_skill_pct"],
            }
            for r in results
        ],
    }
