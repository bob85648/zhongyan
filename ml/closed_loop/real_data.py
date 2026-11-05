"""
文件名称：real_data
文件说明：襄阳试点真实批次数据接入模块。解析"时间 + 测点值 + 测点-有效性 + 测点-批次"
三列组宽表 Excel（与后端 ExcelImportParser 同一模板），按有效性标签筛选正常生产段，
输出时间索引的数值宽表，供批次内时序建模使用。工序类型按表头特征测点自动识别，
不依赖文件名。
主要职责：
1. 解析三列组宽表，分离测点值、有效性标签与批次号。
2. 按特征测点自动识别文件所属工序段。
3. 提供正常段筛选与目标列物理范围校验。
开发者：czd
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

VALIDITY_SUFFIX = "-有效性"
BATCH_SUFFIX = "-批次"
TIME_COLUMN = "时间"
NORMAL_LABEL = "正常"


@dataclass(frozen=True)
class ProcessSpec:
    """工序段识别与建模配置。signature 为该工序独有的目标测点列名。"""

    key: str
    name: str
    name_en: str
    target: str
    # 物理合理范围（含水率 %），超出即视为异常剔除
    target_range: tuple[float, float]
    # 预警容差（±%，相对批次稳态基准）：预测轨迹越出该带即触发页面预警标红。
    # 当前为经验缺省值，正式使用时应对齐各工序工艺标准的允差
    alert_band: float = 0.5
    # 入口含水率测点（预留字段）：工序间传递链用它与上游出口含水率配对；模板中
    # 无入口测点的工序保持 None，对应链节自动退化为"出口→出口"配对。新增工序段
    # （如切丝、掺配）时按工艺顺序插入 PROCESS_SPECS 并按需填写此字段即自动进入链路
    inlet: str | None = None


# 按目标测点列名识别工序段；目标范围参照工艺鱼骨图指标并留有裕量
PROCESS_SPECS: tuple[ProcessSpec, ...] = (
    ProcessSpec(
        key="loosening",
        name="松散回潮",
        name_en="Loosening",
        target="A松散回潮回潮机出口含水率",
        target_range=(10.0, 24.0),
        alert_band=1.0,
    ),
    ProcessSpec(
        key="casing",
        name="叶片加料",
        name_en="Casing",
        target="A叶片加料出口烟叶含水率",
        target_range=(14.0, 25.0),
        alert_band=0.8,
        inlet="A叶片加料加料前入口含水率",
    ),
    ProcessSpec(
        key="drying",
        name="叶丝干燥",
        name_en="Drying",
        target="A叶丝干燥出口叶丝含水率",
        target_range=(8.0, 18.0),
        alert_band=0.5,
        inlet="A叶丝增温增湿入口烟丝含水率",
    ),
    ProcessSpec(
        key="flavoring",
        name="叶丝加香",
        name_en="Flavoring",
        target="A叶丝加香加香后含水率",
        target_range=(8.0, 18.0),
        alert_band=0.5,
    ),
)


@dataclass
class ProcessData:
    """单个文件解析结果：数值宽表 + 有效性宽表 + 元信息。"""

    spec: ProcessSpec
    source_file: str
    batch_no: str
    values: pd.DataFrame  # index=时间, columns=测点
    validity: pd.DataFrame  # index=时间, columns=测点（标签）


def parse_wide_excel(path: str | Path) -> ProcessData:
    """解析单个三列组宽表文件并识别工序段。"""
    path = Path(path)
    df = pd.read_excel(path, sheet_name=0)
    if TIME_COLUMN not in df.columns:
        raise ValueError(f"{path.name}: 缺少'{TIME_COLUMN}'列，不符合导入模板")

    metric_cols = [
        c
        for c in df.columns
        if c != TIME_COLUMN and not c.endswith((VALIDITY_SUFFIX, BATCH_SUFFIX))
    ]
    spec = next((s for s in PROCESS_SPECS if s.target in metric_cols), None)
    if spec is None:
        raise ValueError(f"{path.name}: 未识别到已知工序的目标测点列")

    time_index = pd.to_datetime(df[TIME_COLUMN])
    values = pd.DataFrame(index=time_index)
    validity = pd.DataFrame(index=time_index)
    for col in metric_cols:
        values[col] = pd.to_numeric(df[col], errors="coerce").to_numpy()
        vcol = f"{col}{VALIDITY_SUFFIX}"
        validity[col] = (
            df[vcol].astype(str).to_numpy() if vcol in df.columns else NORMAL_LABEL
        )

    batch_col = f"{spec.target}{BATCH_SUFFIX}"
    batch_no = (
        str(df[batch_col].dropna().mode().iloc[0]) if batch_col in df.columns else ""
    )
    return ProcessData(
        spec=spec,
        source_file=path.name,
        batch_no=batch_no,
        values=values.sort_index(),
        validity=validity.sort_index(),
    )


def load_directory(data_dir: str | Path) -> list[ProcessData]:
    """递归扫描目录下全部 xlsx 并解析，按工序链顺序返回。"""
    order = {s.key: i for i, s in enumerate(PROCESS_SPECS)}
    parsed: list[ProcessData] = []
    for path in sorted(Path(data_dir).rglob("*.xlsx")):
        try:
            parsed.append(parse_wide_excel(path))
        except ValueError as exc:
            print(f"跳过 {path.name}: {exc}")
    return sorted(parsed, key=lambda p: order[p.spec.key])


def normal_segment(data: ProcessData) -> pd.DataFrame:
    """返回目标测点标记为正常、且目标值在物理范围内的数值宽表。

    非目标测点若个别时刻无效，保留 NaN 交由下游特征构造处理。
    """
    target = data.spec.target
    mask = data.validity[target] == NORMAL_LABEL
    lo, hi = data.spec.target_range
    mask &= data.values[target].between(lo, hi)
    other_invalid = data.validity != NORMAL_LABEL
    values = data.values.mask(other_invalid)
    return values.loc[mask.to_numpy()]
