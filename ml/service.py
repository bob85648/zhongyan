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
from ml.closed_loop.real_chain import analyze_chain, what_if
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

    # 原始文件按 工序/批次 归档，作为后续前端触发训练的数据积累。
    # 归档保护：实时回流的流数据没有"-有效性"标签列（料头/料尾无法标注），
    # 若同批次已存在带标签的归档文件，保留原件不覆盖——避免低信息版本
    # 污染训练池（清洗质量下降会拖垮交叉验证技能分）
    safe_batch = re.sub(r"[^0-9A-Za-z_-]", "_", data.batch_no or "unknown")
    archive_path = ARCHIVE_DIR / data.spec.key / f"{safe_batch}.xlsx"
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    import io as _io

    import pandas as _pd

    new_labeled = any(
        str(c).endswith("-有效性")
        for c in _pd.read_excel(_io.BytesIO(content), nrows=0).columns
    )
    keep_existing = False
    if not new_labeled and archive_path.exists():
        keep_existing = any(
            str(c).endswith("-有效性")
            for c in _pd.read_excel(archive_path, nrows=0).columns
        )
    if not keep_existing:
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


@app.get("/chain-whatif")
def chain_whatif(fromKey: str, delta: float) -> dict:
    """链式 what-if 沙盘：某工序出口偏移 delta 后下游的预期稳态响应。"""
    try:
        return what_if(chain_analysis(), fromKey, delta)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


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


class PredictLatestRequest(BaseModel):
    """实时预测请求：最近一段时间窗口的原始测点数据。

    rows 为按时间升序的采样点列表，每项 {"time": "yyyy-MM-dd HH:mm:ss",
    "values": {测点列名: 数值}}。窗口建议 ≥5 分钟（10 秒采样约 30 行），
    特征构造需要目标测点最近 2 分钟的历史。
    """

    processKey: str
    horizonSeconds: int = 60
    rows: list[dict]


@app.post("/predict-latest")
def predict_latest(request: PredictLatestRequest) -> dict:
    """模型部署的实时推理原语：给最近窗口，预测 horizon 秒后的目标值并给出
    预警判定。供数采侧定时调用（如每 10 秒一次），是在线预警的地基接口。"""
    import time as _time

    t0 = _time.perf_counter()
    spec = next((s for s in PROCESS_SPECS if s.key == request.processKey), None)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"未知工序: {request.processKey}")
    if request.horizonSeconds not in (60, 300):
        raise HTTPException(status_code=400, detail="horizonSeconds 仅支持 60 或 300")
    stored = load_latest(spec.key, request.horizonSeconds)
    if stored is None:
        raise HTTPException(status_code=400, detail=f"工序 {spec.name} 尚未训练该时域模型")
    if len(request.rows) < 15:
        raise HTTPException(status_code=400, detail="窗口数据不足，至少需要约 2.5 分钟的采样点")

    import pandas as pd

    try:
        index = pd.to_datetime([r["time"] for r in request.rows])
        frame = pd.DataFrame([r.get("values", {}) for r in request.rows], index=index)
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"窗口数据格式错误: {exc}")
    frame = frame.apply(pd.to_numeric, errors="coerce").sort_index()
    if spec.target not in frame.columns:
        raise HTTPException(status_code=400, detail=f"窗口缺少目标测点列: {spec.target}")
    # 目标越出物理范围的时刻视为无效采样
    lo, hi = spec.target_range
    frame.loc[~frame[spec.target].between(lo, hi), spec.target] = None

    feats, y = build_invariant_features(frame, spec.target)
    valid = feats.dropna(subset=["y_now", "y_rstd", "y_trend"])
    if valid.empty:
        raise HTTPException(status_code=400, detail="窗口内有效样本不足（目标测点缺失或全部越界）")
    last = valid.iloc[[-1]]
    delta = float(stored.predict_aligned(last.drop(columns=["y_now"])).iloc[0])
    current_value = float(last["y_now"].iloc[0])
    predicted = current_value + delta

    baseline = float(frame[spec.target].median())
    alert = abs(predicted - baseline) > spec.alert_band
    current_time = last.index[0]
    return {
        "processKey": spec.key,
        "processName": spec.name,
        "target": spec.target,
        "horizonSeconds": request.horizonSeconds,
        "currentTime": current_time.strftime("%Y-%m-%d %H:%M:%S"),
        "currentValue": round(current_value, 4),
        "forecastTime": (current_time + pd.Timedelta(seconds=request.horizonSeconds))
            .strftime("%Y-%m-%d %H:%M:%S"),
        "predictedValue": round(predicted, 4),
        "baseline": round(baseline, 4),
        "alertBand": spec.alert_band,
        "alert": bool(alert),
        "algo": stored.meta.get("algo", ""),
        "modelVersion": stored.version,
        "latencyMs": round((_time.perf_counter() - t0) * 1000, 1),
    }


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
                "published": r.get("published", True),
                "note": r.get("note"),
            }
            for r in results
        ],
    }
