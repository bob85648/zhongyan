"""
文件名称：realtime_feeder
文件说明：实时数据搬运工（参考实现，可直接部署）。三件事：
1. 实时预测：周期性从数据源增量拉取，滚动维护当前批次窗口，调用预测服务
   /predict-latest，把预测值与预警判定写入 jsonl 日志（供大屏/MES 消费）。
2. 数据回流：流数据按批次号累积，批次结束（批次号变更或静默超时）后组装成
   标准宽表 xlsx，调用统一导入接口——分析库入库 + 训练数据区归档一次到账。
3. 自动重训：回流新批次计满 N 个后自动触发该工序训练（训练侧有发布闸门，
   劣化版本自动回退，故可无人值守）。
可靠性设计（经对抗评审加固）：
- 主循环全量兜底，任何异常只记日志不退出；数据库断连自动重建连接；
- 批次缓冲每轮落盘（buffers.pkl），进程重启不丢在途批次；
- 回流导入失败的批次落入 reflow-pending/ 目录，每轮自动重试直至成功；
- 已回流批次的迟到数据直接忽略，不会误触发当前批次收尾；
- 状态文件原子写入（tmp+rename），损坏时自动重建并告警；
- 批次号统一字符串化，空批次号行丢弃计数；
- postgres 水位消费带提交宽限期（graceSeconds），缓解并发写入的序列空洞丢行；
  仍建议写入端顺序提交，详见 docs/extension-and-realtime-guide.md 第四节。
数据源适配（工厂接入唯一要改的地方）：实现 fetch_new_rows(marker) -> (rows, marker)。
开发者：czd
运行方式：python -m ml.realtime_feeder <config.json>
依赖：核心依赖同 ml/requirements.txt；postgres 模式另需 pip install psycopg2-binary
"""

import io
import json
import os
import pickle
import sys
import time
import traceback
import uuid
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

import pandas as pd

from ml.closed_loop.real_data import PROCESS_SPECS


# ---------------- 数据源适配器 ----------------

class PostgresSource:
    """数采落 PostgreSQL 中间库场景。长表结构：
    collect_time TIMESTAMP, batch_no VARCHAR, metric_name VARCHAR, metric_value FLOAT。
    marker 为自增 id 水位；带 graceSeconds 提交宽限期：只消费落库已超过宽限期的
    行，缓解并发写入下"大 id 先提交、小 id 后提交"造成的水位空洞丢行。
    局限（如实声明）：宽限期只能缓解不能根除，若写入端存在长事务乱序提交，
    仍建议改用单连接顺序写入，或换时间戳水位并接受少量重复消费。"""

    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.grace_seconds = int(cfg.get("graceSeconds", 5))
        self.table = cfg["table"]
        self.conn = None

    def _ensure_conn(self):
        import psycopg2  # 延迟导入：仅 postgres 模式需要

        if self.conn is None or getattr(self.conn, "closed", 1):
            self.conn = psycopg2.connect(
                host=self.cfg.get("host", "localhost"), port=self.cfg.get("port", 5432),
                dbname=self.cfg["dbname"], user=self.cfg["user"],
                password=self.cfg["password"])
            self.conn.autocommit = True
        return self.conn

    def fetch_new_rows(self, marker) -> tuple[pd.DataFrame, object]:
        last_id = int(marker or 0)
        try:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT id, collect_time, batch_no, metric_name, metric_value "
                    f"FROM {self.table} "
                    f"WHERE id > %s AND created_at < now() - interval '%s seconds' "
                    f"ORDER BY id",
                    (last_id, self.grace_seconds))
                rows = cur.fetchall()
        except Exception:
            # 连接级故障：丢弃连接，下轮自动重建
            try:
                if self.conn is not None:
                    self.conn.close()
            finally:
                self.conn = None
            raise
        if not rows:
            return pd.DataFrame(), marker
        frame = pd.DataFrame(
            rows, columns=["id", "time", "batch_no", "metric", "value"])
        new_marker = int(rows[-1][0])
        return frame.drop(columns=["id"]), new_marker


class DirectorySource:
    """数采按 CSV 落文件场景。目录内 *.csv，列：time,batch_no,metric_name,metric_value。
    marker 为已消费的最大时间戳，按时间增量拉取。批次号按字符串读取。"""

    def __init__(self, cfg: dict) -> None:
        self.path = Path(cfg["path"])

    def fetch_new_rows(self, marker) -> tuple[pd.DataFrame, object]:
        last_time = pd.Timestamp(marker) if marker else pd.Timestamp.min
        frames = []
        for file in sorted(self.path.glob("*.csv")):
            frame = pd.read_csv(file, names=["time", "batch_no", "metric", "value"],
                                header=0, dtype={"batch_no": str})
            frame["time"] = pd.to_datetime(frame["time"])
            frames.append(frame[frame["time"] > last_time])
        if not frames:
            return pd.DataFrame(), marker
        merged = pd.concat(frames).sort_values("time")
        if merged.empty:
            return pd.DataFrame(), marker
        return merged, str(merged["time"].max())


SOURCES = {"postgres": PostgresSource, "directory": DirectorySource}


# ---------------- HTTP 工具（仅标准库，便于工厂离线环境） ----------------

def post_json(url: str, payload: dict, timeout: int = 60) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def post_multipart_file(url: str, filename: str, content: bytes, timeout: int = 600) -> dict:
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    request = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


# ---------------- 搬运工主体 ----------------

class Feeder:
    def __init__(self, config: dict) -> None:
        self.cfg = config
        self.process_key = config["processKey"]
        spec = next((s for s in PROCESS_SPECS if s.key == self.process_key), None)
        if spec is None:
            raise SystemExit(f"未知工序: {self.process_key}")
        self.target = spec.target
        source_cfg = config["source"]
        self.source = SOURCES[source_cfg["mode"]](source_cfg)
        self.out_dir = Path(config.get("outputDir", "feeder-output"))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.pending_dir = self.out_dir / "reflow-pending"
        self.pending_dir.mkdir(exist_ok=True)
        self.state_path = self.out_dir / f"state-{self.process_key}.json"
        self.buffers_path = self.out_dir / f"buffers-{self.process_key}.pkl"
        self.state = self._load_state()
        self.buffers: dict[str, pd.DataFrame] = self._load_buffers()
        self.last_row_at = time.time()

    # ---- 持久化：状态原子写、缓冲落盘，重启不丢在途批次 ----
    def _load_state(self) -> dict:
        default = {"marker": None, "newBatchesSinceTrain": 0, "reflowedBatches": []}
        if not self.state_path.exists():
            return default
        try:
            return {**default, **json.loads(self.state_path.read_text(encoding="utf-8"))}
        except (json.JSONDecodeError, OSError) as exc:
            self.log(f"警告：状态文件损坏（{exc}），已重建。postgres 模式将从头消费，"
                     f"统一导入的同批次覆盖语义可保证重复回流不产生重复数据")
            return default

    def _save_state(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _load_buffers(self) -> dict:
        if not self.buffers_path.exists():
            return {}
        try:
            with self.buffers_path.open("rb") as handle:
                buffers = pickle.load(handle)
            if buffers:
                self.log(f"已恢复重启前的在途批次缓冲: {list(buffers)}")
            return buffers
        except Exception as exc:
            self.log(f"警告：缓冲文件损坏（{exc}），从空缓冲开始")
            return {}

    def _save_buffers(self) -> None:
        tmp = self.buffers_path.with_suffix(".tmp")
        with tmp.open("wb") as handle:
            pickle.dump(self.buffers, handle)
        os.replace(tmp, self.buffers_path)

    def log(self, message: str) -> None:
        print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)

    # ---- 1. 实时预测 ----
    def predict_current(self, batch_no: str) -> None:
        buffer = self.buffers.get(batch_no)
        if buffer is None or len(buffer) < 30:
            return
        window_min = self.cfg.get("windowMinutes", 15)
        wide = buffer.pivot_table(index="time", columns="metric", values="value",
                                  aggfunc="last").sort_index()
        wide = wide[wide.index >= wide.index.max() - pd.Timedelta(minutes=window_min)]
        rows = [{"time": ts.strftime("%Y-%m-%d %H:%M:%S"),
                 "values": {c: (None if pd.isna(v) else float(v)) for c, v in r.items()}}
                for ts, r in wide.iterrows()]
        for horizon in self.cfg.get("horizons", [60]):
            try:
                result = post_json(self.cfg["predictUrl"], {
                    "processKey": self.process_key,
                    "horizonSeconds": horizon,
                    "rows": rows,
                })
            except urllib.error.HTTPError as exc:
                self.log(f"预测暂不可用({horizon}s): {exc.read().decode()[:120]}")
                continue
            except Exception as exc:  # 网络抖动等，下轮重试
                self.log(f"预测调用失败({horizon}s): {exc}")
                continue
            record = {"loggedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      "batchNo": batch_no, **result}
            log_file = self.out_dir / f"predictions-{datetime.now():%Y%m%d}.jsonl"
            with log_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            flag = "⚠️预警" if result.get("alert") else "正常"
            self.log(f"[{batch_no}] {horizon}s 预测 {result['predictedValue']} "
                     f"(当前 {result['currentValue']}) {flag} {result['latencyMs']}ms")

    # ---- 2. 批次回流（失败落 pending 目录，每轮重试，绝不丢数据） ----
    def finalize_batch(self, batch_no: str) -> None:
        buffer = self.buffers.pop(batch_no, None)
        self._save_buffers()
        reflow = self.cfg.get("batchReflow", {})
        if buffer is None or not reflow.get("enabled"):
            return
        if len(buffer["time"].unique()) < reflow.get("minRowsPerBatch", 120):
            self.log(f"[{batch_no}] 行数不足，不回流（{len(buffer)} 条测点记录）")
            return
        if batch_no in self.state["reflowedBatches"]:
            self.log(f"[{batch_no}] 已回流过，跳过")
            return
        wide = buffer.pivot_table(index="time", columns="metric", values="value",
                                  aggfunc="last").sort_index()
        frame = wide.reset_index().rename(columns={"time": "时间"})
        frame["时间"] = pd.to_datetime(frame["时间"]).dt.strftime("%Y-%m-%d %H:%M:%S")
        # 流数据无有效性标签列，清洗依赖目标物理范围兜底；批次列供工序/批次识别。
        # 服务端归档保护会拒绝用此文件覆盖已有的带标签归档原件
        frame[f"{self.target}-批次"] = batch_no
        output = io.BytesIO()
        frame.to_excel(output, index=False)
        pending = self.pending_dir / f"{batch_no}.xlsx"
        pending.write_bytes(output.getvalue())
        self.retry_pending_reflows()

    def retry_pending_reflows(self) -> None:
        """把 pending 目录里的批次逐个交给统一导入，成功才删除文件。
        导入接口不可用时文件留在原地，下轮继续重试——回流永不丢数据。"""
        reflow = self.cfg.get("batchReflow", {})
        if not reflow.get("enabled"):
            return
        for pending in sorted(self.pending_dir.glob("*.xlsx")):
            batch_no = pending.stem
            if batch_no in self.state["reflowedBatches"]:
                pending.unlink()
                continue
            try:
                result = post_multipart_file(
                    reflow["importUrl"], pending.name, pending.read_bytes())
            except Exception as exc:
                self.log(f"[{batch_no}] 回流导入暂不可用（保留待重试）: {exc}")
                return  # 服务不可用时后面的批次也不用试了，下轮再来
            self.log(f"[{batch_no}] 已回流统一导入: "
                     f"{json.dumps(result.get('data', {}), ensure_ascii=False)[:200]}")
            pending.unlink()
            self.state["reflowedBatches"] = (self.state["reflowedBatches"] + [batch_no])[-500:]
            self.state["newBatchesSinceTrain"] += 1
            self._save_state()
            self.maybe_train(reflow)

    # ---- 3. 自动重训（训练侧发布闸门保证劣化版本不上岗） ----
    def maybe_train(self, reflow: dict) -> None:
        threshold = reflow.get("autoTrainAfterNewBatches", 0)
        if threshold <= 0 or self.state["newBatchesSinceTrain"] < threshold:
            if threshold > 0:
                self.log(f"重训计数 {self.state['newBatchesSinceTrain']}/{threshold}，未触发")
            return
        self.log(f"回流批次计满 {threshold} 个，触发 {self.process_key} 自动重训...")
        try:
            request = urllib.request.Request(
                f"{reflow['trainUrl']}?processKey={self.process_key}", method="POST")
            with urllib.request.urlopen(request, timeout=1800) as response:
                result = json.loads(response.read())
            self.log(f"自动重训完成: {json.dumps(result.get('data', result), ensure_ascii=False)[:300]}")
            self.state["newBatchesSinceTrain"] = 0
            self._save_state()
        except Exception as exc:
            self.log(f"自动重训失败（下个批次回流后重试）: {exc}")

    # ---- 单轮处理（主循环调用，异常由主循环兜底） ----
    def _cycle(self) -> None:
        poll = self.cfg.get("pollSeconds", 10)
        idle = self.cfg.get("batchIdleSeconds", 120)
        try:
            rows, self.state["marker"] = self.source.fetch_new_rows(self.state["marker"])
        except Exception as exc:
            self.log(f"数据源读取失败（下轮自动重连重试）: {exc}")
            rows = pd.DataFrame()
        if not rows.empty:
            rows = rows.copy()
            rows["time"] = pd.to_datetime(rows["time"])
            dropped = int(rows["batch_no"].isna().sum())
            if dropped:
                self.log(f"丢弃 {dropped} 条无批次号的记录")
            rows = rows.dropna(subset=["batch_no"])
            # 批次号统一字符串化：缓冲键、状态记录、文件名全链路同一类型
            rows["batch_no"] = rows["batch_no"].astype(str)
        if not rows.empty:
            self.last_row_at = time.time()
            for batch_no, group in rows.groupby("batch_no", sort=False):
                batch_no = str(batch_no)
                if batch_no in self.buffers:
                    self.buffers[batch_no] = pd.concat([self.buffers[batch_no], group])
                    continue
                if batch_no in self.state["reflowedBatches"]:
                    # 已收尾批次的迟到数据：忽略，绝不误触发当前批次收尾
                    self.log(f"[{batch_no}] 迟到数据 {len(group)} 条，已忽略（批次已回流）")
                    continue
                # 真正的新批次：先收尾其余在途批次
                for previous in [b for b in list(self.buffers) if b != batch_no]:
                    self.log(f"批次切换，收尾 {previous}")
                    self.finalize_batch(previous)
                self.buffers[batch_no] = group
                self.log(f"开始跟踪新批次 {batch_no}")
            self._save_buffers()
            if self.buffers:
                current = max(self.buffers, key=lambda b: self.buffers[b]["time"].max())
                self.predict_current(current)
            self._save_state()
        elif self.buffers and time.time() - self.last_row_at > idle:
            for batch_no in list(self.buffers):
                self.log(f"静默超过 {idle}s，收尾批次 {batch_no}")
                self.finalize_batch(batch_no)
        else:
            # 无新数据时也持续消化 pending 回流（导入服务恢复后自动补上）
            self.retry_pending_reflows()
        time.sleep(poll)

    def run(self) -> None:
        self.log(f"搬运工启动：工序={self.process_key} "
                 f"轮询={self.cfg.get('pollSeconds', 10)}s "
                 f"源={self.cfg['source']['mode']} 输出={self.out_dir}")
        while True:
            try:
                self._cycle()
            except Exception:
                # 主循环兜底：任何未预期异常只记日志，进程永不因单轮失败退出
                self.log("单轮处理异常（已忽略，继续运行）:\n" + traceback.format_exc())
                time.sleep(self.cfg.get("pollSeconds", 10))


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python -m ml.realtime_feeder <config.json>\n"
              "配置样例见 ml/feeder-config.example.json")
        sys.exit(1)
    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    Feeder(config).run()


if __name__ == "__main__":
    main()
