"""模型实验任务的持久化状态与后台进程调度。"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

from ml.closed_loop.real_data import PROCESS_SPECS

ROOT = Path(__file__).parent
ARCHIVE_DIR = ROOT / "data" / "archive"
EXPERIMENT_DIR = ROOT / "data" / "experiments"
HISTORICAL_REPORT = ROOT / "reports" / "model_tournament.json"
RUNNING = {"QUEUED", "RUNNING", "PUBLISHING"}


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _path(experiment_id: str) -> Path:
    return EXPERIMENT_DIR / f"{experiment_id}.json"


def read_state(experiment_id: str) -> dict:
    path = _path(experiment_id)
    if not path.is_file():
        raise FileNotFoundError(experiment_id)
    return json.loads(path.read_text(encoding="utf-8"))


def write_state(state: dict) -> None:
    EXPERIMENT_DIR.mkdir(parents=True, exist_ok=True)
    path = _path(state["id"])
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def update_state(experiment_id: str, **changes) -> dict:
    state = read_state(experiment_id)
    state.update(changes)
    write_state(state)
    return state


def archive_snapshot(process_key: str) -> dict:
    folder = ARCHIVE_DIR / process_key
    files = sorted(folder.glob("*.xlsx")) if folder.exists() else []
    digest = hashlib.sha256()
    for path in files:
        stat = path.stat()
        digest.update(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return {"files": [p.name for p in files], "fingerprint": digest.hexdigest()}


def capabilities() -> dict:
    try:
        import torch  # noqa: F401
        torch_available = True
        torch_message = "PyTorch CPU 运行环境可用"
    except ImportError:
        torch_available = False
        torch_message = "缺少 PyTorch，七算法比较暂不可启动"
    return {
        "algorithms": [
            {"key": "persistence", "name": "Persistence 基线", "available": True},
            {"key": "ridge", "name": "Ridge", "available": True},
            {"key": "hgbdt", "name": "HGBDT", "available": True},
            *[
                {"key": key, "name": name, "available": torch_available}
                for key, name in (
                    ("dlinear", "DLinear"), ("gru", "GRU"),
                    ("cnn_tcn", "CNN-TCN"), ("patchtst", "PatchTST"),
                )
            ],
        ],
        "torchAvailable": torch_available,
        "message": torch_message,
        "horizons": [60, 300],
        "minimumBatches": 2,
        "minimumSamplesPerBatch": 200,
        "quickFolds": 3,
        "quickEpochs": 6,
    }


def _public(state: dict) -> dict:
    result = dict(state)
    started = result.get("startedAt")
    finished = result.get("finishedAt")
    if started:
        start = datetime.strptime(started, "%Y-%m-%d %H:%M:%S")
        end = datetime.strptime(finished, "%Y-%m-%d %H:%M:%S") if finished else datetime.now()
        result["elapsedSeconds"] = max(0, int((end - start).total_seconds()))
    else:
        result["elapsedSeconds"] = 0
    result.pop("pid", None)
    return result


def list_states() -> list[dict]:
    EXPERIMENT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in EXPERIMENT_DIR.glob("*.json"):
        try:
            rows.append(_public(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError):
            continue
    rows.sort(key=lambda row: row.get("createdAt", ""), reverse=True)
    if HISTORICAL_REPORT.is_file():
        report = json.loads(HISTORICAL_REPORT.read_text(encoding="utf-8"))
        rows.append({
            "id": "historical-model-tournament",
            "processKey": "all",
            "processName": "全部工序",
            "horizonSeconds": 60,
            "status": "HISTORICAL",
            "stage": "历史实验，仅供参考",
            "createdAt": report.get("trainedAt", ""),
            "finishedAt": report.get("trainedAt", ""),
            "elapsedSeconds": 0,
            "progressPct": 100,
            "historical": True,
            "result": {"results": report.get("results", []), "config": report.get("config", {})},
        })
    return rows


def get_public(experiment_id: str) -> dict:
    if experiment_id == "historical-model-tournament":
        return next(row for row in list_states() if row["id"] == experiment_id)
    return _public(read_state(experiment_id))


def _ensure_idle() -> None:
    active = [row for row in list_states() if row.get("status") in RUNNING]
    if active:
        raise RuntimeError(f"已有实验 {active[0]['id']} 正在运行，请等待完成或取消")


def create_experiment(process_key: str, horizon_seconds: int) -> dict:
    _ensure_idle()
    spec = next((item for item in PROCESS_SPECS if item.key == process_key), None)
    if spec is None:
        raise ValueError(f"未知工序: {process_key}")
    if horizon_seconds not in (60, 300):
        raise ValueError("预测时域仅支持 60 或 300 秒")
    if not capabilities()["torchAvailable"]:
        raise RuntimeError("缺少 PyTorch，无法进行完整七算法比较")
    snapshot = archive_snapshot(process_key)
    if len(snapshot["files"]) < 2:
        raise ValueError("至少需要 2 个归档批次才能比较算法")
    experiment_id = datetime.now().strftime("exp-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    state = {
        "id": experiment_id, "processKey": process_key, "processName": spec.name,
        "horizonSeconds": horizon_seconds, "status": "QUEUED", "stage": "等待启动",
        "currentAlgorithm": None, "currentFold": 0, "totalFolds": 3,
        "currentEpoch": 0, "totalEpochs": 6, "progressPct": 0,
        "createdAt": now_text(), "startedAt": None, "finishedAt": None,
        "cancelRequested": False, "error": None, "snapshot": snapshot, "result": None,
        "publication": None,
    }
    write_state(state)
    process = subprocess.Popen(
        [sys.executable, "-m", "ml.experiment_worker", experiment_id, "compare"],
        cwd=str(ROOT.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    update_state(experiment_id, pid=process.pid)
    return get_public(experiment_id)


def publish_experiment(experiment_id: str) -> dict:
    _ensure_idle()
    state = read_state(experiment_id)
    if state.get("status") != "COMPLETED" or not state.get("result"):
        raise ValueError("实验尚未完成，不能验证发布")
    winner = state["result"].get("winner")
    if winner == "persistence":
        raise ValueError("Persistence 基线排名第一，没有可发布的新模型")
    state.update({
        "status": "PUBLISHING", "stage": "准备完整留一批次验证", "progressPct": 0,
        "startedAt": now_text(), "finishedAt": None, "cancelRequested": False,
        "error": None, "publication": None,
    })
    write_state(state)
    process = subprocess.Popen(
        [sys.executable, "-m", "ml.experiment_worker", experiment_id, "publish"],
        cwd=str(ROOT.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    update_state(experiment_id, pid=process.pid)
    return get_public(experiment_id)


def cancel_experiment(experiment_id: str) -> dict:
    state = read_state(experiment_id)
    if state.get("status") not in RUNNING:
        return get_public(experiment_id)
    return _public(update_state(experiment_id, cancelRequested=True, stage="正在取消"))


def mark_interrupted() -> None:
    if not EXPERIMENT_DIR.exists():
        return
    for path in EXPERIMENT_DIR.glob("*.json"):
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("status") in RUNNING:
                state.update(status="INTERRUPTED", stage="服务重启，任务已中断", finishedAt=now_text())
                write_state(state)
        except (OSError, json.JSONDecodeError):
            continue


def report_bytes(experiment_id: str, fmt: str) -> tuple[bytes, str]:
    state = get_public(experiment_id)
    if fmt == "json":
        return json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"), "application/json"
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "process_key", "horizon_seconds", "rank", "algorithm",
        "mae", "rmse", "skill_pct", "seconds",
    ])
    result = state.get("result") or {}
    if state.get("historical"):
        for experiment in result.get("results", []):
            ranking = experiment.get("ranking", [])
            for index, algorithm in enumerate(ranking, 1):
                writer.writerow([
                    experiment.get("processKey"), experiment.get("horizonSeconds"),
                    index, algorithm, experiment.get("meanMae", {}).get(algorithm), "",
                    experiment.get("skillPct", {}).get(algorithm), "",
                ])
    else:
        for index, row in enumerate(result.get("rankingRows", []), 1):
            writer.writerow([
                state.get("processKey"), state.get("horizonSeconds"), index,
                row["algorithm"], row["mae"], row["rmse"], row["skillPct"], row["seconds"],
            ])
    return ("\ufeff" + output.getvalue()).encode("utf-8"), "text/csv"
