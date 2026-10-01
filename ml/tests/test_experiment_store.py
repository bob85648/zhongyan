import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ml import experiment_store


class ExperimentReportTests(unittest.TestCase):

    def test_historical_csv_contains_each_ranked_algorithm(self) -> None:
        report = {
            "trainedAt": "2026-01-01 00:00:00",
            "config": {"folds": 3},
            "results": [{
                "processKey": "drying",
                "horizonSeconds": 60,
                "ranking": ["ridge", "persistence"],
                "meanMae": {"ridge": 0.04, "persistence": 0.05},
                "skillPct": {"ridge": 20.0, "persistence": 0.0},
            }],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            report_path = root / "historical.json"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with patch.object(experiment_store, "EXPERIMENT_DIR", root / "experiments"), \
                    patch.object(experiment_store, "HISTORICAL_REPORT", report_path):
                content, media_type = experiment_store.report_bytes(
                    "historical-model-tournament", "csv")

        rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
        self.assertEqual("text/csv", media_type)
        self.assertEqual(["ridge", "persistence"], [row["algorithm"] for row in rows])
        self.assertEqual("drying", rows[0]["process_key"])


if __name__ == "__main__":
    unittest.main()
