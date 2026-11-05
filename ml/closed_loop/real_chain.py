"""
文件名称：real_chain
文件说明：真实数据工序间传递链分析模块。同一批次号的烟叶依次经过松散回潮、
叶片加料、叶丝干燥、叶丝加香，相邻工序间隔着小时级的贮柜停留，秒级动态互相关
不具备物理意义，因此链路建立在"批次级稳态传递"上：取每个批次各工序正常段的
稳态水分（中位数），跨批次回归量化相邻工序间的传递增益与相关强度，并给出
端到端（回潮出口→加香出口）的直接回归与逐级复合两套敏感度。
主要职责：
1. 扫描归档目录，按（工序, 批次号）汇集正常段稳态统计。
2. 相邻工序链节配对（上游出口→下游入口，无入口测点时退化为出口→出口），
   输出各链节增益/相关系数/配对批次数/贮柜间隔。
3. 端到端传递敏感度：直接回归与逐级复合互相印证。
链路顺序由 PROCESS_SPECS 排列决定，新增工序自动进入链路；缺数据链节如实标记。
开发者：czd
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .real_data import PROCESS_SPECS, normal_segment, parse_wide_excel

MIN_PAIRED_BATCHES = 6  # 链节配对批次少于该值时只报数据量、不给增益结论


@dataclass
class BatchSteady:
    """单（工序, 批次）的稳态统计。"""

    process_key: str
    batch_no: str
    start: pd.Timestamp
    end: pd.Timestamp
    inlet_median: float | None
    exit_median: float
    exit_std: float
    n_rows: int


def batch_steady(data) -> BatchSteady | None:
    """正常段稳态统计：出口/入口含水率中位数与批内波动。样本过少返回 None。"""
    segment = normal_segment(data)
    if len(segment) < 60:
        return None
    target = data.spec.target
    inlet_col = data.spec.inlet
    inlet_median = None
    if inlet_col and inlet_col in segment.columns:
        inlet = segment[inlet_col].dropna()
        if len(inlet) >= 60:
            inlet_median = float(inlet.median())
    return BatchSteady(
        process_key=data.spec.key,
        batch_no=data.batch_no,
        start=segment.index.min(),
        end=segment.index.max(),
        inlet_median=inlet_median,
        exit_median=float(segment[target].median()),
        exit_std=float(segment[target].std()),
        n_rows=len(segment),
    )


def collect_steady_stats(data_dir: str | Path) -> dict[str, dict[str, BatchSteady]]:
    """递归扫描目录内全部批次文件 -> {工序key: {批次号: 稳态统计}}。"""
    stats: dict[str, dict[str, BatchSteady]] = {s.key: {} for s in PROCESS_SPECS}
    for path in sorted(Path(data_dir).rglob("*.xlsx")):
        try:
            data = parse_wide_excel(path)
        except ValueError:
            continue
        steady = batch_steady(data)
        if steady is not None and steady.batch_no:
            stats[data.spec.key][steady.batch_no] = steady
    return stats


def _regress(x: np.ndarray, y: np.ndarray) -> dict:
    """一元线性回归：返回增益（斜率）、截距、相关系数与决定系数。"""
    slope, intercept = np.polyfit(x, y, 1)
    r = float(np.corrcoef(x, y)[0, 1])
    return {
        "gain": round(float(slope), 3),
        "intercept": round(float(intercept), 3),
        "r": round(r, 3),
        "r2": round(r * r, 3),
    }


def analyze_chain(data_dir: str | Path) -> dict:
    """全链路分析入口，返回可直接 JSON 化的结果结构。"""
    stats = collect_steady_stats(data_dir)
    specs = list(PROCESS_SPECS)

    links = []
    for up, down in zip(specs, specs[1:]):
        up_batches = stats[up.key]
        down_batches = stats[down.key]
        common = sorted(set(up_batches) & set(down_batches))
        # 下游有入口测点则配"上游出口→下游入口"，否则退化为"出口→出口"
        use_inlet = down.inlet is not None and any(
            down_batches[b].inlet_median is not None for b in common
        )
        pairs, gaps = [], []
        for b in common:
            up_s, down_s = up_batches[b], down_batches[b]
            y_val = down_s.inlet_median if use_inlet else down_s.exit_median
            if y_val is None:
                continue
            pairs.append((up_s.exit_median, y_val, b))
            gaps.append((down_s.start - up_s.end).total_seconds() / 3600.0)
        link = {
            "fromKey": up.key,
            "fromName": up.name,
            "toKey": down.key,
            "toName": down.name,
            "relation": "出口→入口" if use_inlet else "出口→出口",
            "fromMetric": up.target,
            "toMetric": down.inlet if use_inlet else down.target,
            "pairedBatches": len(pairs),
            "gapHoursMedian": round(float(np.median(gaps)), 1) if gaps else None,
            "regression": None,
        }
        if len(pairs) >= MIN_PAIRED_BATCHES:
            x = np.array([p[0] for p in pairs])
            y = np.array([p[1] for p in pairs])
            link["regression"] = _regress(x, y)
            link["fromMean"] = round(float(x.mean()), 2)
            link["toMean"] = round(float(y.mean()), 2)
        links.append(link)

    # 各工序段内传递（入口→出口，仅有入口测点的工序）
    internals = []
    for spec in specs:
        rows = [
            s for s in stats[spec.key].values() if s.inlet_median is not None
        ]
        if len(rows) >= MIN_PAIRED_BATCHES:
            x = np.array([s.inlet_median for s in rows])
            y = np.array([s.exit_median for s in rows])
            internals.append({
                "processKey": spec.key,
                "processName": spec.name,
                "batches": len(rows),
                "regression": _regress(x, y),
            })

    # 端到端：链首出口 -> 链尾出口
    head, tail = specs[0], specs[-1]
    common_e2e = sorted(set(stats[head.key]) & set(stats[tail.key]))
    end_to_end = {
        "fromName": head.name,
        "toName": tail.name,
        "pairedBatches": len(common_e2e),
        "regression": None,
        "composedGain": None,
    }
    if len(common_e2e) >= MIN_PAIRED_BATCHES:
        x = np.array([stats[head.key][b].exit_median for b in common_e2e])
        y = np.array([stats[tail.key][b].exit_median for b in common_e2e])
        end_to_end["regression"] = _regress(x, y)
    # 逐级复合增益：链节增益 ×（下游段内入口→出口增益，出口→出口链节视为已含段内）
    composed = 1.0
    composable = True
    internal_by_key = {i["processKey"]: i for i in internals}
    for link in links:
        if link["regression"] is None:
            composable = False
            break
        composed *= link["regression"]["gain"]
        if link["relation"] == "出口→入口":
            internal = internal_by_key.get(link["toKey"])
            if internal is None:
                composable = False
                break
            composed *= internal["regression"]["gain"]
    if composable and links:
        end_to_end["composedGain"] = round(composed, 3)

    batch_counts = {key: len(batches) for key, batches in stats.items()}
    return {
        "batchCounts": batch_counts,
        "links": links,
        "internals": internals,
        "endToEnd": end_to_end,
    }


# 链节相关系数显著性阈值：n≈24 批次时 |r|≥0.41 对应 p<0.05，与前端判定一致
SIGNIFICANT_R = 0.41


def what_if(chain: dict, from_key: str, delta: float) -> dict:
    """链式 what-if 推演：某工序出口稳态偏移 delta 后，下游各工序的预期响应。

    完全基于 analyze_chain 量化出的批次级传递增益，不引入任何假设参数：
    - 显著链节（|r|≥SIGNIFICANT_R）按回归增益传递；
    - 不显著链节按"无证据传递"处理，响应记 0 并如实标注"已解耦"；
    - 配对批次不足的链节中止推演并说明原因。
    推演的是批次均值层面的稳态响应，段内瞬时波动由 60/300 秒预测模型负责。
    """
    links = chain.get("links", [])
    internals = {item["processKey"]: item for item in chain.get("internals", [])}
    if not links:
        raise ValueError("传递链数据为空，无法推演")
    order = [links[0]["fromKey"]] + [link["toKey"] for link in links]
    names = {links[0]["fromKey"]: links[0]["fromName"]}
    for link in links:
        names[link["toKey"]] = link["toName"]
    if from_key not in order:
        raise ValueError(f"未知工序: {from_key}")

    steps = [{
        "processKey": from_key,
        "processName": names[from_key],
        "deltaInlet": None,
        "deltaExit": round(delta, 4),
        "verdict": "假设扰动起点",
        "detail": f"假设{names[from_key]}出口稳态偏移 {delta:+.2f}",
    }]
    current = float(delta)
    reached = False
    for link in links:
        if link["fromKey"] == from_key:
            reached = True
        if not reached:
            continue
        reg = link["regression"]
        step = {
            "processKey": link["toKey"],
            "processName": link["toName"],
            "deltaInlet": None,
            "deltaExit": None,
            "verdict": "",
            "detail": "",
        }
        if reg is None:
            step["verdict"] = "无法推演"
            step["detail"] = f"{link['fromName']}→{link['toName']} 配对批次不足，链路在此中止"
            steps.append(step)
            break
        significant = abs(reg["r"]) >= SIGNIFICANT_R
        if not significant:
            step["deltaExit"] = 0.0
            step["verdict"] = "已解耦"
            step["detail"] = (
                f"{link['fromName']}→{link['toName']} 批间相关不显著"
                f"（r={reg['r']:+.2f}，|r|<{SIGNIFICANT_R}），无证据传递，预计≈不变"
            )
            steps.append(step)
            current = 0.0
            continue
        if link["relation"] == "出口→入口":
            delta_inlet = reg["gain"] * current
            step["deltaInlet"] = round(delta_inlet, 4)
            internal = internals.get(link["toKey"])
            if internal is None:
                step["verdict"] = "无法推演"
                step["detail"] = (
                    f"入口预计 {delta_inlet:+.3f}（链节增益 {reg['gain']:+.2f}，r={reg['r']:+.2f}），"
                    f"但{link['toName']}段内入口→出口传递未量化，链路在此中止"
                )
                steps.append(step)
                break
            internal_gain = internal["regression"]["gain"]
            delta_exit = delta_inlet * internal_gain
            step["deltaExit"] = round(delta_exit, 4)
            step["verdict"] = "显著传递"
            step["detail"] = (
                f"入口 {delta_inlet:+.3f}（链节增益 {reg['gain']:+.2f}，r={reg['r']:+.2f}）"
                f"× 段内吸收后出口 {delta_exit:+.3f}（段内增益 {internal_gain:+.2f}）"
            )
        else:
            delta_exit = reg["gain"] * current
            step["deltaExit"] = round(delta_exit, 4)
            step["verdict"] = "显著传递"
            step["detail"] = (
                f"出口预计 {delta_exit:+.3f}（{link['relation']}增益 {reg['gain']:+.2f}，r={reg['r']:+.2f}）"
            )
        steps.append(step)
        current = float(step["deltaExit"])

    return {
        "fromKey": from_key,
        "fromName": names[from_key],
        "delta": round(float(delta), 4),
        "steps": steps,
        "method": (
            "基于同批次号跨工序稳态水分（正常段中位数）的批次级回归增益推演；"
            f"|r|≥{SIGNIFICANT_R} 视为显著，不显著链节按无证据传递处理"
        ),
    }
