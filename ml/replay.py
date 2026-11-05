"""隔离、可追溯的历史回放任务。SQLite 事务隔离网页控制与独立工作进程。"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

import pandas as pd

from ml.closed_loop.real_data import parse_wide_excel, NORMAL_LABEL, PROCESS_SPECS
from ml.live_prediction import PredictLatestRequest, predict_window, selected_model

ROOT = Path(__file__).resolve().parent
DIRECTORY = ROOT / "data" / "replays"
ARCHIVE = ROOT / "data" / "archive"
ACTIVE = ("QUEUED", "RUNNING", "PAUSED")


def now():
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def db():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DIRECTORY / "state.sqlite", timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, status TEXT, command TEXT, state TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS events (session_id TEXT, seq INTEGER, event TEXT, PRIMARY KEY(session_id,seq))")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def sources():
    result = []
    for spec in PROCESS_SPECS:
        for path in sorted((ARCHIVE / spec.key).glob("*.xlsx")):
            key = hashlib.sha256(f"{spec.key}/{path.name}".encode()).hexdigest()[:24]
            result.append({"id": key, "processKey": spec.key, "processName": spec.name,
                           "batchNo": path.stem, "filename": path.name, "kind": "archive"})
    for path in sorted((DIRECTORY / "inputs").glob("*.json")):
        result.extend(json.loads(path.read_text(encoding="utf-8")))
    return result


def source_path(source):
    if source["kind"] == "archive":
        return ARCHIVE / source["processKey"] / source["filename"]
    return DIRECTORY / "inputs" / source["storedFile"]


def get_source(source_id):
    source = next((s for s in sources() if s["id"] == source_id), None)
    if source is None:
        raise ValueError("所选回放文件不存在，请刷新数据列表")
    return source


def read_samples(path, batch_no=None, fallback_batch=None):
    data = parse_wide_excel(path)
    raw = pd.read_excel(path)
    batch_column = f"{data.spec.target}-批次"
    labels = (raw[batch_column].fillna("").astype(str) if batch_column in raw
              else pd.Series([data.batch_no or batch_no or fallback_batch or Path(path).stem] * len(raw)))
    batches = pd.Series(labels.to_numpy(), index=pd.to_datetime(raw["时间"])).sort_index()
    if data.values.index.hasnans or data.values.index.has_duplicates:
        raise ValueError("文件中存在缺失或重复的采样时间，请修正后再回放")
    samples = []
    for ts, row in data.values.iterrows():
        batch = str(batches.loc[ts]).strip()
        if batch_no and batch != batch_no:
            continue
        if not batch:
            continue
        values = {}
        for col, value in row.items():
            normal = data.validity.loc[ts, col] == NORMAL_LABEL
            values[col] = float(value) if normal and pd.notna(value) and math.isfinite(float(value)) else None
        samples.append({"time": ts.strftime("%Y-%m-%d %H:%M:%S"), "batchNo": batch, "values": values})
    if not samples:
        raise ValueError("所选批次没有可回放的采样数据")
    return data.spec, samples


def upload_input(content, filename):
    suffix = Path(filename or "").suffix.lower()
    if suffix not in (".xlsx", ".xls"):
        raise ValueError("请选择 xlsx 或 xls 文件")
    if not content or len(content) > 30 * 1024 * 1024:
        raise ValueError("文件为空或超过 30 MB")
    folder = DIRECTORY / "inputs"
    folder.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    path = folder / f"{token}{suffix}"
    path.write_bytes(content)
    try:
        spec, samples = read_samples(path, fallback_batch=Path(filename).stem)
        result = [{"id": f"{token}-{i}", "processKey": spec.key, "processName": spec.name,
                   "batchNo": batch, "filename": Path(filename).name, "kind": "evaluation",
                   "storedFile": path.name}
                  for i, batch in enumerate(dict.fromkeys(s["batchNo"] for s in samples))]
        (folder / f"{token}.json").write_text(dump(result), encoding="utf-8")
        return result
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise ValueError(f"Excel 解析失败：{exc}") from exc


def inspect(source_id, process_key, horizon, version):
    source = get_source(source_id)
    stored = selected_model(process_key, horizon, version)
    spec, samples = read_samples(source_path(source), source["batchNo"])
    if spec.key != process_key:
        raise ValueError("数据工序与所选模型不匹配")
    train_batches = stored.meta.get("train_batches")
    exposure = "training" if train_batches and source["batchNo"] in train_batches else "unconfirmed"
    required = 64 if stored.meta.get("model_format") == "torch" else 15
    valid = sum(s["values"].get(spec.target) is not None
                and spec.target_range[0] <= s["values"][spec.target] <= spec.target_range[1] for s in samples)
    longest = streak = gaps = 0
    previous = None
    for sample in samples:
        timestamp = pd.Timestamp(sample["time"])
        continuous = previous is None or timestamp - previous == pd.Timedelta(seconds=10)
        if not continuous:
            gaps += 1
        value = sample["values"].get(spec.target)
        good = value is not None and spec.target_range[0] <= value <= spec.target_range[1]
        streak = (streak + 1 if continuous else 1) if good else 0
        longest = max(longest, streak)
        previous = timestamp
    return {"source": source, "processKey": spec.key, "processName": spec.name,
            "batchNo": source["batchNo"], "modelVersion": stored.version, "algo": stored.meta["algo"],
            "horizonSeconds": horizon, "totalSamples": len(samples), "validSamples": valid,
            "startTime": samples[0]["time"], "endTime": samples[-1]["time"],
            "requiredSamples": required, "longestWindow": longest, "timeGaps": gaps, "exposure": exposure,
            "exposureLabel": "训练内回放" if exposure == "training" else "独立性未确认（未在现有训练批次记录中匹配）"}


def get_session(session_id, after=0):
    with db() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            raise ValueError("回放记录不存在")
        state = json.loads(row["state"])
        state.update(status=row["status"], command=row["command"])
        events = conn.execute("SELECT event FROM events WHERE session_id=? AND seq>? ORDER BY seq LIMIT 500",
                              (session_id, max(0, after))).fetchall()
        state["events"] = [json.loads(r["event"]) for r in events]
        state["cursor"] = state["events"][-1]["seq"] if events else max(0, after)
        return state


def list_sessions():
    with db() as conn:
        return [{**json.loads(row["state"]), "status": row["status"], "command": row["command"]}
                for row in conn.execute("SELECT * FROM sessions ORDER BY id DESC")]


def create(source_id, process_key, horizon, version, speed):
    if speed not in (1, 10, 60):
        raise ValueError("回放倍速仅支持 1、10、60")
    state = inspect(source_id, process_key, horizon, version)
    if state["longestWindow"] < state["requiredSamples"]:
        raise ValueError(f"连续有效采样点不足：最长 {state['longestWindow']} 个，模型需要 {state['requiredSamples']} 个")
    session_id = datetime.now().strftime("replay-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    folder = DIRECTORY / session_id
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT id FROM sessions WHERE status IN ('QUEUED','RUNNING','PAUSED')").fetchone():
            raise ValueError("已有回放任务，请先结束当前任务")
        folder.mkdir(parents=True)
        # 数据快照固定；后续导入同名批次不会改变正在运行的任务。
        path = source_path(state["source"])
        snapshot = folder / ("input" + path.suffix)
        shutil.copyfile(path, snapshot)
        state.update(id=session_id, speed=speed, createdAt=now(), finishedAt=None,
                     position=0, progressPct=0, currentTime=None, stage="等待工作进程启动", error=None,
                     fingerprint=hashlib.sha256(snapshot.read_bytes()).hexdigest(), snapshot=snapshot.name,
                     metrics={"evaluated": 0, "predictions": 0, "pending": 0, "unavailable": 0,
                              "mae": None, "rmse": None, "baselineMae": None, "skillPct": None, "alerts": 0})
        conn.execute("INSERT INTO sessions VALUES (?, 'QUEUED', 'RUN', ?)", (session_id, dump(state)))
    try:
        subprocess.Popen([sys.executable, "-m", "ml.replay_worker", session_id], cwd=str(ROOT.parent),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as exc:
        finish(session_id, "FAILED", str(exc))
        raise ValueError("回放工作进程启动失败") from exc
    return get_session(session_id)


def control(session_id, action):
    if action not in ("pause", "resume", "stop"):
        raise ValueError("不支持的回放操作")
    with db() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            raise ValueError("回放记录不存在")
        if row["status"] in ACTIVE:
            if action == "stop":
                state = json.loads(row["state"])
                state.update(stage="已手动结束", finishedAt=now())
                conn.execute("UPDATE sessions SET status='STOPPED', command='STOP', state=? WHERE id=?",
                             (dump(state), session_id))
            else:
                conn.execute("UPDATE sessions SET command=? WHERE id=?",
                             ("PAUSE" if action == "pause" else "RUN", session_id))
    return get_session(session_id)


def finish(session_id, status, message=None):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if row is None or row["status"] not in ACTIVE:
            return
        state = json.loads(row["state"])
        state.update(finishedAt=now(), stage=message or "回放结束", error=message if status == "FAILED" else None)
        conn.execute("UPDATE sessions SET status=?,state=? WHERE id=?", (status, dump(state), session_id))


def recover():
    for state in list_sessions():
        if state["status"] in ACTIVE:
            finish(state["id"], "INTERRUPTED", "服务已重启，本次回放中断，已完成结果保留")


class ReplayEngine:
    """每步只能看已到达前缀；评估目标值只能由后续 step 兑现。"""
    def __init__(self, spec, stored, horizon, predictor=predict_window):
        self.spec, self.stored, self.horizon, self.predictor = spec, stored, horizon, predictor
        self.window, self.predictions = [], []
        self.last_batch = None
        self.seq = 0

    def step(self, sample):
        self.seq += 1
        target = sample["values"].get(self.spec.target)
        valid = target is not None and math.isfinite(target) and self.spec.target_range[0] <= target <= self.spec.target_range[1]
        current = sample["time"]
        settled = []
        for point in self.predictions:
            if point["evaluation"] != "pending":
                continue
            if point["batchNo"] != sample["batchNo"] or point["forecastTime"] < current:
                point["evaluation"] = "unavailable"
            elif point["forecastTime"] == current:
                point.update(actualValue=target if valid else None,
                             evaluation="evaluated" if valid else "unavailable")
                settled.append({"predictionSeq": point["predictionSeq"], "actualValue": point["actualValue"]})
        if self.last_batch != sample["batchNo"]:
            self.window = []
        self.last_batch = sample["batchNo"]
        self.window.append({"time": current, "values": sample["values"]})
        self.window = self.window[-90:]
        event = {"seq": self.seq, "time": current, "batchNo": sample["batchNo"],
                 "actualValue": target if valid else None, "prediction": None, "settled": settled}
        try:
            prediction = self.predictor(PredictLatestRequest(processKey=self.spec.key,
                horizonSeconds=self.horizon, modelVersion=self.stored.version, rows=list(self.window)), self.stored)
            point = {**prediction, "predictionSeq": self.seq, "batchNo": sample["batchNo"],
                     "actualValue": None, "evaluation": "pending"}
            self.predictions.append(point)
            event["prediction"] = dict(point)
            stage = "预测中"
        except ValueError as exc:
            stage = str(exc)
        return event, stage

    def metrics(self):
        evaluated = [p for p in self.predictions if p["evaluation"] == "evaluated"]
        errors = [p["predictedValue"] - p["actualValue"] for p in evaluated]
        base = [abs(p["currentValue"] - p["actualValue"]) for p in evaluated]
        mae = sum(map(abs, errors)) / len(errors) if errors else None
        baseline = sum(base) / len(base) if base else None
        return {"evaluated": len(evaluated), "predictions": len(self.predictions),
                "pending": sum(p["evaluation"] == "pending" for p in self.predictions),
                "unavailable": sum(p["evaluation"] == "unavailable" for p in self.predictions),
                "mae": round(mae, 6) if mae is not None else None,
                "rmse": round(math.sqrt(sum(e * e for e in errors) / len(errors)), 6) if errors else None,
                "baselineMae": round(baseline, 6) if baseline is not None else None,
                "skillPct": round((1 - mae / baseline) * 100, 2) if baseline else None,
                "alerts": sum(bool(p["alert"]) for p in self.predictions)}


def run(session_id):
    try:
        state = get_session(session_id)
        state.pop("events", None)
        path = DIRECTORY / session_id / state["snapshot"]
        spec, samples = read_samples(path, state["batchNo"])
        stored = selected_model(state["processKey"], state["horizonSeconds"], state["modelVersion"])
        engine = ReplayEngine(spec, stored, state["horizonSeconds"])
        wait_remaining = 0.0
        for index, sample in enumerate(samples):
            while True:
                with db() as conn:
                    row = conn.execute("SELECT status,command FROM sessions WHERE id=?", (session_id,)).fetchone()
                    if row is None or row["status"] not in ACTIVE:
                        return
                    paused = row["command"] == "PAUSE"
                    conn.execute("UPDATE sessions SET status=? WHERE id=? AND status IN ('QUEUED','RUNNING','PAUSED')",
                                 ("PAUSED" if paused else "RUNNING", session_id))
                if not paused and wait_remaining <= 0:
                    break
                started = time.monotonic()
                time.sleep(0.1 if paused else min(0.1, max(0.001, wait_remaining)))
                if not paused:
                    wait_remaining -= time.monotonic() - started
            event, stage = engine.step(sample)
            state.update(position=index + 1, progressPct=round(100 * (index + 1) / len(samples), 1),
                         currentTime=sample["time"], stage=stage, metrics=engine.metrics())
            with db() as conn:
                conn.execute("BEGIN IMMEDIATE")
                current = conn.execute("SELECT status FROM sessions WHERE id=?", (session_id,)).fetchone()
                if current["status"] not in ACTIVE:
                    return
                conn.execute("INSERT INTO events VALUES (?,?,?)", (session_id, event["seq"], dump(event)))
                conn.execute("UPDATE sessions SET state=? WHERE id=?", (dump(state), session_id))
            if index + 1 < len(samples):
                wait_remaining = max(0, (pd.Timestamp(samples[index + 1]["time"]) - pd.Timestamp(sample["time"])).total_seconds()) / state["speed"]
        finish(session_id, "COMPLETED")
    except Exception as exc:
        finish(session_id, "FAILED", str(exc))


def report(session_id):
    state = get_session(session_id)
    with db() as conn:
        events = [json.loads(r[0]) for r in conn.execute(
            "SELECT event FROM events WHERE session_id=? ORDER BY seq", (session_id,))]
    actuals = {(e["batchNo"], e["time"]): e["actualValue"] for e in events}
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["sessionId", "mode", "batchNo", "modelVersion", "algorithm", "horizonSeconds", "originTime",
                     "forecastTime", "predictedValue", "actualValue", "persistenceValue", "error", "alert", "exposure"])
    for event in events:
        p = event["prediction"]
        if not p:
            continue
        actual = actuals.get((p["batchNo"], p["forecastTime"]))
        writer.writerow([session_id, "historical-replay", p["batchNo"], state["modelVersion"], state["algo"],
                         state["horizonSeconds"], p["currentTime"], p["forecastTime"], p["predictedValue"],
                         actual, p["currentValue"], round(p["predictedValue"] - actual, 6) if actual is not None else "",
                         p["alert"], state["exposure"]])
    return output.getvalue().encode("utf-8-sig")
