"""
文件名称：models
文件说明：单工序建模的算法族与评价指标模块，对应实施方案中的算法选型与算法对比试验
环节。提供三档模型：naive 基线（训练集均值）、Ridge 线性回归、直方图梯度提升树
（HistGradientBoostingRegressor），并统一输出 MAE / RMSE / R² 评价指标。
主要职责：
1. 提供统一接口的模型工厂，保证各算法可在相同特征表上公平对比。
2. 提供回归评价指标计算函数。
3. naive 基线用于界定模型有效性下限：打不赢基线的模型不进入后续环节。
开发者：czd
"""

import numpy as np
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def model_zoo(random_state: int = 42) -> dict[str, object]:
    """返回参与算法对比的模型族。key 为算法名，value 为未拟合的 sklearn 估计器。"""
    return {
        "naive_mean": DummyRegressor(strategy="mean"),
        "ridge": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("model", Ridge(alpha=1.0)),
            ]
        ),
        "hgbdt": HistGradientBoostingRegressor(
            max_iter=300,
            learning_rate=0.06,
            max_depth=4,
            l2_regularization=0.5,
            random_state=random_state,
        ),
    }


def evaluate(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """统一回归评价指标。"""
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)),
    }
