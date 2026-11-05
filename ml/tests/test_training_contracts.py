import tempfile
import unittest
from pathlib import Path

import pandas as pd

from ml.closed_loop.real_data import (
    NORMAL_LABEL,
    PROCESS_SPECS,
    ProcessData,
    load_directory,
    normal_segment,
)
from ml.publication import publication_rejection_reason


class RealDataContractTests(unittest.TestCase):

    def test_load_directory_recursively_discovers_process_files(self) -> None:
        spec = PROCESS_SPECS[0]
        with tempfile.TemporaryDirectory() as temp_dir:
            nested = Path(temp_dir) / "松散回潮"
            nested.mkdir()
            path = nested / "BATCH-001.xlsx"
            pd.DataFrame({
                "时间": pd.date_range("2026-01-01", periods=3, freq="10s"),
                spec.target: [12.0, 12.1, 12.2],
                f"{spec.target}-有效性": [NORMAL_LABEL] * 3,
                f"{spec.target}-批次": ["BATCH-001"] * 3,
            }).to_excel(path, index=False)

            datasets = load_directory(temp_dir)

        self.assertEqual(1, len(datasets))
        self.assertEqual("loosening", datasets[0].spec.key)
        self.assertEqual("BATCH-001", datasets[0].batch_no)

    def test_normal_segment_filters_labels_and_target_range(self) -> None:
        spec = PROCESS_SPECS[0]
        index = pd.date_range("2026-01-01", periods=4, freq="10s")
        data = ProcessData(
            spec=spec,
            source_file="BATCH-001.xlsx",
            batch_no="BATCH-001",
            values=pd.DataFrame({spec.target: [-4.0, 12.0, 30.0, -3.0]}, index=index),
            validity=pd.DataFrame(
                {spec.target: ["料头", NORMAL_LABEL, NORMAL_LABEL, "料尾"]},
                index=index,
            ),
        )

        segment = normal_segment(data)

        self.assertEqual([12.0], segment[spec.target].tolist())


class PublicationGateTests(unittest.TestCase):

    def test_rejects_non_positive_skill_without_existing_model(self) -> None:
        reason = publication_rejection_reason({"cv_skill_pct": 0.0}, None)
        self.assertIn("必须大于 0", reason)

    def test_rejects_excessive_regression_from_existing_model(self) -> None:
        reason = publication_rejection_reason(
            {"cv_skill_pct": 6.9},
            {"version": "v1", "cv_skill_pct": 10.0},
        )
        self.assertIn("退化超过", reason)

    def test_accepts_positive_skill_within_tolerance(self) -> None:
        reason = publication_rejection_reason(
            {"cv_skill_pct": 7.1},
            {"version": "v1", "cv_skill_pct": 10.0},
        )
        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
