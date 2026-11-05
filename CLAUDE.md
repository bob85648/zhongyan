# AI 助手接手指南（CLAUDE.md）

任何 AI 助手/开发者接手本仓库前，先读本文件建立全图，再按任务读对应手册。

## 系统一句话

武汉中烟制丝历史数据分析与出口水分预测系统：Excel 批次宽表导入 → 清洗 →
分析库统计 + 模型训练数据区归档 → 跨批次时序模型（60/300 秒提前预测）→
页面预警标红 → 工序间传递链 → 工厂侧实时预测服务。

## 结构与端口

- `frontend/` Vue3 + Element Plus（5173，Vite 代理 → 8080）
- `backend/` Spring Boot 3（8080），PostgreSQL `hbzy` 库；唯一建表脚本
  `backend/src/main/resources/sql/postgresql/hbzy_schema.sql`
- `ml/` Python FastAPI（8001）：清洗/预测/训练/预警阈值/传递链/实时推理；
  模型在 `ml/models/`（进 Git），训练归档在 `ml/data/archive/`（保密，不进 Git）
- 一键启停 `scripts/start_all.sh|stop_all.sh`（Linux）/ `start-all.ps1|stop-all.ps1`（Windows）
- 工厂交付打包 `scripts/package_predict_service.sh` → `dist/`（不进 Git）

## 按任务读哪份手册

| 任务 | 手册 |
|---|---|
| 新增工序 / 目标不是含水率 / 导出模板变了 / 跑算法擂台 / 接实时数据源 | `docs/extension-and-realtime-guide.md` |
| 模型契约、字段增删改适配、重训验收发布回退、精度下降排查 | `docs/model-maintenance-guide.md` |
| 工厂服务器部署、/predict-latest 对接契约、模型热更新 | `docs/factory-deployment-guide.md` |

## 不可破坏的约定

1. **诚实原则**：一切模型以留一批次交叉验证技能分（相对 persistence 基线）
   为准，技能分 ≤0 不上线、页面如实显示负分；禁止演示/占位数据混入正式页面。
2. **两处工序词表必须同步**：Python `ml/closed_loop/real_data.py::PROCESS_SPECS`
   与 Java `common/support/BusinessProcessRegistry`（同名同序，目标测点列一致）。
3. **统一导入枢纽**：任何入口上传都走 `ImportDemoServiceImpl.upload`
   （自动识别工序 → 分析库 + 训练归档/预测一次到账），不要另开旁路。
4. **解析边界**：文件格式适配只改 `real_data.py::parse_wide_excel` 与
   `imports/support/ExcelImportParser`，保持二者返回契约不变。
5. **原始生产数据保密**：`ml/data/` 永不入 Git、永不进交付包。
6. 提交信息用中文、按模块前缀（feat/fix/exp）；开发者署名 czd。

## 常用验证命令

```bash
bash scripts/start_all.sh                 # 全栈启动（含库表初始化）
cd frontend && npx vue-tsc -b             # 前端类型检查
cd backend && mvn -q -Dmaven.repo.local=.mvn-repo package -DskipTests
python3 -m ml.model_tournament drying     # 算法擂台
curl localhost:8001/train-status          # 归档与模型状态
```
