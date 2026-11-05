"""
文件名称：train_single
文件说明：单工序分步模型训练与算法对比模块，对应实施方案 2026年12月-2027年1月的
"单工序模型搭建、算法选型、离线训练、算法对比试验"任务。对工序链上每个工序、每个
出口目标，训练 naive / Ridge / HGBDT 三档模型，在验证集上选型，在测试集上给出最终
对比指标。
主要职责：
1. 逐工序、逐目标完成三档模型训练。
2. 依据验证集 MAE 选择最优算法，测试集上仅评估一次，避免测试集参与选型。
3. 输出选型结果与对比指标明细，返回已拟合的最优模型供闭环仿真使用。
开发者：czd
"""

from dataclasses import dataclass, field

import pandas as pd

from .dataset import chrono_split, feature_columns, target_columns
from .models import evaluate, model_zoo
from .process_chain import STAGE_BY_KEY


@dataclass
class TrainedTarget:
    """单个（工序, 目标）的训练结果。"""

    stage_key: str
    target: str
    best_algo: str
    model: object
    features: list[str]
    val_metrics: dict[str, dict[str, float]] = field(default_factory=dict)
    test_metrics: dict[str, dict[str, float]] = field(default_factory=dict)


def train_all_stages(
    tables: dict[str, pd.DataFrame],
    train_ratio: float = 0.6,
    val_ratio: float = 0.2,
) -> tuple[dict[tuple[str, str], TrainedTarget], pd.DataFrame]:
    """训练全部（工序, 目标）模型，返回模型字典与对比指标明细表。"""
    trained: dict[tuple[str, str], TrainedTarget] = {}
    rows: list[dict[str, object]] = []

    for stage_key, table in tables.items():
        feats = feature_columns(table)
        train_df, val_df, test_df = chrono_split(table, train_ratio, val_ratio)

        for target in target_columns(table):
            result = TrainedTarget(
                stage_key=stage_key, target=target, best_algo="", model=None, features=feats
            )
            fitted: dict[str, object] = {}
            for algo, model in model_zoo().items():
                model.fit(train_df[feats], train_df[target])
                fitted[algo] = model
                val_pred = model.predict(val_df[feats])
                result.val_metrics[algo] = evaluate(val_df[target].to_numpy(), val_pred)

            # 验证集 MAE 最小者当选；测试集仅对全部算法各评估一次用于报告
            best_algo = min(result.val_metrics, key=lambda a: result.val_metrics[a]["mae"])
            result.best_algo = best_algo
            result.model = fitted[best_algo]

            for algo, model in fitted.items():
                test_pred = model.predict(test_df[feats])
                result.test_metrics[algo] = evaluate(test_df[target].to_numpy(), test_pred)
                rows.append(
                    {
                        "stage": stage_key,
                        "stage_name": STAGE_BY_KEY[stage_key].name,
                        "target": target,
                        "algo": algo,
                        "selected": algo == best_algo,
                        "val_mae": result.val_metrics[algo]["mae"],
                        "test_mae": result.test_metrics[algo]["mae"],
                        "test_rmse": result.test_metrics[algo]["rmse"],
                        "test_r2": result.test_metrics[algo]["r2"],
                    }
                )

            trained[(stage_key, target)] = result

    report = pd.DataFrame(rows)
    return trained, report
