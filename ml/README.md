# 制丝工艺闭环建模原型（ml/）

面向襄阳卷烟厂试点项目实施方案的**最小可运行闭环**：数据模拟/清洗 → 单工序分步建模与
算法对比 → 多级传递函数链耦合仿真 → 批次滚动闭环迭代。在真实历史批次数据归集完成前，
以按工艺鱼骨图指标目标生成的模拟数据打通全流程；真实数据接入后仅需替换数据源。

## 与实施方案的对应关系

| 实施方案任务 | 本原型对应模块 |
| --- | --- |
| 数据清洗（缺失值填充、异常值剔除）、时空对齐、标准化（2026.11） | `closed_loop/data_simulator.py`（含缺失/离群注入）、`closed_loop/dataset.py`（MAD 剔除、插值、批次级特征、时间顺序划分） |
| 单工序分步模型搭建、算法选型、算法对比试验（2026.12-2027.1） | `closed_loop/models.py`（naive/Ridge/HGBDT）、`closed_loop/train_single.py`（验证集选型、测试集对比） |
| 多级传递模型、全流程集成、闭环测试、误差溯源（2027.3-4） | `closed_loop/chain_simulation.py`（工序间传递函数 + 逐级前推耦合仿真 + 独立/耦合对比） |
| 新增样本纳入、迭代调参、持续闭环优化（2027.6-9） | `closed_loop/walk_forward.py`（30 批次起步、逐批预测、滑窗重训、冻结对照、漂移场景） |

## 运行方式

```bash
pip install -r ml/requirements.txt
# 在仓库根目录执行
python -m ml.run_all
```

输出全部落在 `ml/reports/`（已 gitignore）：

- `single_stage_metrics.csv`：单工序 × 算法对比明细
- `chain_simulation_detail.csv` / `chain_vs_independent.csv`：耦合闭环仿真明细与汇总
- `walk_forward_detail.csv`：批次滚动闭环逐批误差
- `fig1_single_stage_mae.png` / `fig2_error_propagation.png` / `fig3_walk_forward.png`
- `summary.md`：中文实验总结（结论由实际结果计算生成）

## 实验设计说明

- **两套数据隔离两个问题**：算法对比与耦合仿真使用无漂移数据（回答"模型行不行"）；
  闭环迭代使用含烘丝工况漂移的数据（回答"漂移了怎么办"）。
- **杜绝泄漏**：数据集按批次时间顺序划分；测试集不参与算法选型；walk-forward 中
  模型只见过当前批次之前的数据。
- **耦合仿真假设**：链首用实测原料入口；此后各工序入口水分/温度替换为传递函数作用后
  的上游预测值；入口波动特征（std）以训练批次均值近似（部署时中间实测缺失）。

## 接入真实数据

`BatchSimulator.simulate()` 的输出是长表：`batch_no, batch_index, stage, variable,
minute, value, amb_temp, amb_rh`。真实数据接入时，从正式库 `fact_process_metric_value`
取数并映射到相同结构即可，示例：

```sql
SELECT batch_no,
       metric_code,                -- 映射到 stage + variable
       process_time,               -- 映射到 minute（按批次内相对时间）
       metric_value AS value
FROM fact_process_metric_value
WHERE process_id = :processId
ORDER BY batch_no, process_time;
```

映射要点：

1. `stage`：按 `process_id` / 测点前缀映射到工序 key（见 `process_chain.py`）。
2. `variable`：控制量映射为 `ctrl_<name>`，入口/出口水分温度映射为
   `in_moisture` / `in_temp` / `out_moisture` / `out_temp`。
3. 环境温湿度若无测点，可先以常数占位（特征重要性会自动趋零）。

## 真实批次数据实验（run_real）

已接入襄阳试点导出的真实批次宽表（时间 + 测点值 + 测点-有效性 + 测点-批次，10 秒采样）：

```bash
# 数据文件放任意目录（不要提交进仓库，保密要求），工序段按表头自动识别
python -m ml.run_real <数据目录>
```

- `closed_loop/real_data.py`：模板解析、工序识别（松散回潮/叶片加料/叶丝干燥/叶丝加香）、
  正常段筛选（有效性标签 + 物理范围）
- `closed_loop/within_batch.py`：批次内时序预测——因果滞后/滑窗特征，t+30s/60s/300s
  三档时域，persistence 基线对比，时间顺序 70/30 切分
- 输出在 `ml/reports/real/`；批次数量不足以跨批次建模时，这是真实数据的首选实验形态

## 预测结果接入展示页面

`run_real` 会同时导出 `ml/reports/real/forecast_output.csv`（60 秒时域评估段逐时刻
预测），通过后端接口导入 `ads_metric_forecast` 表后即可在前端"预测分析"页查看：

1. 运行 `python -m ml.run_real <数据目录>` 生成 `forecast_output.csv`
2. 打开前端"预测分析"页，点击"上传预测结果 CSV"（对应 `POST /api/forecast/import`，
   同序列覆盖式更新，重复导入不产生重复数据）
3. 页面按 工序/批次/时域 选择序列，展示实际 vs 预测曲线与 MAE/最大偏差统计

生产部署时可将第 2 步替换为 Python 定时任务直写 PostgreSQL 的
`ads_metric_forecast` 表，接口与页面无需改动。

## 一键导入（推荐）：前端直接上传原始批次 Excel

启动清洗预测微服务后，前端"预测分析"页的"导入原始批次数据（自动清洗+预测）"
按钮即可完成全流程——上传原始宽表 Excel，后端自动转发 Python 服务清洗建模，
预测结果直接入库并刷新页面：

```bash
pip install fastapi uvicorn python-multipart
# 仓库根目录启动，默认端口 8001（后端通过 app.ml-service.base-url 定位）
python -m uvicorn ml.service:app --port 8001
```

链路：前端上传 → Java `POST /api/forecast/upload-raw` → Python
`POST /clean-predict`（清洗统计 + 批次内建模 + 60 秒时域预测）→ Java 入库
`ads_metric_forecast`（同序列覆盖，模型版本 auto-clean-v1）→ 页面展示。

## 跨批次训练与持久化模型（train_process）

批次积累后执行跨批次训练，模型文件落盘 `ml/models/` 并随仓库提交流转：

```bash
python -m ml.train_process <数据目录> drying   # 留一批次交叉验证 + 全量训练持久化
```

- 目标为增量（t+h 相对当前的变化量），特征为水平不变式（目标差分 + 驱动量滑窗异常），
  消除批次间稳态水平差异——这是跨批次泛化打赢 persistence 的关键
- 交叉验证当选算法自动持久化（当前烘丝 5 批次：Ridge，60s 技能分 +12.2%）
- 清洗预测服务自动优先加载 `ml/models/` 最新版本模型全段推理；无模型时退回批次内建模
- 未来数据格式变动的鲁棒性：按元数据特征清单对齐输入列，缺失特征自动以中位数插补
  （Ridge 管道内置 SimpleImputer）或 NaN 处理（HGBDT），测点增删/改名仅损失对应特征信息量

模型管理接口：`GET /models` 查看模型清单，`GET /models/download?processKey=...&horizonSeconds=60&version=v...`
下载指定版本的 `.joblib` 与 `.json` 压缩包。前端“模型管理”页已对这两个接口做了封装。

## 统一七算法训练、验证与发布

前端“模型管理”现在是统一入口，流程为：训练数据检查 → 七算法快速比较 → 排行榜 →
完整留一批次验证并发布 → 归档批次预测试用 → 下载模型。比较算法包括 Persistence、
Ridge、HGBDT、DLinear、GRU、CNN-TCN 和 PatchTST；快速比较最多使用 3 个验证批次，
深度模型每折训练 6 轮。所有算法共享测试批次、测试时间点和预测目标。

长任务由独立 Python 进程执行，状态持久化在 `ml/data/experiments/`。同一时间只允许一个
训练或发布任务，页面每 2 秒恢复/刷新任务状态并支持取消。服务重启时，遗留运行状态会被
标记为“已中断”。主要接口如下：

- `GET /training-capabilities`：依赖和七算法可用性。
- `POST /experiments`、`GET /experiments/{id}`：创建实验和查询进度。
- `POST /experiments/{id}/cancel`、`POST /experiments/{id}/publish`：取消、完整验证并发布。
- `GET /experiments/{id}/report?format=json|csv`：下载实验报告。
- `POST /models/preview`：使用已发布版本对归档批次进行功能试用。

发布模型按“工序 + 预测时域”维护当前版本。深度模型保存为 `.pt`，并在元数据中保存网络
类型、64 点历史窗口和缩放参数；传统模型保存为 `.joblib`。下载 ZIP 包包含权重、完整元数据、
预处理配置、评估摘要和使用说明。训练内归档批次的预测曲线仅用于功能试用，不代表泛化效果。

## 后续路线（对应方案 2027.4"时序建模技术方案"）

1. 批次内时序特征深化：滑窗统计、变化率、工序段耦合特征。
2. 深度时序模型对比：LSTM/TCN → PatchTST / iTransformer；概率输出（DeepAR 类）
   支撑置信带展示。
3. 预测结果落库 `ads_metric_forecast`，由 Spring 后端提供查询接口、前端趋势图叠加
   预测曲线与置信带。
