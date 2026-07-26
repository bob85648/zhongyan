"""
文件名称：chain_simulation
文件说明：全流程耦合闭环仿真模块，对应实施方案 2027年3月-4月的"多级传递模型搭建、
全流程集成模型闭环测试、单工序独立仿真与全流程耦合仿真差异对比、误差溯源"任务。
以工序间线性传递函数（下游入口 ≈ a × 上游出口 + b，训练集拟合）连接各单工序模型，
形成多级传递函数链：链首以实测原料状态起步，此后每级仅使用上游预测值与本工序控制量
进行预测，模拟真实部署中"中间工序无实测、逐级前推"的闭环场景。
主要职责：
1. 在训练批次上拟合工序间水分/温度传递函数。
2. 对测试批次执行独立仿真（各工序用实测入口）与耦合仿真（各工序用上游预测入口）。
3. 输出逐工序对比结果，支撑误差传播分析与溯源。
开发者：czd
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .dataset import feature_columns
from .process_chain import CHAIN, UPSTREAM
from .train_single import TrainedTarget


@dataclass(frozen=True)
class TransferLink:
    """工序间线性传递函数：downstream_in ≈ slope * upstream_out + intercept。"""

    slope: float
    intercept: float

    def apply(self, upstream_value: float) -> float:
        return self.slope * upstream_value + self.intercept


def fit_transfer_links(
    tables: dict[str, pd.DataFrame], train_index: pd.Index
) -> dict[tuple[str, str], TransferLink]:
    """在训练批次上拟合上游出口 -> 下游入口的线性传递函数（水分与温度分别拟合）。"""
    links: dict[tuple[str, str], TransferLink] = {}
    for stage in CHAIN:
        up_key = UPSTREAM[stage.key]
        if up_key is None:
            continue
        up_table = tables[up_key]
        down_table = tables[stage.key]
        idx = train_index.intersection(up_table.index).intersection(down_table.index)

        pairs = [("target_out_moisture", "in_moisture_mean", "moisture")]
        if "in_temp_mean" in down_table.columns and "target_out_temp" in up_table.columns:
            pairs.append(("target_out_temp", "in_temp_mean", "temp"))

        for up_col, down_col, link_kind in pairs:
            x = up_table.loc[idx, up_col].to_numpy()
            y = down_table.loc[idx, down_col].to_numpy()
            slope, intercept = np.polyfit(x, y, 1)
            links[(stage.key, link_kind)] = TransferLink(float(slope), float(intercept))
    return links


def run_chain(
    tables: dict[str, pd.DataFrame],
    trained: dict[tuple[str, str], TrainedTarget],
    links: dict[tuple[str, str], TransferLink],
    eval_index: pd.Index,
    train_index: pd.Index,
) -> pd.DataFrame:
    """对指定批次执行独立仿真与耦合闭环仿真，返回逐（批次, 工序, 目标）对比明细。

    - 独立仿真：每个工序使用实测入口特征（衡量单工序模型自身精度）。
    - 耦合仿真：链首用实测原料入口；此后各工序入口水分/温度替换为传递函数作用后的
      上游预测值，入口波动特征（in_moisture_std）用训练批次均值近似，模拟部署时
      中间实测缺失的真实闭环。
    """
    rows: list[dict[str, object]] = []

    for batch_index in eval_index:
        chained_outputs: dict[tuple[str, str], float] = {}
        for stage in CHAIN:
            table = tables[stage.key]
            if batch_index not in table.index:
                continue
            feats = feature_columns(table)
            measured = table.loc[[batch_index], feats].copy()

            chained = measured.copy()
            up_key = UPSTREAM[stage.key]
            if up_key is not None:
                up_pred_m = chained_outputs.get((up_key, "target_out_moisture"))
                if up_pred_m is not None and "in_moisture_mean" in chained.columns:
                    chained.loc[:, "in_moisture_mean"] = links[
                        (stage.key, "moisture")
                    ].apply(up_pred_m)
                if "in_moisture_std" in chained.columns:
                    chained.loc[:, "in_moisture_std"] = float(
                        table.loc[table.index.intersection(train_index), "in_moisture_std"].mean()
                    )
                up_pred_t = chained_outputs.get((up_key, "target_out_temp"))
                if up_pred_t is not None and "in_temp_mean" in chained.columns:
                    chained.loc[:, "in_temp_mean"] = links[
                        (stage.key, "temp")
                    ].apply(up_pred_t)

            for target in [c for c in table.columns if c.startswith("target_")]:
                result = trained[(stage.key, target)]
                y_true = float(table.loc[batch_index, target])
                pred_ind = float(result.model.predict(measured[result.features])[0])
                pred_chn = float(result.model.predict(chained[result.features])[0])
                chained_outputs[(stage.key, target)] = pred_chn
                rows.append(
                    {
                        "batch_index": int(batch_index),
                        "stage": stage.key,
                        "target": target,
                        "y_true": y_true,
                        "pred_independent": pred_ind,
                        "pred_chained": pred_chn,
                    }
                )

    return pd.DataFrame(rows)


def stage_error_summary(chain_result: pd.DataFrame) -> pd.DataFrame:
    """按工序汇总耦合 vs 独立仿真误差，并计算耦合额外误差（误差溯源依据）。"""
    moisture = chain_result[chain_result["target"] == "target_out_moisture"]
    summary = (
        moisture.assign(
            err_independent=(moisture["pred_independent"] - moisture["y_true"]).abs(),
            err_chained=(moisture["pred_chained"] - moisture["y_true"]).abs(),
        )
        .groupby("stage")
        .agg(
            mae_independent=("err_independent", "mean"),
            mae_chained=("err_chained", "mean"),
        )
    )
    summary["coupling_extra_mae"] = summary["mae_chained"] - summary["mae_independent"]
    order = [s.key for s in CHAIN]
    return summary.reindex(order)
