"""实验后台进程入口。"""

from __future__ import annotations

import sys
import traceback

from ml.experiment_engine import publish_winner, run_tournament
from ml.experiment_store import now_text, read_state, update_state


def main() -> None:
    experiment_id, mode = sys.argv[1], sys.argv[2]
    try:
        state = read_state(experiment_id)
        if mode == "compare":
            update_state(experiment_id, status="RUNNING", stage="加载归档批次", startedAt=now_text())
            result = run_tournament(experiment_id, full_validation=False)
            current = read_state(experiment_id)
            if current.get("cancelRequested"):
                update_state(experiment_id, status="CANCELED", stage="任务已取消", finishedAt=now_text())
            else:
                update_state(experiment_id, status="COMPLETED", stage="七算法比较完成",
                             progressPct=100, finishedAt=now_text(), result=result)
        else:
            publication = publish_winner(experiment_id)
            current = read_state(experiment_id)
            if current.get("cancelRequested"):
                update_state(experiment_id, status="CANCELED", stage="发布验证已取消", finishedAt=now_text())
            else:
                update_state(experiment_id, status="PUBLISHED" if publication.get("published") else "REJECTED",
                             stage="模型已发布" if publication.get("published") else "发布验证未通过",
                             currentAlgorithm=publication.get("algorithm") or current.get("currentAlgorithm"),
                             progressPct=100, finishedAt=now_text(), publication=publication)
    except InterruptedError:
        update_state(experiment_id, status="CANCELED", stage="任务已取消",
                     finishedAt=now_text(), error=None)
    except Exception as exc:  # 后台任务必须把错误持久化给前端
        update_state(experiment_id, status="FAILED", stage="任务失败", finishedAt=now_text(),
                     error=f"{exc}\n{traceback.format_exc(limit=4)}")


if __name__ == "__main__":
    main()
