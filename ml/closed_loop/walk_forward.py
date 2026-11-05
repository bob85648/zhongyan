"""
文件名称：walk_forward
文件说明：批次滚动闭环迭代模块，对应实施方案 2027年6月-9月的"新增现场样本纳入数据
集、基于新数据迭代调参、持续闭环优化"任务。以前 30 个批次为初始训练集（对应方案
"归集≥30个生产批次历史数据"），随后按批次时间顺序逐批预测→纳入样本→定期重训，
并与"一次训练后冻结"的对照模型对比，量化闭环迭代在工况漂移下的收益。
主要职责：
1. 以链式耦合仿真方式对每个新批次给出全流程末端（贮丝出柜含水率）预测。
2. 每累计若干新批次重训一次全部单工序模型与传递函数（闭环迭代组）。
3. 与冻结模型对照，输出逐批次绝对误差序列，支撑漂移场景下的收益分析。
开发者：czd
"""

import pandas as pd

from .chain_simulation import fit_transfer_links, run_chain
from .train_single import train_all_stages

INITIAL_TRAIN_BATCHES = 30
RETRAIN_EVERY = 5
# 闭环迭代组重训时仅使用最近 RECENT_WINDOW 个批次：工况会漂移，近期样本更能代表
# 当前产线状态，滑窗重训比全量累计能更快适应漂移
RECENT_WINDOW = 50
FINAL_STAGE = "storage"
FINAL_TARGET = "target_out_moisture"


def _train_on(
    tables: dict[str, pd.DataFrame], train_index: pd.Index
) -> tuple[dict, dict]:
    """在指定批次集合上训练全部模型与传递函数。

    说明：train_all_stages 内部按 60/20/20 再切分训练/验证做算法选型，
    这里传入的表已限定为"当前已累计的历史批次"，因此不存在未来信息。
    """
    sub_tables = {k: t.loc[t.index.intersection(train_index)] for k, t in tables.items()}
    trained, _ = train_all_stages(sub_tables)
    links = fit_transfer_links(sub_tables, train_index)
    return trained, links


def run_walk_forward(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """执行批次滚动闭环迭代，返回逐批次误差明细（闭环迭代组 vs 冻结组）。"""
    all_index = tables[FINAL_STAGE].index.sort_values()
    initial = all_index[:INITIAL_TRAIN_BATCHES]
    stream = all_index[INITIAL_TRAIN_BATCHES:]

    frozen_trained, frozen_links = _train_on(tables, initial)
    adaptive_state = [frozen_trained, frozen_links]

    rows: list[dict[str, object]] = []
    accumulated = list(initial)
    since_retrain = 0

    for batch_index in stream:
        recent_index = pd.Index(accumulated[-RECENT_WINDOW:])
        eval_index = pd.Index([batch_index])

        for group, (trained, links) in (
            ("adaptive", adaptive_state),
            ("frozen", (frozen_trained, frozen_links)),
        ):
            base_index = recent_index if group == "adaptive" else pd.Index(initial)
            result = run_chain(tables, trained, links, eval_index, base_index)
            final = result[
                (result["stage"] == FINAL_STAGE) & (result["target"] == FINAL_TARGET)
            ]
            if final.empty:
                continue
            row = final.iloc[0]
            rows.append(
                {
                    "batch_index": int(batch_index),
                    "group": group,
                    "y_true": row["y_true"],
                    "pred_chained": row["pred_chained"],
                    "abs_error": abs(row["pred_chained"] - row["y_true"]),
                }
            )

        # 新批次纳入样本集；每累计 RETRAIN_EVERY 个批次以最近滑窗重训闭环迭代组
        accumulated.append(batch_index)
        since_retrain += 1
        if since_retrain >= RETRAIN_EVERY:
            adaptive_state[0], adaptive_state[1] = _train_on(
                tables, pd.Index(accumulated[-RECENT_WINDOW:])
            )
            since_retrain = 0

    return pd.DataFrame(rows)
