import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import itertools

import pandas as pd
from ml import replay
from ml.live_prediction import PredictLatestRequest, predict_window
from ml.closed_loop.real_data import PROCESS_SPECS


SPEC = next(s for s in PROCESS_SPECS if s.key == "drying")
STORED = SimpleNamespace(version="v20260914-1", meta={"algo": "test", "model_format": "torch"})


def samples(count=45):
    return [{"time": t.strftime("%Y-%m-%d %H:%M:%S"), "batchNo": "batch-a",
             "values": {SPEC.target: 12 + i / 100}}
            for i, t in enumerate(pd.date_range("2026-01-01 10:00:00", periods=count, freq="10s"))]


def predictor(req, stored):
    t = req.rows[-1]["time"]
    value = req.rows[-1]["values"][SPEC.target]
    if value is None:
        raise ValueError("缺失")
    return {"currentTime": t, "forecastTime": (pd.Timestamp(t) + pd.Timedelta(seconds=req.horizonSeconds)).strftime("%Y-%m-%d %H:%M:%S"),
            "currentValue": value, "predictedValue": value + .06, "alert": False,
            "baseline": value, "alertBand": .5}


class ReplayCausalityTests(unittest.TestCase):
    def test_future_truth_arrives_only_at_target_time_for_both_horizons(self):
        for horizon in (60, 300):
            seen = []
            def spy(req, stored):
                seen.append([r["time"] for r in req.rows])
                return predictor(req, stored)
            engine = replay.ReplayEngine(SPEC, STORED, horizon, spy)
            rows = samples()
            for index, sample in enumerate(rows):
                event, _ = engine.step(sample)
                self.assertEqual(sample["time"], seen[-1][-1])
                self.assertTrue(all(t <= sample["time"] for t in seen[-1]))
                self.assertIsNone(event["prediction"]["actualValue"])
                self.assertEqual(max(0, index + 1 - horizon // 10), engine.metrics()["evaluated"])
            self.assertEqual(horizon // 10, engine.metrics()["pending"])

    def test_gaps_invalid_truth_and_batch_switch_do_not_score(self):
        rows = samples(9)
        rows[6]["values"][SPEC.target] = None
        engine = replay.ReplayEngine(SPEC, STORED, 60, predictor)
        for row in rows[:8]:
            engine.step(row)
        self.assertEqual(1, engine.metrics()["evaluated"])
        self.assertEqual(1, engine.metrics()["unavailable"])
        rows[8]["batchNo"] = "batch-b"
        engine.step(rows[8])
        self.assertEqual(1, len(engine.window))
        self.assertEqual(1, engine.metrics()["evaluated"])

    def test_window_validation_rejects_duplicate_gap_and_invalid_latest(self):
        rows = samples(64)
        req = PredictLatestRequest(processKey="drying", rows=rows)
        with patch("ml.experiment_engine.predict_deep_latest", return_value=(pd.Timestamp(rows[-1]["time"]), 12.63, .1)):
            self.assertEqual("2026-01-01 10:11:30", predict_window(req, STORED)["forecastTime"])
            for changed in (rows[:-1], rows[:30] + rows[31:], rows[:-1] + [rows[-2]]):
                with self.assertRaises(ValueError):
                    predict_window(PredictLatestRequest(processKey="drying", rows=changed), STORED)
            rows[-1]["values"][SPEC.target] = None
            with self.assertRaises(ValueError):
                predict_window(req, STORED)


class ReplayPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch.object(replay, "DIRECTORY", Path(self.tmp.name))
        self.patch.start()

    def tearDown(self):
        self.patch.stop(); self.tmp.cleanup()

    def seed(self, identity="replay-test"):
        state = {"id": identity, "stage": "预测中", "modelVersion": STORED.version, "algo": "test",
                 "horizonSeconds": 60, "exposure": "unconfirmed", "position": 0}
        with replay.db() as conn:
            conn.execute("INSERT INTO sessions VALUES (?, 'RUNNING', 'RUN', ?)", (identity, replay.dump(state)))
        return identity

    def test_control_and_recovery_preserve_events_and_terminal_state(self):
        identity = self.seed()
        with replay.db() as conn:
            conn.execute("INSERT INTO events VALUES (?, 1, ?)", (identity, '{"seq":1}'))
        self.assertEqual("PAUSE", replay.control(identity, "pause")["command"])
        self.assertEqual("RUN", replay.control(identity, "resume")["command"])
        replay.recover()
        self.assertEqual("INTERRUPTED", replay.get_session(identity)["status"])
        self.assertEqual(1, len(replay.get_session(identity)["events"]))
        self.assertEqual([], replay.get_session(identity, 1)["events"])
        replay.finish(identity, "COMPLETED")
        self.assertEqual("INTERRUPTED", replay.get_session(identity)["status"])

    def test_report_uses_only_arrived_truth_and_matches_metrics(self):
        identity = self.seed()
        engine = replay.ReplayEngine(SPEC, STORED, 60, predictor)
        for row in samples(10):
            event, _ = engine.step(row)
            with replay.db() as conn:
                conn.execute("INSERT INTO events VALUES (?,?,?)", (identity, event["seq"], replay.dump(event)))
        exported = list(csv.DictReader(io.StringIO(replay.report(identity).decode("utf-8-sig"))))
        scored = [r for r in exported if r["actualValue"]]
        self.assertEqual(engine.metrics()["evaluated"], len(scored))
        self.assertEqual(6, sum(r["actualValue"] == "" for r in exported))
        self.assertAlmostEqual(engine.metrics()["mae"], sum(abs(float(r["error"])) for r in scored) / len(scored))

    def test_stop_does_not_get_overwritten_by_worker_finish(self):
        identity = self.seed()
        replay.control(identity, "stop")
        replay.finish(identity, "FAILED", "late worker error")
        self.assertEqual("STOPPED", replay.get_session(identity)["status"])

    def workbook(self, count=40):
        frame = pd.DataFrame({"时间": pd.date_range("2026-01-01 10:00:00", periods=count, freq="10s"),
                              SPEC.target: [12 + i / 100 for i in range(count)],
                              SPEC.target + "-有效性": ["正常"] * count,
                              SPEC.target + "-批次": ["batch-a"] * count})
        content = io.BytesIO()
        frame.to_excel(content, index=False)
        return content.getvalue()

    def test_evaluation_upload_is_isolated_and_creation_snapshots_input(self):
        archive = Path(self.tmp.name) / "training-archive"
        with patch.object(replay, "ARCHIVE", archive), patch.object(replay, "selected_model", return_value=SimpleNamespace(
                version=STORED.version, meta={"algo": "test", "train_batches": ["batch-a"]})), \
                patch.object(replay.subprocess, "Popen"):
            source = replay.upload_input(self.workbook(), "new.xlsx")[0]
            self.assertFalse(archive.exists())
            task = replay.create(source["id"], "drying", 60, STORED.version, 10)
            self.assertEqual("training", task["exposure"])
            with self.assertRaisesRegex(ValueError, "已有回放"):
                replay.create(source["id"], "drying", 60, STORED.version, 10)
            original = replay.source_path(source)
            saved = replay.DIRECTORY / task["id"] / task["snapshot"]
            frozen = saved.read_bytes()
            original.write_bytes(b"source changed after job creation")
            self.assertEqual(frozen, saved.read_bytes())
            self.assertFalse(archive.exists())

    def test_worker_speed_does_not_change_predictions_or_csv(self):
        stored = SimpleNamespace(version=STORED.version, meta={"algo": "test"})
        real_engine = replay.ReplayEngine
        source = replay.upload_input(self.workbook(), "speed.xlsx")[0]
        results = []
        with patch.object(replay, "selected_model", return_value=stored), patch.object(replay.subprocess, "Popen"), \
                patch.object(replay, "ReplayEngine", side_effect=lambda spec, model, horizon: real_engine(spec, model, horizon, predictor)):
            for speed in (1, 10, 60):
                task = replay.create(source["id"], "drying", 60, STORED.version, speed)
                ticks = itertools.count()
                with patch.object(replay.time, "sleep"), patch.object(replay.time, "monotonic", side_effect=lambda: next(ticks) * 1000):
                    replay.run(task["id"])
                finished = replay.get_session(task["id"])
                self.assertEqual("COMPLETED", finished["status"])
                results.append((finished["events"], finished["metrics"]))
                rows = list(csv.DictReader(io.StringIO(replay.report(task["id"]).decode("utf-8-sig"))))
                self.assertEqual(finished["metrics"]["evaluated"], len([r for r in rows if r["actualValue"]]))
            self.assertEqual(results[0], results[1])
            self.assertEqual(results[1], results[2])


if __name__ == "__main__":
    unittest.main()
