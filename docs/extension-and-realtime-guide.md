# 扩展接入与实时预测指南

本文档面向后续接手的开发者或 AI 助手：新增工序、更换目标指标、适配新导出模板、
运行算法擂台、部署实时预测，全部按本文操作，不依赖任何特定协作者的记忆。

系统结构速览：

- `frontend/`：Vue3 页面（5173），经 Vite 代理调用 Java。
- `backend/`：Spring Boot（8080），业务与数据接口，连 PostgreSQL `hbzy` 库
  （唯一建表脚本 `backend/src/main/resources/sql/postgresql/hbzy_schema.sql`）。
- `ml/`：Python FastAPI 服务（8001），清洗/预测/训练/预警阈值/传递链；
  模型文件在 `ml/models/`（进 Git），训练数据归档在 `ml/data/archive/`（不进 Git）。
- 一键启停：`scripts/start_all.sh|stop_all.sh`（Linux）、`scripts/start-all.ps1|stop-all.ps1`（Windows）。

---

## 一、新增一个工序（字段不同也适用）

前提：新工序的导出文件仍是"三列组宽表"模板——`时间` 列 + 每个测点三列
（`<测点名>`、`<测点名>-有效性`、`<测点名>-批次`）。测点名称/数量完全自由，
驱动测点自动发现，无需登记。

需要人工确认的只有 4 件事：**目标测点列名**（要预测的量）、**物理合理范围**、
**预警容差**（工艺允差）、**入口测点列名**（可选，用于工序间传递链）。

### 步骤 1：Python 侧登记工序（唯一的必改点）

编辑 `ml/closed_loop/real_data.py` 的 `PROCESS_SPECS`，按工艺顺序插入一条：

```python
ProcessSpec(
    key="cutting",                      # 英文短名，作为模型文件/归档目录名
    name="切丝",                        # 页面显示名
    name_en="Cutting",
    target="A切丝出口叶丝宽度",          # 目标测点列名（与导出文件表头完全一致）
    target_range=(0.5, 1.5),            # 物理合理范围，越界剔除
    alert_band=0.1,                     # 预警容差（±，单位同目标量）
    inlet="A切丝入口叶丝含水率",         # 可选：入口测点，填了自动进传递链
),
```

插入位置 = 工艺链中的位置（传递链按 `PROCESS_SPECS` 顺序自动连接）。
目标不必是含水率：任何连续型关键指标（温度、宽度、比例）均可，
`target_range` 与 `alert_band` 按该量的单位填写。

### 步骤 2：Java 侧登记工序主数据

在 `backend/.../common/support/BusinessProcessRegistry.java` 的 `DEFINITIONS`
里加一行（id 顺延，最后一个参数是目标测点列名，导入时靠它自动识别工序）：

```java
new BusinessProcessDefinition(5L, "PROC_CUTTING", "切丝", "切丝工序历史数据分析",
    "A切丝出口叶丝宽度"),
```

应用启动时会自动把它播种/更新进 `process_info` 表；所有页面下拉与工序管理
列表读取的是 `process_info`（数据库），注册表仅作播种与表头自动识别。
注意：注册表工序集合与 Python 侧 PROCESS_SPECS 保持同名同序，两侧的目标
测点列名必须一致。

### 步骤 3：重启并验证

```bash
bash scripts/stop_all.sh && bash scripts/start_all.sh
```

验证清单（全部通过即接入完成）：

1. 预测分析页"导入原始批次数据"上传新工序文件 → 自动识别工序、清洗、归档；
2. "模型训练"卡片出现新工序一行，归档批次 ≥2 后可点训练；
3. `GET /api/forecast/alert-config` 返回中包含新工序的容差配置；
4. 归档若含同批次号数据，传递链卡片自动出现新链节。

### 交给 AI 执行时的提示词模板

> 在 `ml/closed_loop/real_data.py` 的 PROCESS_SPECS 中按工艺顺序新增工序
> `<名称>`：目标测点列 `<列名>`，物理范围 `(<低>, <高>)`，预警容差 `<±值>`，
> 入口测点 `<列名或无>`；并在 `BusinessProcessRegistry.DEFINITIONS` 新增
> `id=<下一个序号>` 的同名工序。不改其他文件。改完执行
> `bash scripts/stop_all.sh && bash scripts/start_all.sh`，按
> `docs/extension-and-realtime-guide.md` 第一节的验证清单逐项确认。

---

## 二、导出模板变了（不再是三列组宽表）怎么办

解析被刻意收敛在两个文件里，其余全链路不感知文件格式：

| 消费方 | 解析器位置 | 输出契约 |
|---|---|---|
| ML 链路（预测/训练/传递链）| `ml/closed_loop/real_data.py` 的 `parse_wide_excel()` | 返回 `ProcessData`：`values`（时间索引 × 测点数值宽表）、`validity`（同形状的有效性标签，正常段标记为"正常"）、`batch_no`、`spec` |
| 导入任务页（分析库入库）| `backend/.../imports/support/ExcelImportParser.java` | 返回逐行 `ParsedMetricRecord(行号, 时间, 批次, 测点名, 原始值, 有效性标签)` |

适配新模板 = 重写这两个函数的内部实现，**保持返回结构不变**。上游页面、
特征工程、训练、预警、传递链零改动。

操作者需要准备的材料：新模板的一个样例文件 + 三个问题的答案——
时间列是哪列/什么格式？批次号在哪（列/文件名/固定值）？如何判断某行是
正常生产段（有效性标签列？料头料尾标记？还是无标记需按规则截断）？

### 交给 AI 执行时的提示词模板

> 数采导出模板已变更（样例文件见附件）。请只修改
> `ml/closed_loop/real_data.py::parse_wide_excel` 与
> `backend/.../imports/support/ExcelImportParser`，使其解析新模板并保持
> 原有返回结构不变（契约见 `docs/extension-and-realtime-guide.md` 第二节）。
> 时间列为 `<说明>`，批次号来自 `<说明>`，正常段判定为 `<说明>`。
> 改完用样例文件调 `POST /api/forecast/upload-raw` 与
> `POST /api/imports/upload` 各验证一次，确认清洗行数与入库点数合理。

---

## 三、算法擂台（多模型对比）

已就绪，脚本 `ml/model_tournament.py`。任何在 PROCESS_SPECS 登记过、归档
批次 ≥ 约 8 个的工序，一条命令完成 7 模型同折对比
（persistence / Ridge / HGBDT / DLinear / GRU / CNN-TCN / PatchTST）：

```bash
python3 -m ml.model_tournament            # 全部工序
python3 -m ml.model_tournament cutting    # 指定工序
```

结果打印排名并写入 `ml/reports/model_tournament.json`。深度组需要
`pip install torch`（CPU 即可，属可选试验依赖）。判定原则：谁在留一批次
交叉验证赢，谁才有资格进生产候选池；单次快评（3 折）胜出的模型，接入
训练按钮前应以全量留一批次复核。

---

## 四、实时预测部署（在线预警的地基）

系统已提供实时推理接口（模型常驻内存，毫秒级响应）：

```
POST /api/forecast/predict-latest        # Java 网关，转发至 Python /predict-latest
{
  "processKey": "drying",
  "horizonSeconds": 60,                   // 60 或 300
  "rows": [                               // 最近窗口，建议 ≥5 分钟（10 秒采样）
    {"time": "2026-07-26 09:00:00", "values": {"A叶丝干燥出口叶丝含水率": 12.5, "...": 1.0}},
    ...
  ]
}
```

返回：当前值、`horizonSeconds` 秒后的预测值、稳态基准（窗口中位数）、
预警判定（|预测−基准| 是否越出工艺容差）、模型版本与单次时延。

**搬运工已实现**：`ml/realtime_feeder.py`（配置样例 `ml/feeder-config.example.json`），
运行 `python -m ml.realtime_feeder <config.json>`，每个工序一个实例。它做三件事：

1. **实时预测**：按 `pollSeconds` 从数据源增量拉取，滚动维护当前批次窗口，
   调 /predict-latest，预测与预警写入 `outputDir/predictions-*.jsonl`（大屏/MES 消费）；
2. **数据回流**：按批次号累积流数据，批次结束（批次号切换或静默超过
   `batchIdleSeconds`）自动组装成标准宽表 xlsx，调统一导入接口——分析库 +
   训练数据区一次到账，与页面手工上传同一条链路；
3. **自动重训**：回流新批次计满 `autoTrainAfterNewBatches` 个自动触发该工序
   训练，实现"数据越攒越多、模型越用越准"，无需人工值守。

自带两个数据源适配器（工厂接入只改配置或仿写一个适配器）：

- `postgres`：数采落中间库场景，长表 `collect_time/batch_no/metric_name/metric_value`，
  按自增 id 水位增量消费，带 `graceSeconds` 提交宽限期（缓解并发写入的序列
  空洞丢行；如实声明：宽限只能缓解不能根除，写入端应尽量单连接顺序提交）。
  `ml/replay_feed.py` 可把真实归档批次回放进同构的仿真表 `stg_realtime_feed`，
  用于无工厂数据源时的全链路验证；
- `directory`：数采写 CSV 文件场景，列 `time,batch_no,metric_name,metric_value`。

> 给 AI 的提示词（接入工厂真实数据源时）：工厂实时数据位于 `<数据库类型/表名
> 或文件路径/OPC 地址>`，结构为 `<字段说明>`。请仿照 ml/realtime_feeder.py 中
> PostgresSource 的 fetch_new_rows(marker) -> (DataFrame[time,batch_no,metric,value],
> 新水位) 契约实现一个新适配器并注册进 SOURCES，其余（预测/回流/重训）零改动；
> 用 ml/replay_feed.py 的方式先回放验证再接真源。

模型不需要为实时做任何改造——离线训练与在线推理共用同一套特征构造与
模型文件，页面训练出新版本后，实时接口自动加载最新版。
