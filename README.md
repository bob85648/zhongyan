# hubeizhongyan

武汉中烟历史传感器数据分析与展示系统。

当前仓库已初始化前后端基础开发框架，并补齐了最小可跑通的历史数据演示流程：

- `backend`：Spring Boot 3 + Maven
- `frontend`：Vue 3 + TypeScript + Vite + Element Plus + Pinia + Vue Router

详细启动方式见文末。

## 目录结构

```text
hubeizhongyan/
├─ backend/    Java 后端（8080，PostgreSQL）
├─ frontend/   Vue 前端（5173）
├─ ml/         Python 清洗预测训练服务（8001）
├─ scripts/    一键启动/停止与数据库初始化脚本
└─ README.md
```

## 一键启动（推荐）

系统由三个服务组成：Python 清洗预测服务(8001)、Java 后端(8080)、前端(5173)，
外加 PostgreSQL 数据库。一条命令全部拉起（首次运行自动安装依赖、打包后端、
初始化 hbzy 库表；已在运行的服务自动跳过）：

Windows：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1
```

Linux / 服务器：

```bash
bash scripts/start_all.sh
```

停止：`scripts\stop-all.ps1` / `scripts/stop_all.sh`（不会停 PostgreSQL）。
启动完成后访问 `http://localhost:5173`，可在“导入任务”上传原始批次数据，在“模型管理”查看已有模型、触发训练并下载模型压缩包，在“预测分析”查看预测偏差预警。

## 训练后直接使用模型：实时回放

“模型管理”验证发布成功后，点击“使用此模型 · 实时回放”；也可从“已发布模型”列表进入。
在“实时预测”中选择模型和批次，检查数据后开始 1/10/60 倍速回放，支持暂停、继续、历史记录和 CSV 导出。
新验证 Excel 单独存放，不自动加入训练；页面按实际值到达时间计算 MAE/RMSE，明确标注“历史回放”。
完整操作与指标口径见 [实时回放使用说明](docs/realtime-replay-guide.md)。

## 后端启动

```powershell
cd backend
mvn "-Dmaven.repo.local=.mvn-repo" package -DskipTests
java -jar target/historical-analysis-backend-0.0.1-SNAPSHOT.jar
```

默认端口：`8080`

说明：在当前 Windows 中文路径环境下，`spring-boot:run` 可能出现主类加载失败，推荐直接使用可执行 `jar` 启动。

测试接口：

- `GET http://localhost:8080/api/health`
- `GET http://localhost:8080/api/system/info`
- `GET http://localhost:8080/api/demo/overview`

## 前端启动

```powershell
cd frontend
npm install
npm run dev
```

默认端口：`5173`

前端开发环境已配置代理到 `http://localhost:8080`。

## 当前已完成内容

1. 后端基础工程结构与配置。
2. 统一响应体与全局异常处理。
3. 基础健康检查与系统信息示例接口。
4. PostgreSQL 正式库表结构（唯一 schema 来源：`backend/src/main/resources/sql/postgresql/hbzy_schema.sql`）。
5. 前端基础布局、路由、状态管理与 API 封装。
6. 首页分析页，可查看单批次趋势、多批次对比和批次统计表。
7. 导入任务页，上传原始宽表 Excel 直接写入正式分析表。
8. 预测分析页：原始批次导入自动清洗预测、模型训练、偏差预警与工序间传递链。
9. 模型管理页：按工序查看 60/300 秒模型、训练状态和评估指标，并下载成对的 `.joblib` + `.json` 模型包。

### 模型操作顺序

1. 进入“导入任务”，选择同一工序的不同批次原始 Excel，点击“上传（分析库 + 训练数据区一次到账）”。
2. 同一工序至少归档 2 个批次后，进入“模型管理”，点击“训练模型”。
3. 训练完成后，在“已有模型”区域点击“下载模型”。下载包包含模型文件、元数据和使用说明。

启动脚本支持本机 PostgreSQL，也支持仅安装 Docker 的 Windows 环境：找不到本机 `psql` 时会自动使用运行中的 `hbzy-postgres` 容器执行数据库检查和非破坏性迁移。
