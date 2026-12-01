# 襄阳卷烟厂制丝水分链路分析系统

面向制丝生产的水分数据治理与统计展示平台：覆盖**松散回潮 → 烟片加料 → 烟丝加香 → 叶丝干燥**四道工序全链路，并与成品烟支水分做对照。本期完成数据清洗、入库与只读统计展示，时序预测模型预留独立入口，后续离线训练后接入。

## 功能模块

| 模块 | 路由前缀 | 说明 |
| --- | --- | --- |
| 制丝总览看板 | `/api/overview` | 批次/测点/稳态点数/链路匹配/环境概览，工序关键水分指标与季节分层对比 |
| 工序过程分析 | `/api/process` | 批次下钻、单测点稳态趋势、多批次均值对比、批次×测点稳态统计 |
| 水分链路追溯 | `/api/linkage` | 同批次跨工序水分曲线串联，固定四工序骨架，缺数据节点补空并对照成品水分 |
| 质量指标分析 | `/api/quality` | 均值、波动（标准差）、缺失率、达标率，分牌号排名与明细 |
| 数据治理台账 | `/api/governance` | 测点台账、启用/剔除统计、水分仪修正值台账、异常批次号标记 |
| 基础数据字典 | `/api/master` | 工序、牌号、测点、水分仪主数据查询 |
| 水分预测模型 | `/api/forecast` | 本期占位：未启用，规划基线均值 / Ridge 回归 / HGBDT 梯度提升三类模型 |

## 技术栈

- **后端**：Spring Boot 3.3.5、JDK 17、JdbcTemplate、PostgreSQL 18；统一响应体 `ApiResponse{code, message, data}`，字段统一 snake_case。
- **前端**：Vue 3 + TypeScript + Vite 5、Element Plus、Vue Router、Pinia、ECharts 5；左右独立滚动布局，图表懒初始化与自适应缩放。
- **数据链路**：Python 离线脚本完成清洗与批量入库；Web 端只读查询，概览/对比/链路/达标分析走聚合表，单批次时序曲线按需查明细。

## 数据口径要点

- 明细仅入库稳态段（`正常`）；料头、料尾、断料、未生产等非稳态时段不进正式明细，计数仍汇总在批次主表。
- 分牌号分析不混算；按季节（春 3–5、夏 6–8、秋 9–11、冬 12–2）分层；车间温湿度作为混杂因素展示。
- 成品烟支水分对照仅本牌号 `07230`（成品侧对应编码 `04407230N1`）；成品源表中其他成品牌号在查询层排除，不做参考。
- 原始 Excel 只读保留、不修改不删除；清洗后数据集按「工序/月份/批次」同构目录单独存放，可由清洗脚本再生成。
- 前端只展示聚合统计，不提供原始单条记录导出入口。
- 成品烟支水分合格带、部分离线质检指标（整丝率/碎丝率/填充值）等待厂方复核，页面标注「数据缺失 / 不判定」，不伪造数值。

## 目录结构

```text
zhongyan/
├─ backend/          # Spring Boot 后端（七模块 + 判据注册表）
├─ frontend/         # Vue3 前端（页面、API 层、图表封装、格式化工具）
├─ scripts/
│  ├─ etl/           # 离线清洗 clean_dataset.py、批量入库 import_xiangyang.py
│  ├─ inventory/     # 测点/样本盘点脚本
│  └─ *.ps1          # 本机初始化与启停脚本
├─ docs/              # 改造计划、数据盘点与 ETL 口径说明
└─ data/inventory/   # 本地盘点产物（含真实批次与生产统计，已忽略，不提交）
```

## 本地启动

### 前置环境

| 组件 | 版本要求 |
| --- | --- |
| JDK | 17 |
| Maven | 3.9+ |
| Node.js | 22.x（含 npm） |
| PostgreSQL | 18，库名 `hbzy`，默认端口 `5434` |

数据库连接通过环境变量或本地 profile 配置（`application-local.yml`，已被 `.gitignore` 忽略），不在代码仓库中固化口令。

### 初始化数据库

```powershell
# 创建库、应用正式表结构与工序主数据（可重复执行）
.\scripts\init_xiangyang_db.ps1

# 离线清洗并批量入库（全量；--reset 清空事实表后重建）
python scripts\etl\import_xiangyang.py --reset
```

### 启动后端

```bash
cd backend
mvn spring-boot:run -Dspring-boot.run.profiles=local
```

后端监听 `http://localhost:8080`，健康检查 `GET /api/health`，接口文档 `/swagger-ui.html`。

### 启动前端

```bash
cd frontend
npm install
npm run dev
```

前端监听 `http://localhost:5173/`，开发代理将 `/api` 转发到 `http://localhost:8080`。生产构建：`npm run build`。

## 主要接口分组

- 总览：`/api/overview/summary`、`/process-stats`、`/season-stats`、`/env-overview`
- 工序：`/api/process/batches`、`/batch-metrics`、`/trend`、`/comparison`
- 链路：`/api/linkage/batches`、`/trace`
- 质量：`/api/quality/metric-quality`、`/brand-ranking`
- 治理：`/api/governance/overview`、`/metric-inventory`、`/meters`、`/dirty-batches`
- 字典：`/api/master/processes`、`/brands`、`/metrics`、`/meters`
- 预测：`/api/forecast/status`

## 当前边界

- 时序预测仅预留入口，不在 Web 端直接产出预测结论；模型在口径复核通过后离线训练、离线评估。
- 成品水分合格带与超差批次、非标准编码批次归属、风选后含水率公差、烘丝环境温湿度缺失等事项，待厂方复核后调整口径。
