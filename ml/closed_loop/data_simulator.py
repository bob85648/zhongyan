"""
文件名称：data_simulator
文件说明：制丝工序链批次时序数据模拟器。在真实历史批次数据归集完成前，按工艺鱼骨图
的质量指标目标值生成物理合理的分钟级批次时序数据：水分沿工序链逐级传递，控制量围绕
设定值波动，含环境扰动、传感噪声、缺失值、离群点以及中途工况漂移，用于闭环建模原型
的训练与验证。真实数据接入后，仅需以相同的长表结构替换本模块输出。
主要职责：
1. 逐批次生成各工序的控制量、入口、出口分钟级时序（隐藏真值方程 + 传感噪声）。
2. 注入缺失值与离群点，模拟原始数据痛点，供清洗环节处理。
3. 在批次序列中段注入烘丝效率漂移，模拟设备检修后工况变化，用于闭环迭代验证。
开发者：czd
"""

import numpy as np
import pandas as pd

from .process_chain import CHAIN

# 批次内分钟数范围与传输延迟（分钟）
BATCH_MINUTES_RANGE = (80, 110)
TRANSPORT_DELAY = 4
# 漂移注入点：该批次序号之后烘丝脱水效率整体上移（模拟检修后工况变化）
DRIFT_AFTER_BATCH = 78
DRIFT_DRY_SHIFT = 0.55  # 漂移后烘丝额外脱水量（水分百分点）

MISSING_RATE = 0.012
OUTLIER_RATE = 0.004


def _ar1(rng: np.random.Generator, n: int, sigma: float, rho: float = 0.85) -> np.ndarray:
    """生成 AR(1) 平稳噪声序列，模拟控制回路的缓变波动。"""
    noise = np.zeros(n)
    eps = rng.normal(0.0, sigma * np.sqrt(1 - rho**2), n)
    for i in range(1, n):
        noise[i] = rho * noise[i - 1] + eps[i]
    return noise


def _delay(series: np.ndarray, minutes: int) -> np.ndarray:
    """物料传输延迟：下游入口序列相对上游出口滞后若干分钟。"""
    delayed = np.empty_like(series)
    delayed[:minutes] = series[0]
    delayed[minutes:] = series[:-minutes]
    return delayed


def _smooth(series: np.ndarray, window: int = 5) -> np.ndarray:
    """贮柜/输送混合平滑效应。"""
    return pd.Series(series).rolling(window, min_periods=1).mean().to_numpy()


class BatchSimulator:
    """按批次生成工序链分钟级时序数据（长表）。

    drift=True 时在 DRIFT_AFTER_BATCH 之后注入烘丝效率漂移，用于闭环迭代实验；
    算法对比与耦合仿真实验应使用 drift=False 的无漂移数据，以免混淆问题来源。
    """

    def __init__(self, seed: int = 20260726, drift: bool = False):
        self.rng = np.random.default_rng(seed)
        self.drift = drift

    def simulate(self, n_batches: int = 120) -> pd.DataFrame:
        frames = [self._simulate_batch(i) for i in range(n_batches)]
        return pd.concat(frames, ignore_index=True)

    # ------------------------------------------------------------------
    def _simulate_batch(self, batch_index: int) -> pd.DataFrame:
        rng = self.rng
        n = int(rng.integers(*BATCH_MINUTES_RANGE))
        batch_no = f"BATCH-{batch_index + 1:04d}"

        # 批次级环境与原料：含季节性慢漂移，保证批次间存在可学习的差异
        season = np.sin(batch_index / 18.0)
        amb_temp = 26.0 + 4.0 * season + rng.normal(0, 1.5)
        amb_rh = 60.0 + 8.0 * season + rng.normal(0, 3.0)
        raw_moisture = 12.0 + 0.35 * season + rng.normal(0, 0.45)

        drift = (
            DRIFT_DRY_SHIFT if self.drift and batch_index >= DRIFT_AFTER_BATCH else 0.0
        )

        records: list[pd.DataFrame] = []

        def emit(stage_key: str, var: str, series: np.ndarray) -> None:
            records.append(
                pd.DataFrame(
                    {
                        "batch_no": batch_no,
                        "batch_index": batch_index,
                        "stage": stage_key,
                        "variable": var,
                        "minute": np.arange(len(series)),
                        "value": series,
                        "amb_temp": amb_temp,
                        "amb_rh": amb_rh,
                    }
                )
            )

        controls: dict[str, dict[str, np.ndarray]] = {}
        for stage in CHAIN:
            per_stage: dict[str, np.ndarray] = {}
            for ctrl in stage.controls:
                setpoint_bias = rng.normal(0.0, ctrl.sigma * 0.6)
                series = ctrl.nominal + setpoint_bias + _ar1(rng, n, ctrl.sigma)
                per_stage[ctrl.key] = series
                emit(stage.key, f"ctrl_{ctrl.key}", series)
            controls[stage.key] = per_stage

        # ---------------- 隐藏真值方程：水分/温度沿链传递 ----------------
        in_m = raw_moisture + _ar1(rng, n, 0.18)
        in_t = amb_temp + _ar1(rng, n, 0.8)
        emit("loosening", "in_moisture", in_m)
        emit("loosening", "in_temp", in_t)

        c = controls["loosening"]
        loos_m = in_m + 0.62 * c["water_flow"] + 0.24 * c["steam_flow"] \
            - 0.020 * (amb_temp - 25.0) + 0.006 * (amb_rh - 60.0) + _ar1(rng, n, 0.12)
        loos_t = 30.0 + 7.4 * c["steam_flow"] + 0.16 * in_t + _ar1(rng, n, 0.9)
        emit("loosening", "out_moisture", loos_m)
        emit("loosening", "out_temp", loos_t)

        cas_in_m = _smooth(_delay(loos_m, TRANSPORT_DELAY)) * 0.995
        cas_in_t = _smooth(_delay(loos_t, TRANSPORT_DELAY)) * 0.90
        emit("casing", "in_moisture", cas_in_m)
        emit("casing", "in_temp", cas_in_t)
        c = controls["casing"]
        cas_m = 0.97 * cas_in_m + 0.55 * c["casing_flow"] + 0.30 * c["steam_flow"] \
            + _ar1(rng, n, 0.10)
        cas_t = 18.0 + 0.28 * cas_in_t + 2.8 * c["steam_flow"] + _ar1(rng, n, 0.8)
        emit("casing", "out_moisture", cas_m)
        emit("casing", "out_temp", cas_t)

        # 切叶丝 + 贮叶在传递中体现为小幅水分损失
        ht_in_m = _smooth(_delay(cas_m, TRANSPORT_DELAY)) * 0.985 - 0.50
        ht_in_t = _smooth(_delay(cas_t, TRANSPORT_DELAY)) * 0.92
        emit("ht", "in_moisture", ht_in_m)
        emit("ht", "in_temp", ht_in_t)
        c = controls["ht"]
        ht_m = ht_in_m + 0.085 * c["steam_flow"] + _ar1(rng, n, 0.08)
        ht_t = 36.0 + 4.9 * c["steam_flow"] + 0.06 * ht_in_t + _ar1(rng, n, 0.7)
        emit("ht", "out_moisture", ht_m)
        emit("ht", "out_temp", ht_t)

        dry_in_m = _smooth(_delay(ht_m, TRANSPORT_DELAY))
        dry_in_t = _smooth(_delay(ht_t, TRANSPORT_DELAY)) * 0.95
        emit("drying", "in_moisture", dry_in_m)
        emit("drying", "in_temp", dry_in_t)
        c = controls["drying"]
        # 脱水量：随筒壁/热风温度上升、随喂料量上升而下降；烘丝是链上非线性最强的
        # 工序，包含温度-入口水分交互与热风温度二次效应
        removal = 5.90 + drift \
            + 0.095 * (c["cyl_temp"] - 135.0) \
            + 0.052 * (c["air_temp"] - 95.0) \
            - 0.0022 * (c["feed_rate"] - 4200.0) \
            + 0.58 * (dry_in_m - 18.90) \
            - 0.060 * (c["cyl_temp"] - 135.0) * (dry_in_m - 18.90) \
            + 0.020 * (c["air_temp"] - 95.0) ** 2
        dry_m = dry_in_m - removal + _ar1(rng, n, 0.10)
        dry_t = 26.0 + 0.235 * c["cyl_temp"] + 0.048 * c["air_temp"] + _ar1(rng, n, 0.9)
        emit("drying", "out_moisture", dry_m)
        emit("drying", "out_temp", dry_t)

        blend_in_m = _smooth(_delay(dry_m, TRANSPORT_DELAY))
        emit("blending", "in_moisture", blend_in_m)
        c = controls["blending"]
        blend_m = 0.82 * blend_in_m + 0.10 * c["stem_moisture"] \
            + 0.06 * c["expanded_moisture"] + 0.02 * c["recycle_moisture"] \
            + _ar1(rng, n, 0.06)
        emit("blending", "out_moisture", blend_m)

        flav_in_m = _smooth(_delay(blend_m, TRANSPORT_DELAY))
        emit("flavoring", "in_moisture", flav_in_m)
        c = controls["flavoring"]
        flav_m = 0.995 * flav_in_m + 0.12 * c["flavor_flow"] + _ar1(rng, n, 0.05)
        emit("flavoring", "out_moisture", flav_m)

        store_in_m = _smooth(_delay(flav_m, TRANSPORT_DELAY))
        emit("storage", "in_moisture", store_in_m)
        c = controls["storage"]
        store_m = store_in_m - 0.028 * c["store_hours"] \
            + 0.004 * (amb_rh - 60.0) + _ar1(rng, n, 0.05)
        emit("storage", "out_moisture", store_m)

        frame = pd.concat(records, ignore_index=True)
        return self._add_sensor_defects(frame)

    # ------------------------------------------------------------------
    def _add_sensor_defects(self, frame: pd.DataFrame) -> pd.DataFrame:
        """叠加传感噪声、缺失值与离群点，模拟原始数据痛点。"""
        rng = self.rng
        values = frame["value"].to_numpy(dtype=float, copy=True)
        scale = np.maximum(np.abs(values) * 0.004, 0.02)
        values = values + rng.normal(0.0, scale)

        n = len(values)
        missing_mask = rng.random(n) < MISSING_RATE
        values[missing_mask] = np.nan

        outlier_mask = rng.random(n) < OUTLIER_RATE
        spikes = rng.choice([-1.0, 1.0], size=int(outlier_mask.sum()))
        values[outlier_mask] = values[outlier_mask] * (1.0 + 0.35 * spikes) + spikes * 2.0

        frame = frame.copy()
        frame["value"] = values
        return frame
