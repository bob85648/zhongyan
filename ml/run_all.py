"""
文件名称：run_all
文件说明：闭环建模原型一键运行入口。串联数据模拟、清洗、特征构建、单工序算法对比、
全流程耦合闭环仿真与批次滚动闭环迭代全链路，输出指标明细（CSV）、可视化图表（PNG）
与中文总结报告（Markdown）到 ml/reports/ 目录。
主要职责：
1. 按顺序执行闭环建模全流程实验。
2. 汇总各环节关键指标并落盘。
3. 生成面向项目组的中文实验总结报告。
开发者：czd
运行方式：在仓库根目录执行 python -m ml.run_all
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from ml.closed_loop.chain_simulation import (
    fit_transfer_links,
    run_chain,
    stage_error_summary,
)
from ml.closed_loop.data_simulator import DRIFT_AFTER_BATCH, BatchSimulator
from ml.closed_loop.dataset import build_stage_tables, chrono_split, clean_frame
from ml.closed_loop.process_chain import CHAIN, STAGE_BY_KEY
from ml.closed_loop.train_single import train_all_stages
from ml.closed_loop.walk_forward import INITIAL_TRAIN_BATCHES, run_walk_forward

REPORT_DIR = Path(__file__).parent / "reports"
N_BATCHES = 120

STAGE_EN = {s.key: s.name_en for s in CHAIN}


def main() -> None:
    REPORT_DIR.mkdir(exist_ok=True)

    # 1. 数据模拟与清洗（真实数据接入后替换 BatchSimulator 输出即可）。
    # 实验设计：算法对比与耦合仿真使用无漂移数据（隔离"算法能力"问题）；
    # 闭环迭代使用含烘丝工况漂移的数据（隔离"漂移适应"问题）。
    print("[1/5] 模拟批次数据（无漂移 + 含漂移两套）...")
    raw_stable = BatchSimulator(seed=20260726, drift=False).simulate(N_BATCHES)
    raw_drift = BatchSimulator(seed=20260727, drift=True).simulate(N_BATCHES)
    print(f"      长表规模: {len(raw_stable):,} 行/套, 批次数: {N_BATCHES}")

    print("[2/5] 数据清洗与批次级特征构建 ...")
    tables = build_stage_tables(clean_frame(raw_stable))
    tables_drift = build_stage_tables(clean_frame(raw_drift))

    # 2. 单工序算法对比（无漂移数据）
    print("[3/5] 单工序模型训练与算法对比 ...")
    trained, report = train_all_stages(tables)
    report.to_csv(REPORT_DIR / "single_stage_metrics.csv", index=False)

    # 3. 全流程耦合闭环仿真（无漂移数据，测试段批次）
    print("[4/5] 全流程耦合闭环仿真 ...")
    ref_table = tables["storage"]
    train_df, _, test_df = chrono_split(ref_table)
    links = fit_transfer_links(tables, train_df.index)
    chain_result = run_chain(tables, trained, links, test_df.index, train_df.index)
    chain_result.to_csv(REPORT_DIR / "chain_simulation_detail.csv", index=False)
    summary = stage_error_summary(chain_result)
    summary.to_csv(REPORT_DIR / "chain_vs_independent.csv")

    # 4. 批次滚动闭环迭代（含漂移数据）
    print("[5/5] 批次滚动闭环迭代 (walk-forward) ...")
    wf = run_walk_forward(tables_drift)
    wf.to_csv(REPORT_DIR / "walk_forward_detail.csv", index=False)

    _plot_single_stage(report)
    _plot_chain(summary)
    _plot_walk_forward(wf)
    _write_summary(report, summary, wf)
    print(f"完成。报告输出目录: {REPORT_DIR}")


# ----------------------------------------------------------------------
def _plot_single_stage(report: pd.DataFrame) -> None:
    moisture = report[report["target"] == "target_out_moisture"]
    stages = [s.key for s in CHAIN]
    algos = ["naive_mean", "ridge", "hgbdt"]
    colors = {"naive_mean": "#b8c4d0", "ridge": "#7fb3e8", "hgbdt": "#2f6db5"}

    fig, ax = plt.subplots(figsize=(11, 4.6))
    width = 0.26
    for i, algo in enumerate(algos):
        sub = moisture[moisture["algo"] == algo].set_index("stage").reindex(stages)
        ax.bar(
            [x + (i - 1) * width for x in range(len(stages))],
            sub["test_mae"],
            width=width,
            label=algo,
            color=colors[algo],
        )
    ax.set_xticks(range(len(stages)))
    ax.set_xticklabels([STAGE_EN[s] for s in stages], rotation=18, ha="right")
    ax.set_ylabel("Test MAE (moisture %)")
    ax.set_title("Single-stage model comparison: outlet moisture, test set")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "fig1_single_stage_mae.png", dpi=140)
    plt.close(fig)


def _plot_chain(summary: pd.DataFrame) -> None:
    stages = summary.index.tolist()
    fig, ax = plt.subplots(figsize=(11, 4.6))
    x = range(len(stages))
    ax.plot(x, summary["mae_independent"], "o-", label="Independent (measured inlet)", color="#2f9e77")
    ax.plot(x, summary["mae_chained"], "s-", label="Chained closed-loop (predicted inlet)", color="#d1495b")
    ax.fill_between(
        x,
        summary["mae_independent"],
        summary["mae_chained"],
        where=summary["mae_chained"] >= summary["mae_independent"],
        alpha=0.15,
        color="#d1495b",
        label="Coupling extra error",
    )
    ax.set_xticks(list(x))
    ax.set_xticklabels([STAGE_EN[s] for s in stages], rotation=18, ha="right")
    ax.set_ylabel("Test MAE (moisture %)")
    ax.set_title("Error propagation along the chain: independent vs chained simulation")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "fig2_error_propagation.png", dpi=140)
    plt.close(fig)


def _plot_walk_forward(wf: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(11, 4.6))
    for group, color, label in (
        ("frozen", "#b0763a", "Frozen model (train once)"),
        ("adaptive", "#2f6db5", "Closed-loop retraining"),
    ):
        sub = wf[wf["group"] == group].sort_values("batch_index")
        rolling = sub["abs_error"].rolling(7, min_periods=3).mean()
        ax.plot(sub["batch_index"], rolling, color=color, label=label)
    ax.axvline(DRIFT_AFTER_BATCH, color="#888", linestyle="--", linewidth=1)
    ax.text(
        DRIFT_AFTER_BATCH + 0.6,
        ax.get_ylim()[1] * 0.92,
        "process drift",
        color="#666",
        fontsize=9,
    )
    ax.set_xlabel(f"Batch index (walk-forward starts after {INITIAL_TRAIN_BATCHES} batches)")
    ax.set_ylabel("Rolling MAE of final moisture (%)")
    ax.set_title("Closed-loop batch-by-batch iteration vs frozen model (storage outlet moisture)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "fig3_walk_forward.png", dpi=140)
    plt.close(fig)


# ----------------------------------------------------------------------
def _write_summary(
    report: pd.DataFrame, summary: pd.DataFrame, wf: pd.DataFrame
) -> None:
    moisture = report[
        (report["target"] == "target_out_moisture") & report["selected"]
    ].set_index("stage")

    lines: list[str] = []
    lines.append("# 闭环建模原型实验总结\n")
    lines.append("对应实施方案模型构建阶段任务的最小可运行闭环。数据为按工艺鱼骨图")
    lines.append("指标目标生成的模拟批次（真实历史数据归集后可直接替换）。\n")

    lines.append("## 一、单工序算法对比（出口含水率，测试集）\n")
    lines.append("| 工序 | 当选算法 | 测试 MAE | 测试 RMSE | R² |")
    lines.append("| --- | --- | --- | --- | --- |")
    for stage in CHAIN:
        if stage.key not in moisture.index:
            continue
        row = moisture.loc[stage.key]
        lines.append(
            f"| {stage.name} | {row['algo']} | {row['test_mae']:.3f} | "
            f"{row['test_rmse']:.3f} | {row['test_r2']:.3f} |"
        )
    lines.append("")

    lines.append("## 二、全流程耦合闭环 vs 单工序独立仿真（测试段批次）\n")
    lines.append("| 工序 | 独立 MAE | 耦合 MAE | 耦合额外误差 |")
    lines.append("| --- | --- | --- | --- |")
    for stage_key, row in summary.iterrows():
        lines.append(
            f"| {STAGE_BY_KEY[stage_key].name} | {row['mae_independent']:.3f} | "
            f"{row['mae_chained']:.3f} | {row['coupling_extra_mae']:+.3f} |"
        )
    lines.append("")

    pre = wf[wf["batch_index"] < DRIFT_AFTER_BATCH]
    post = wf[wf["batch_index"] >= DRIFT_AFTER_BATCH]
    lines.append("## 三、批次滚动闭环迭代（含烘丝工况漂移数据，贮丝出柜含水率链式预测）\n")
    lines.append("| 阶段 | 冻结模型 MAE | 闭环迭代 MAE |")
    lines.append("| --- | --- | --- |")
    wf_stats: dict[str, dict[str, float]] = {}
    for label, sub in (("漂移前", pre), ("漂移后", post)):
        frozen_mae = sub[sub["group"] == "frozen"]["abs_error"].mean()
        adaptive_mae = sub[sub["group"] == "adaptive"]["abs_error"].mean()
        wf_stats[label] = {"frozen": frozen_mae, "adaptive": adaptive_mae}
        lines.append(f"| {label} | {frozen_mae:.3f} | {adaptive_mae:.3f} |")
    lines.append("")

    # ---- 结论从实际结果计算，避免与数据矛盾 ----
    lines.append("结论要点：")

    algo_wins = moisture["algo"].value_counts()
    win_desc = "、".join(f"{algo} 当选 {count} 个工序" for algo, count in algo_wins.items())
    naive_rows = report[
        (report["target"] == "target_out_moisture") & (report["algo"] == "naive_mean")
    ].set_index("stage")
    beat_naive = sum(
        1
        for stage_key in moisture.index
        if moisture.loc[stage_key, "test_mae"] < naive_rows.loc[stage_key, "test_mae"]
    )
    hardest_key = moisture["test_mae"].idxmax()
    lines.append(
        f"1. 算法对比：{win_desc}；当选模型在 {beat_naive}/{len(moisture)} 个工序上优于"
        f" naive 基线；单工序误差最大的是{STAGE_BY_KEY[hardest_key].name}"
        f"（MAE {moisture.loc[hardest_key, 'test_mae']:.3f}），应作为后续特征与模型结构"
        "优化的重点。真实产线数据非线性通常更强，选型结论需以同一流程重新验证。"
    )

    tail_key = summary.index[-1]
    tail = summary.loc[tail_key]
    # 误差溯源：耦合额外误差沿链的逐级增量，增幅最大的环节即误差注入点，
    # 其来源是上游工序的预测误差经传递函数进入本工序输入
    extra = summary["coupling_extra_mae"].fillna(0.0)
    deltas = extra.diff().fillna(extra)
    worst_link = deltas.idxmax()
    worst_pos = summary.index.get_loc(worst_link)
    worst_upstream = summary.index[worst_pos - 1] if worst_pos > 0 else None
    upstream_desc = (
        f"，主要承接上游{STAGE_BY_KEY[worst_upstream].name}的预测误差"
        if worst_upstream is not None
        else ""
    )
    lines.append(
        f"2. 耦合闭环误差沿链累积：链尾（{STAGE_BY_KEY[tail_key].name}）耦合 MAE "
        f"{tail['mae_chained']:.3f}，为独立仿真（{tail['mae_independent']:.3f}）的 "
        f"{tail['mae_chained'] / max(tail['mae_independent'], 1e-9):.1f} 倍；耦合额外误差"
        f"增幅最大的环节是{STAGE_BY_KEY[worst_link].name}"
        f"（+{deltas.loc[worst_link]:.3f}）{upstream_desc}。"
    )

    post_frozen = wf_stats["漂移后"]["frozen"]
    post_adaptive = wf_stats["漂移后"]["adaptive"]
    improve = (post_frozen - post_adaptive) / max(post_frozen, 1e-9) * 100.0
    lines.append(
        f"3. 工况漂移后冻结模型 MAE 升至 {post_frozen:.3f}，滑窗重训的闭环迭代组为 "
        f"{post_adaptive:.3f}（改善 {improve:.0f}%），验证了试点阶段"
        "持续闭环优化机制的必要性。\n"
    )

    (REPORT_DIR / "summary.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
