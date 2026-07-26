"""
文件名称：realtime_feeder
文件说明：实时数据搬运工（参考实现，可直接部署）。三件事：
1. 实时预测：周期性从数据源取增量数据，滚动维护当前批次窗口，调用预测服务
   /predict-latest，把预测值与预警判定写入 jsonl 日志（供大屏/MES 消费）。
2. 数据回流：流数据按批次号累积，批次结束（批次号变更或静默超时）后组装成
   标准三列组宽表 xlsx，调用统一导入接口——分析库入库 + 训练数据区归档 +
   预测序列一次到账，与页面手工上传完全同一条链路。
3. 自动重训：回流新批次计满 N 个后自动触发该工序训练，实现"数据越攒越多、
   模型越用越准"的闭环，无需人工值守。
数据源适配（工厂接入唯一要改的地方）：实现 fetch_new_rows(marker) -> (rows, marker)
即可，本文件自带两个参考适配器——PostgresSource（数采落中间库场景，长表：
collect_time/batch_no/metric_name/metric_value）与 DirectorySource（数采写
CSV 文件场景）。详见 docs/extension-and-realtime-guide.md 第四节。
开发者：czd
运行方式：python -m ml.realtime_feeder <config.json>
依赖：核心依赖同 ml/requirements.txt；postgres 模式另需 pip install psycopg2-binary
"""

import io
import json
import sys
import time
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
    marker 为自增 id 水位，按 id 增量拉取，绝不重复消费。"""

    def __init__(self, cfg: dict) -> None:
        import psycopg2  # 延迟导入：仅 postgres 模式需要

        self.conn = psycopg2.connect(
            host=cfg.get("host", "localhost"), port=cfg.get("port", 5432),
            dbname=cfg["dbname"], user=cfg["user"], password=cfg["password"])
        self.conn.autocommit = True
        self.table = cfg["table"]

    def fetch_new_rows(self, marker) -> tuple[pd.DataFrame, object]:
        last_id = int(marker or 0)
        with self.conn.cursor() as cur:
            cur.execute(
                f"SELECT id, collect_time, batch_no, metric_name, metric_value "
                f"FROM {self.table} WHERE id > %s ORDER BY id", (last_id,))
            rows = cur.fetchall()
        if not rows:
            return pd.DataFrame(), marker
        frame = pd.DataFrame(
            rows, columns=["id", "time", "batch_no", "metric", "value"])
        new_marker = int(rows[-1][0])
        return frame.drop(columns=["id"]), new_marker


class DirectorySource:
    """数采按 CSV 落文件场景。目录内 *.csv，列：time,batch_no,metric_name,metric_value。
    marker 为已消费的最大时间戳，按时间增量拉取。"""

    def __init__(self, cfg: dict) -> None:
        self.path = Path(cfg["path"])

    def fetch_new_rows(self, marker) -> tuple[pd.DataFrame, object]:
        last_time = pd.Timestamp(marker) if marker else pd.Timestamp.min
        frames = []
        for file in sorted(self.path.glob("*.csv")):
            frame = pd.read_csv(file, names=["time", "batch_no", "metric", "value"],
                                header=0)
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
        self.state_path = self.out_dir / f"state-{self.process_key}.json"
        self.state = self._load_state()
        self.buffers: dict[str, pd.DataFrame] = {}
        self.last_row_at = time.time()

    def _load_state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"marker": None, "newBatchesSinceTrain": 0, "reflowedBatches": []}

    def _save_state(self) -> None:
        self.state_path.write_text(
            json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")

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

    # ---- 2. 批次回流 ----
    def finalize_batch(self, batch_no: str) -> None:
        buffer = self.buffers.pop(batch_no, None)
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
        # 流数据无有效性标签列，清洗依赖目标物理范围兜底；批次列供工序/批次识别
        frame[f"{self.target}-批次"] = batch_no
        output = io.BytesIO()
        frame.to_excel(output, index=False)
        try:
            result = post_multipart_file(
                reflow["importUrl"], f"{batch_no}.xlsx", output.getvalue())
        except Exception as exc:
            self.log(f"[{batch_no}] 回流导入失败: {exc}")
            return
        self.log(f"[{batch_no}] 已回流统一导入: {json.dumps(result.get('data', {}), ensure_ascii=False)[:200]}")
        self.state["reflowedBatches"] = (self.state["reflowedBatches"] + [batch_no])[-200:]
        self.state["newBatchesSinceTrain"] += 1
        self._save_state()
        self.maybe_train(reflow)

    # ---- 3. 自动重训 ----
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

    # ---- 主循环 ----
    def run(self) -> None:
        poll = self.cfg.get("pollSeconds", 10)
        idle = self.cfg.get("batchIdleSeconds", 120)
        self.log(f"搬运工启动：工序={self.process_key} 轮询={poll}s "
                 f"源={self.cfg['source']['mode']} 输出={self.out_dir}")
        while True:
            try:
                rows, self.state["marker"] = self.source.fetch_new_rows(self.state["marker"])
            except Exception as exc:
                self.log(f"数据源读取失败（下轮重试）: {exc}")
                time.sleep(poll)
                continue
            if not rows.empty:
                rows = rows.copy()
                rows["time"] = pd.to_datetime(rows["time"])
                self.last_row_at = time.time()
                # sort=False：按流内先后顺序处理批次，保证旧批次先收尾再开新批次
                for batch_no, group in rows.groupby("batch_no", sort=False):
                    if batch_no in self.buffers:
                        self.buffers[batch_no] = pd.concat([self.buffers[batch_no], group])
                    else:
                        # 新批次出现 => 之前的批次视为结束，触发回流
                        for previous in [b for b in list(self.buffers) if b != batch_no]:
                            self.log(f"批次切换，收尾 {previous}")
                            self.finalize_batch(previous)
                        self.buffers[str(batch_no)] = group
                        self.log(f"开始跟踪新批次 {batch_no}")
                current = max(self.buffers, key=lambda b: self.buffers[b]["time"].max())
                self.predict_current(current)
                self._save_state()
            elif self.buffers and time.time() - self.last_row_at > idle:
                for batch_no in list(self.buffers):
                    self.log(f"静默超过 {idle}s，收尾批次 {batch_no}")
                    self.finalize_batch(batch_no)
            time.sleep(poll)


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python -m ml.realtime_feeder <config.json>\n"
              "配置样例见 ml/feeder-config.example.json")
        sys.exit(1)
    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    Feeder(config).run()


if __name__ == "__main__":
    main()
