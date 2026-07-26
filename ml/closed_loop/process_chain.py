"""
文件名称：process_chain
文件说明：制丝工艺闭环建模的工序链定义模块，依据工艺鱼骨图整理水分主线上的关键工序、
控制变量、入口/出口变量及其质量指标目标值，为数据模拟、特征构建和全流程耦合仿真
提供统一的工序链结构描述。
主要职责：
1. 定义单个工序的结构化描述（控制变量、入口变量、出口变量与质量目标）。
2. 按工艺顺序组织水分主线工序链（松散回潮 -> 加料 -> 增温增湿 -> 烘丝 -> 掺配 -> 加香 -> 贮丝）。
3. 为下游模块提供按工序遍历的统一入口。
开发者：czd
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ControlVar:
    """工序控制变量：名义设定值与正常波动幅度（用于数据模拟与特征命名）。"""

    key: str
    name: str
    nominal: float
    sigma: float


@dataclass(frozen=True)
class OutputTarget:
    """工序出口质量指标：目标值与容差（来自工艺鱼骨图质量指标）。"""

    key: str
    name: str
    target: float
    tolerance: float


@dataclass(frozen=True)
class ProcessStage:
    """单个工序的结构化描述。inlet_from 为空表示链首（入口为原料烟片）。"""

    key: str
    name: str
    name_en: str
    controls: tuple[ControlVar, ...]
    outputs: tuple[OutputTarget, ...]
    inlet_from: str | None = None


# 水分主线工序链：与鱼骨图工序顺序一致，仅保留对水分/温度传递有实质影响的工序。
# 切叶丝、叶丝风选等纯机械工序的水分损失并入相邻工序的传递系数中。
CHAIN: tuple[ProcessStage, ...] = (
    ProcessStage(
        key="loosening",
        name="松散回潮",
        name_en="Loosening & Conditioning",
        controls=(
            ControlVar("water_flow", "加水流量指数", 5.2, 0.18),
            ControlVar("steam_flow", "回潮蒸汽指数", 5.0, 0.30),
        ),
        outputs=(
            OutputTarget("out_moisture", "出口烟片含水率(%)", 16.50, 1.50),
            OutputTarget("out_temp", "出口烟片温度(℃)", 68.00, 5.00),
        ),
        inlet_from=None,
    ),
    ProcessStage(
        key="casing",
        name="烟片加料",
        name_en="Casing",
        controls=(
            ControlVar("casing_flow", "加料流量指数", 4.5, 0.20),
            ControlVar("steam_flow", "加料蒸汽指数", 3.4, 0.25),
        ),
        outputs=(
            OutputTarget("out_moisture", "出口烟片含水率(%)", 19.00, 1.00),
            OutputTarget("out_temp", "出口烟片温度(℃)", 45.00, 5.00),
        ),
        inlet_from="loosening",
    ),
    ProcessStage(
        key="ht",
        name="叶丝增温增湿",
        name_en="Heating & Humidifying",
        controls=(
            ControlVar("steam_flow", "增温蒸汽指数", 8.0, 0.35),
        ),
        outputs=(
            OutputTarget("out_moisture", "出口叶丝含水率(%)", 18.90, 0.60),
            OutputTarget("out_temp", "出口叶丝温度(℃)", 78.00, 3.00),
        ),
        inlet_from="casing",
    ),
    ProcessStage(
        key="drying",
        name="叶丝干燥",
        name_en="Drying",
        controls=(
            ControlVar("cyl_temp", "筒壁温度(℃)", 135.0, 2.0),
            ControlVar("air_temp", "热风温度(℃)", 95.0, 3.0),
            ControlVar("feed_rate", "喂料流量(kg/h)", 4200.0, 150.0),
        ),
        outputs=(
            OutputTarget("out_moisture", "出口叶丝含水率(%)", 13.00, 0.50),
            OutputTarget("out_temp", "出口叶丝温度(℃)", 63.00, 5.00),
        ),
        inlet_from="ht",
    ),
    ProcessStage(
        key="blending",
        name="烟丝掺配",
        name_en="Blending",
        controls=(
            ControlVar("stem_moisture", "梗丝含水率(%)", 12.50, 0.50),
            ControlVar("expanded_moisture", "膨胀烟丝含水率(%)", 12.60, 0.40),
            ControlVar("recycle_moisture", "回丝含水率(%)", 12.50, 0.60),
        ),
        outputs=(
            OutputTarget("out_moisture", "掺配后烟丝含水率(%)", 12.95, 0.50),
        ),
        inlet_from="drying",
    ),
    ProcessStage(
        key="flavoring",
        name="烟丝加香",
        name_en="Flavoring",
        controls=(
            ControlVar("flavor_flow", "加香流量指数", 1.5, 0.05),
        ),
        outputs=(
            OutputTarget("out_moisture", "加香后含水率(%)", 12.60, 0.50),
        ),
        inlet_from="blending",
    ),
    ProcessStage(
        key="storage",
        name="配丝贮丝",
        name_en="Storage",
        controls=(
            ControlVar("store_hours", "贮丝时长(h)", 5.0, 1.5),
        ),
        outputs=(
            OutputTarget("out_moisture", "出柜烟丝含水率(%)", 12.50, 0.50),
        ),
        inlet_from="flavoring",
    ),
)

# 上游工序映射（与 CHAIN 中 inlet_from 一致，供按 key 查询使用）。
UPSTREAM: dict[str, str | None] = {stage.key: stage.inlet_from for stage in CHAIN}

STAGE_BY_KEY: dict[str, ProcessStage] = {stage.key: stage for stage in CHAIN}


def stage_keys() -> list[str]:
    """按工艺顺序返回工序 key 列表。"""
    return [stage.key for stage in CHAIN]
