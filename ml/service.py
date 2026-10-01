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
import io
import re
import tempfile
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ml.closed_loop.model_store import MODELS_DIR, active_models, load_latest, load_version
from ml.closed_loop.real_chain import analyze_chain, what_if
from ml.closed_loop.real_data import NORMAL_LABEL, normal_segment, parse_wide_excel
from ml.closed_loop.within_batch import build_invariant_features, evaluate_horizon
from ml.closed_loop.real_data import PROCESS_SPECS
from ml.train_process import train_process_dir
from ml.live_prediction import PredictLatestRequest, predict_window
from ml.experiment_store import (
    cancel_experiment,
    capabilities,
    create_experiment,
    get_public,
    list_states,
    mark_interrupted,
    publish_experiment,
    report_bytes,
)

ARCHIVE_DIR = Path(__file__).parent / "data" / "archive"

HORIZON_STEPS = 6  # 60 秒
MODEL_VERSION = "auto-clean-v1"

app = FastAPI(title="hbzy-ml-service")
mark_interrupted()
from ml.replay_routes import router as replay_router
from ml.replay import recover as recover_replays
app.include_router(replay_router)
recover_replays()


@app.get("/health")
def health() -> dict:
    return {"status": "UP"}


@app.post("/clean-predict")
async def clean_predict(file: UploadFile) -> dict:
    content = await file.read()
    # Windows 不允许 pandas 在 NamedTemporaryFile 仍保持打开时再次读取该文件。
    # 先关闭临时文件，再交给 pandas 解析，最后显式清理，避免上传接口返回 500。
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            tmp.write(content)
            tmp.flush()
            tmp_path = Path(tmp.name)
        try:
            data = parse_wide_excel(tmp_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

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
    if stored is not None and stored.meta.get("model_format") == "torch":
        from ml.experiment_engine import predict_deep_series

        try:
            indexes, pred_values, actual_values, current_values = predict_deep_series(
                stored, segment, target, HORIZON_STEPS * 10)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        err = abs(pred_values - actual_values)
        err_persist = abs(current_values - actual_values)
        algo = stored.meta.get("algo", "")
        model_version = stored.version
        metrics_payload = {
            "maePersistence": round(float(err_persist.mean()), 4),
            "maeModel": round(float(err.mean()), 4),
            "skill": round(float(1 - err.mean() / max(err_persist.mean(), 1e-9)), 4),
        }
        forecast = [
            {
                "forecastTime": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "horizonSeconds": HORIZON_STEPS * 10,
                "predictedValue": round(float(predicted), 4),
                "actualValue": round(float(actual), 4),
            }
            for timestamp, predicted, actual in zip(indexes, pred_values, actual_values)
        ]
    elif stored is not None:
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


@app.post("/predict-latest")
def predict_latest(request: PredictLatestRequest) -> dict:
    try:
        return predict_window(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

class TrainRequest(BaseModel):
    processKey: str


@app.get("/train-status")
def train_status() -> list[dict]:
    """各工序的归档批次与两个预测时域的最新模型信息。"""
    rows = []
    for spec in PROCESS_SPECS:
        archive = ARCHIVE_DIR / spec.key
        batches = sorted(p.stem for p in archive.glob("*.xlsx")) if archive.exists() else []
        models = _model_rows(spec.key, spec.name)
        latest = max(
            (item for item in models if item["horizonSeconds"] == 60),
            key=lambda item: item["version"],
            default=None,
        )
        rows.append({
            "processKey": spec.key,
            "processName": spec.name,
            "archivedBatches": len(batches),
            "batchNos": batches,
            "latestModel": latest,
            "latestModels": models,
        })
    return rows


def _model_rows(process_key: str | None = None, process_name: str | None = None) -> list[dict]:
    """读取模型元数据，不暴露服务器上的任意文件路径。"""
    specs = [
        spec for spec in PROCESS_SPECS
        if process_key is None or spec.key == process_key
    ]
    rows = []
    for spec in specs:
        metas = sorted(MODELS_DIR.glob(f"{spec.key}_*_v*.json")) if MODELS_DIR.exists() else []
        for meta_path in metas:
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                horizon = int(meta["horizon_seconds"])
                version = str(meta["version"])
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                continue
            model_format = str(meta.get("model_format", "joblib"))
            model_path = meta_path.with_suffix(".pt" if model_format == "torch" else ".joblib")
            if not model_path.exists() or horizon not in (60, 300):
                continue
            current_version = active_models().get(f"{spec.key}:{horizon}")
            same_horizon = [
                path for path in metas
                if path.name.startswith(f"{spec.key}_{horizon}s_v")
            ]
            latest_path = max(
                same_horizon,
                key=lambda path: tuple(
                    int(part) for part in re.search(r"_v(\d{8})-(\d+)\.json$", path.name).groups()
                ),
            ) if same_horizon else None
            rows.append({
                "processKey": spec.key,
                "processName": spec.name,
                "horizonSeconds": horizon,
                "version": version,
                "algo": meta.get("algo", ""),
                "trainedAt": meta.get("trained_at", ""),
                "trainBatches": len(meta.get("train_batches", [])),
                "trainRows": int(meta.get("train_rows", 0)),
                "cvMaeBest": meta.get("cv_mae_best"),
                "cvMaePersistence": meta.get("cv_mae_persistence"),
                "cvSkillPct": meta.get("cv_skill_pct"),
                "modelFormat": model_format,
                "sourceExperimentId": meta.get("source_experiment_id"),
                "historyWindowPoints": int(meta.get("lookback", 0)) if model_format == "torch" else 0,
                "active": current_version == version or (current_version is None and meta_path == latest_path),
            })
    return sorted(rows, key=lambda item: (
        item["processKey"], item["horizonSeconds"], item["version"]
    ), reverse=False)


@app.get("/models")
def models(processKey: str | None = None) -> list[dict]:
    """模型管理页使用的模型清单。"""
    if processKey is not None and not any(spec.key == processKey for spec in PROCESS_SPECS):
        raise HTTPException(status_code=404, detail=f"未知工序: {processKey}")
    return _model_rows(processKey)


@app.get("/models/download")
def download_model(processKey: str, horizonSeconds: int, version: str) -> StreamingResponse:
    """下载一个版本的模型权重、元数据与评估说明。"""
    if not any(spec.key == processKey for spec in PROCESS_SPECS):
        raise HTTPException(status_code=404, detail=f"未知工序: {processKey}")
    if horizonSeconds not in (60, 300):
        raise HTTPException(status_code=400, detail="horizonSeconds 仅支持 60 或 300")
    if re.fullmatch(r"v\d{8}-\d+", version) is None:
        raise HTTPException(status_code=400, detail="模型版本格式不正确")

    stem = f"{processKey}_{horizonSeconds}s_{version}"
    meta_path = MODELS_DIR / f"{stem}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    model_format = meta.get("model_format", "joblib")
    model_path = MODELS_DIR / f"{stem}.{('pt' if model_format == 'torch' else 'joblib')}"
    if not meta_path.is_file() or not model_path.is_file():
        raise HTTPException(status_code=404, detail="模型文件或元数据不存在")

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(model_path, arcname=model_path.name)
        archive.write(meta_path, arcname=meta_path.name)
        archive.writestr(
            "preprocessing.json",
            json.dumps({
                "modelFormat": model_format,
                "featureStyle": meta.get("feature_style"),
                "features": meta.get("features", []),
                "historyWindowPoints": meta.get("lookback", 0),
                "samplingSeconds": 10,
                "scale": meta.get("scale"),
                "modelConfig": meta.get("model_config", {}),
            }, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "evaluation_summary.json",
            json.dumps({
                "algorithm": meta.get("algo"),
                "mae": meta.get("cv_mae_best"),
                "persistenceMae": meta.get("cv_mae_persistence"),
                "skillPct": meta.get("cv_skill_pct"),
                "sourceExperimentId": meta.get("source_experiment_id"),
                "validation": meta.get("validation"),
            }, ensure_ascii=False, indent=2),
        )
        archive.writestr(
            "README.txt",
            "模型权重与同名 JSON 元数据必须成对使用。\n"
            "preprocessing.json 记录特征/窗口/缩放配置，evaluation_summary.json 记录验证结果。\n"
            "推荐通过本项目统一推理适配层加载，避免遗漏预处理步骤。\n"
            f"工序：{processKey}；预测时域：{horizonSeconds} 秒；版本：{version}。\n"
            + ("深度模型推理需要连续 64 个有效的十秒采样点。\n" if model_format == "torch" else ""),
        )
    payload.seek(0)
    return StreamingResponse(
        payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{stem}.zip"'},
    )


class ExperimentCreateRequest(BaseModel):
    processKey: str
    horizonSeconds: int = 60


class PreviewRequest(BaseModel):
    processKey: str
    horizonSeconds: int = 60
    version: str | None = None
    batchNo: str


@app.get("/training-capabilities")
def training_capabilities() -> dict:
    return capabilities()


@app.post("/experiments")
def experiments_create(request: ExperimentCreateRequest) -> dict:
    try:
        return create_experiment(request.processKey, request.horizonSeconds)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/experiments")
def experiments_list() -> list[dict]:
    return list_states()


@app.get("/experiments/{experiment_id}")
def experiments_get(experiment_id: str) -> dict:
    try:
        return get_public(experiment_id)
    except (FileNotFoundError, StopIteration):
        raise HTTPException(status_code=404, detail="实验记录不存在")


@app.post("/experiments/{experiment_id}/cancel")
def experiments_cancel(experiment_id: str) -> dict:
    try:
        return cancel_experiment(experiment_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="实验记录不存在")


@app.post("/experiments/{experiment_id}/publish")
def experiments_publish(experiment_id: str) -> dict:
    try:
        return publish_experiment(experiment_id)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/experiments/{experiment_id}/report")
def experiments_report(experiment_id: str, format: str = "json") -> StreamingResponse:
    if format not in ("json", "csv"):
        raise HTTPException(status_code=400, detail="报告格式仅支持 json 或 csv")
    try:
        content, media_type = report_bytes(experiment_id, format)
    except (FileNotFoundError, StopIteration):
        raise HTTPException(status_code=404, detail="实验记录不存在")
    return StreamingResponse(
        io.BytesIO(content), media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{experiment_id}.{format}"'},
    )


@app.post("/models/preview")
def models_preview(request: PreviewRequest) -> dict:
    spec = next((item for item in PROCESS_SPECS if item.key == request.processKey), None)
    if spec is None:
        raise HTTPException(status_code=404, detail="未知工序")
    stored = (load_version(request.processKey, request.horizonSeconds, request.version)
              if request.version else load_latest(request.processKey, request.horizonSeconds))
    if stored is None:
        raise HTTPException(status_code=404, detail="模型版本不存在")
    archive = ARCHIVE_DIR / request.processKey / f"{request.batchNo}.xlsx"
    if not archive.is_file():
        raise HTTPException(status_code=404, detail="归档批次不存在")
    data = parse_wide_excel(archive)
    segment = normal_segment(data)
    if stored.meta.get("model_format") == "torch":
        from ml.experiment_engine import predict_deep_series
        try:
            indexes, predictions, actuals, _ = predict_deep_series(
                stored, segment, spec.target, request.horizonSeconds)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        steps = request.horizonSeconds // 10
        feats, values = build_invariant_features(segment, spec.target)
        future = values.shift(-steps)
        mask = feats["y_now"].notna() & feats["y_rstd"].notna() & future.notna()
        selected = feats.loc[mask]
        indexes = selected.index
        predictions = selected["y_now"].to_numpy() + stored.predict_aligned(
            selected.drop(columns=["y_now"])).to_numpy()
        actuals = future.loc[mask].to_numpy()
    points = [
        {"time": ts.strftime("%Y-%m-%d %H:%M:%S"), "predictedValue": round(float(pred), 4),
         "actualValue": round(float(actual), 4)}
        for ts, pred, actual in zip(indexes, predictions, actuals)
    ]
    return {"processKey": request.processKey, "processName": spec.name,
            "batchNo": request.batchNo, "horizonSeconds": request.horizonSeconds,
            "algorithm": stored.meta.get("algo"), "version": stored.version,
            "trainingDataPreview": True, "points": points}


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
