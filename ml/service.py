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

import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from ml.closed_loop.model_store import load_latest
from ml.closed_loop.real_data import NORMAL_LABEL, normal_segment, parse_wide_excel
from ml.closed_loop.within_batch import build_invariant_features, evaluate_horizon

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
