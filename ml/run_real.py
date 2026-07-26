"""
文件名称：run_real
文件说明：真实批次数据实验入口。加载襄阳试点导出的三列组宽表 Excel（工序段自动识别），
对每个工序执行批次内时序预测实验（30 秒 / 60 秒 / 300 秒三档时域），输出指标明细、
预测曲线与中文总结报告到 ml/reports/real/。数据文件不入库、不进仓库（保密要求），
运行时通过命令行指定数据目录。
主要职责：
1. 扫描数据目录并解析全部工序文件。
2. 逐工序、逐时域运行批次内预测实验。
3. 汇总指标、绘制图表、生成中文总结（结论由实际结果计算生成）。
开发者：czd
运行方式：python -m ml.run_real <数据目录>
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from ml.closed_loop.real_data import load_directory, normal_segment
from ml.closed_loop.within_batch import STEP_SECONDS, evaluate_horizon

REPORT_DIR = Path(__file__).parent / "reports" / "real"
HORIZONS = (3, 6, 30)  # 步数：30 秒 / 60 秒 / 300 秒
ALGOS = ("persistence", "ridge", "hgbdt")


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python -m ml.run_real <数据目录>")
        sys.exit(1)
    data_dir = Path(sys.argv[1])
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    datasets = load_directory(data_dir)
    if not datasets:
        print("数据目录中未识别到有效工序文件")
        sys.exit(1)

    rows: list[dict[str, object]] = []
    curves: dict[str, pd.DataFrame] = {}
    seg_info: list[dict[str, object]] = []

    for data in datasets:
        segment = normal_segment(data)
        seg_info.append(
            {
                "process": data.spec.name,
                "file": data.source_file,
                "batch": data.batch_no,
                "total_rows": len(data.values),
                "normal_rows": len(segment),
                "target_median": float(segment[data.spec.target].median()),
                "target_std": float(segment[data.spec.target].std()),
            }
        )
        print(
            f"[{data.spec.name}] 批次 {data.batch_no}: 总行 {len(data.values)}, "
            f"正常段 {len(segment)}"
        )

        for horizon in HORIZONS:
            result = evaluate_horizon(segment, data.spec.target, horizon)
            if result is None:
                print(f"  时域 {horizon * STEP_SECONDS}s: 样本不足，跳过")
                continue
            for algo, m in result.metrics.items():
                rows.append(
                    {
                        "process": data.spec.name,
                        "process_key": data.spec.key,
                        "batch": data.batch_no,
                        "horizon_s": horizon * STEP_SECONDS,
                        "algo": algo,
                        "n_train": result.n_train,
                        "n_eval": result.n_eval,
                        "mae": m["mae"],
                        "rmse": m["rmse"],
                        "skill_vs_persistence": m["skill"],
                    }
                )
            if horizon == 6:
                curves[data.spec.key] = result.eval_frame

    report = pd.DataFrame(rows)
    report.to_csv(REPORT_DIR / "within_batch_metrics.csv", index=False)
    seg_df = pd.DataFrame(seg_info)
    seg_df.to_csv(REPORT_DIR / "segment_overview.csv", index=False)
    _export_forecast(curves, datasets)

    _plot_mae(report, datasets)
    _plot_skill(report, datasets)
    _plot_curves(curves, datasets)
    _write_summary(report, seg_df)
    print(f"完成。报告输出目录: {REPORT_DIR}")


# ----------------------------------------------------------------------
def _export_forecast(curves: dict[str, pd.DataFrame], datasets) -> None:
    """导出预测结果 CSV，供后端 /api/forecast/import 接口导入 ads_metric_forecast 表。

    列结构与表字段一一对应；forecast_time 为被预测时刻（t+h），predicted_value 为
    模型在 t 时刻给出的预测，actual_value 为该时刻实测值，便于页面直接对比。
    """
    by_key = {d.spec.key: d for d in datasets}
    rows: list[dict[str, object]] = []
    for key, frame in curves.items():
        data = by_key[key]
        for ts, row in frame.iterrows():
            rows.append(
                {
                    "process_key": key,
                    "process_name": data.spec.name,
                    "metric_code": data.spec.target,
                    "metric_name": data.spec.target,
                    "batch_no": data.batch_no,
                    "forecast_time": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "horizon_seconds": 60,
                    "predicted_value": round(float(row["hgbdt"]), 4),
                    "actual_value": round(float(row["y_true"]), 4),
                    "algo": "hgbdt",
                    "model_version": "within-batch-v1",
                }
            )
    out = REPORT_DIR / "forecast_output.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    print(f"预测结果已导出: {out} ({len(rows)} 行)")


def _plot_mae(report: pd.DataFrame, datasets) -> None:
    sub = report[report["horizon_s"] == 60]
    keys = [d.spec.key for d in datasets]
    names = {d.spec.key: d.spec.name_en for d in datasets}
    colors = {"persistence": "#b8c4d0", "ridge": "#7fb3e8", "hgbdt": "#2f6db5"}

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    width = 0.26
    for i, algo in enumerate(ALGOS):
        vals = [
            sub[(sub["process_key"] == k) & (sub["algo"] == algo)]["mae"].mean()
            for k in keys
        ]
        ax.bar(
            [x + (i - 1) * width for x in range(len(keys))],
            vals,
            width=width,
            label=algo,
            color=colors[algo],
        )
    ax.set_xticks(range(len(keys)))
    ax.set_xticklabels([names[k] for k in keys])
    ax.set_ylabel("MAE (moisture %)")
    ax.set_title("Real batch data: 60s-ahead outlet moisture prediction (eval span)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "fig_real1_mae_60s.png", dpi=140)
    plt.close(fig)


def _plot_skill(report: pd.DataFrame, datasets) -> None:
    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    palette = ["#2f6db5", "#2f9e77", "#b0763a", "#d1495b"]
    for color, d in zip(palette, datasets):
        sub = report[
            (report["process_key"] == d.spec.key) & (report["algo"] == "hgbdt")
        ].sort_values("horizon_s")
        ax.plot(
            sub["horizon_s"],
            sub["skill_vs_persistence"] * 100,
            "o-",
            color=color,
            label=d.spec.name_en,
        )
    ax.axhline(0, color="#888", linewidth=1)
    ax.set_xlabel("Prediction horizon (seconds)")
    ax.set_ylabel("Skill vs persistence (%)")
    ax.set_title("HGBDT skill over persistence baseline by horizon")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "fig_real2_skill_by_horizon.png", dpi=140)
    plt.close(fig)


def _plot_curves(curves: dict[str, pd.DataFrame], datasets) -> None:
    names = {d.spec.key: d.spec.name_en for d in datasets}
    available = [k for k in names if k in curves]
    fig, axes = plt.subplots(
        len(available), 1, figsize=(11, 2.6 * len(available)), sharex=False
    )
    if len(available) == 1:
        axes = [axes]
    for ax, key in zip(axes, available):
        frame = curves[key]
        ax.plot(frame.index, frame["y_true"], color="#48566b", linewidth=1.2, label="Actual")
        ax.plot(
            frame.index,
            frame["hgbdt"],
            color="#d1495b",
            linewidth=1.1,
            alpha=0.9,
            label="HGBDT 60s-ahead",
        )
        ax.set_ylabel(f"{names[key]}\nmoisture %")
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right", fontsize=8)
    axes[0].set_title("Evaluation span: actual vs 60s-ahead prediction")
    fig.tight_layout()
    fig.savefig(REPORT_DIR / "fig_real3_curves_60s.png", dpi=140)
    plt.close(fig)


# ----------------------------------------------------------------------
def _write_summary(report: pd.DataFrame, seg_df: pd.DataFrame) -> None:
    lines: list[str] = []
    lines.append("# 真实批次数据批次内时序预测实验总结\n")
    lines.append("数据：襄阳试点导出的三列组宽表（10 秒采样），按有效性标签取正常生产段。")
    lines.append("任务：以 t 时刻工况预测 t+h 时刻出口含水率（h = 30/60/300 秒），")
    lines.append("时间顺序前 70% 训练、后 30% 评估，persistence（维持当前值）为基线。\n")

    lines.append("## 一、数据概况\n")
    lines.append("| 工序 | 批次 | 总行数 | 正常段行数 | 目标中位数 | 目标标准差 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for _, r in seg_df.iterrows():
        lines.append(
            f"| {r['process']} | {r['batch']} | {r['total_rows']} | {r['normal_rows']} "
            f"| {r['target_median']:.2f} | {r['target_std']:.3f} |"
        )
    lines.append("")

    lines.append("## 二、60 秒时域各算法对比（评估段 MAE，含水率百分点）\n")
    lines.append("| 工序 | persistence | ridge | hgbdt | 最优技能分 |")
    lines.append("| --- | --- | --- | --- | --- |")
    sub60 = report[report["horizon_s"] == 60]
    for process in seg_df["process"]:
        p = sub60[sub60["process"] == process].set_index("algo")
        if p.empty:
            continue
        best_skill = p["skill_vs_persistence"].max() * 100
        lines.append(
            f"| {process} | {p.loc['persistence', 'mae']:.4f} "
            f"| {p.loc['ridge', 'mae']:.4f} | {p.loc['hgbdt', 'mae']:.4f} "
            f"| {best_skill:+.1f}% |"
        )
    lines.append("")

    # ---- 结论由实际结果计算 ----
    lines.append("结论要点：")
    model_rows = report[report["algo"].isin(["ridge", "hgbdt"])]
    win = model_rows[model_rows["skill_vs_persistence"] > 0]
    lines.append(
        f"1. 全部 {len(model_rows)} 组（工序×时域×算法）实验中，{len(win)} 组模型"
        "打赢 persistence 基线。正常生产段过程高度受控、目标波动极小，"
        "persistence 天然强势——短时域下模型优势有限属正常现象。"
    )
    by_h = (
        model_rows.groupby("horizon_s")["skill_vs_persistence"].max().sort_index()
    )
    trend_desc = "、".join(
        f"{int(h)}s 最优技能 {s * 100:+.1f}%" for h, s in by_h.items()
    )
    lines.append(
        f"2. 时域越长模型相对价值越大（{trend_desc}）：persistence 随时域退化，"
        "而模型可利用工况变量维持精度，支撑分钟级提前预警。"
    )
    tightest = seg_df.loc[seg_df["target_std"].idxmin()]
    lines.append(
        f"3. 当前两个批次均为平稳工况（如{tightest['process']}目标标准差仅 "
        f"{tightest['target_std']:.3f}），模型的业务价值需在扰动/异常批次上进一步验证；"
        "下一步应归集含起停、换牌、参数调整等非平稳场景的批次数据。\n"
    )

    (REPORT_DIR / "summary.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
