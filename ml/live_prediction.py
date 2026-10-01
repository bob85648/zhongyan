"""现场请求与历史回放共享的因果窗口推理，不导入 Web 服务或修改任务状态。"""
import re
import time

import numpy as np
import pandas as pd
from pydantic import BaseModel

from ml.closed_loop.model_store import load_latest, load_version
from ml.closed_loop.real_data import PROCESS_SPECS
from ml.closed_loop.within_batch import build_invariant_features


class PredictLatestRequest(BaseModel):
    processKey: str
    horizonSeconds: int = 60
    modelVersion: str | None = None
    rows: list[dict]


def selected_model(process_key, horizon, version=None):
    if process_key not in {s.key for s in PROCESS_SPECS} or horizon not in (60, 300):
        raise ValueError("未知工序或预测时域，时域仅支持 60/300 秒")
    if version and not re.fullmatch(r"v\d{8}-\d+", version):
        raise ValueError("模型版本格式错误")
    stored = load_version(process_key, horizon, version) if version else load_latest(process_key, horizon)
    if stored is None:
        raise ValueError("所选模型版本不存在")
    return stored


def predict_window(request: PredictLatestRequest, stored=None):
    started = time.perf_counter()
    spec = next((s for s in PROCESS_SPECS if s.key == request.processKey), None)
    if spec is None or request.horizonSeconds not in (60, 300):
        raise ValueError("未知工序或预测时域")
    stored = stored or selected_model(request.processKey, request.horizonSeconds, request.modelVersion)
    required = 64 if stored.meta.get("model_format") == "torch" else 15
    if len(request.rows) < required:
        raise ValueError(f"积累历史数据中，需要至少 {required} 个连续有效的十秒采样点")
    try:
        frame = pd.DataFrame([r.get("values", {}) for r in request.rows],
                             index=pd.to_datetime([r["time"] for r in request.rows]))
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError(f"窗口格式错误：{exc}") from exc
    if frame.index.hasnans or frame.index.has_duplicates:
        raise ValueError("采样时间缺失或重复")
    frame = frame.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).sort_index()
    if spec.target not in frame:
        raise ValueError(f"缺少目标测点：{spec.target}")
    frame.loc[~frame[spec.target].between(*spec.target_range), spec.target] = np.nan
    # 只使用最后一个连续正常段，不跨断档、无效值或批次边界拼窗口。
    gaps = frame.index.to_series().diff().ne(pd.Timedelta(seconds=10))
    invalid = frame[spec.target].isna()
    breaks = np.flatnonzero((gaps | invalid).to_numpy())
    if len(breaks):
        last = int(breaks[-1])
        frame = frame.iloc[last + 1 if invalid.iloc[last] else last:]
    if len(frame) < required:
        raise ValueError(f"窗口不足或存在断档，需要 {required} 个连续有效的十秒采样点")
    if stored.meta.get("model_format") == "torch":
        from ml.experiment_engine import predict_deep_latest
        current_time, current_value, delta = predict_deep_latest(stored, frame, spec.target)
    else:
        feats, _ = build_invariant_features(frame, spec.target)
        last = feats.iloc[[-1]]
        if last[["y_now", "y_rstd", "y_trend"]].isna().any().any():
            raise ValueError("有效历史窗口不足")
        delta = float(stored.predict_aligned(last.drop(columns=["y_now"])).iloc[0])
        current_value, current_time = float(last["y_now"].iloc[0]), last.index[0]
    predicted = current_value + delta
    if not np.isfinite(predicted):
        raise ValueError("模型输出不是有效数值")
    baseline = float(frame[spec.target].median())
    return {
        "processKey": spec.key, "processName": spec.name, "target": spec.target,
        "horizonSeconds": request.horizonSeconds,
        "currentTime": current_time.strftime("%Y-%m-%d %H:%M:%S"), "currentValue": round(current_value, 4),
        "forecastTime": (current_time + pd.Timedelta(seconds=request.horizonSeconds)).strftime("%Y-%m-%d %H:%M:%S"),
        "predictedValue": round(predicted, 4), "baseline": round(baseline, 4),
        "alertBand": spec.alert_band, "alert": abs(predicted - baseline) > spec.alert_band,
        "algo": stored.meta.get("algo"), "modelVersion": stored.version,
        "latencyMs": round((time.perf_counter() - started) * 1000, 1),
    }
