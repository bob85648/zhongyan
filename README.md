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
启动完成后访问 `http://localhost:5173`，预测分析页即可导入原始批次数据、
触发模型训练并查看预测偏差预警。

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
