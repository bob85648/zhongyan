# hubeizhongyan

武汉中烟历史传感器数据分析与展示系统。

- `backend`：Spring Boot 3.3.5 + Maven + MyBatis-Plus（JDK 17）
- `frontend`：Vue 3 + TypeScript + Vite + Element Plus + Pinia + Vue Router
- 数据库：PostgreSQL（本机已验证为 PostgreSQL 18，端口 `5434`，账号 `postgres`，口令通过环境变量 `HBZY_DB_PASSWORD` 提供，库名 `hbzy`）

> 说明：仓库早期版本内置过 H2 演示库，当前后端正式表模型与 SQL 方言均已切到 PostgreSQL；H2 相关配置仅保留在单元测试中。

## 本机环境基线（已验证）

| 组件 | 本机版本 / 路径 | 备注 |
| --- | --- | --- |
| JDK | 17.0.16，`D:\jdk17` | 项目 `java.version=17`，IDEA 与打包均用 17，勿用 PATH 上的 JDK 21 |
| Maven | 3.9.11，`D:\apache-maven-3.9.11` | 全局已配置阿里云镜像 |
| Node | nvm-windows 管理，当前激活 v22.18.0（npm 10.9.3）；**切勿用 v14**（Vite 5 用到 `??=` 语法，v14 会报 `Unexpected token '??='`） | npm 源为 npmmirror |
| PostgreSQL | 18，`D:\PostSQL18` | 服务名 `postgresql-x64-18`，监听 `localhost:5434` |
| 后端端口 | `8080` | 前端代理 `/api` 到 `http://localhost:8080` |
| 前端端口 | `5173` | 访问入口 `http://localhost:5173/` |

## 方式一：命令行一键启动（推荐）

在仓库根目录打开 PowerShell（pwsh 7 或 Windows PowerShell 5.1 均可）：

```powershell
# 一键：初始化/重置本地库 → 启动后端 → 等待健康检查 → 启动前端 → 打开浏览器
.\scripts\start-all.ps1
```

其他单步脚本：

| 脚本 | 作用 |
| --- | --- |
| `scripts\init_local_db.ps1` | 创建 `hbzy` 库（不存在时）、导入正式表结构、写入演示种子数据；可重复执行（表会重建，种子数据幂等跳过） |
| `scripts\start-backend.ps1` | 启动后端 jar；端口已占用则跳过；找不到 jar 时先 `mvn package` |
| `scripts\start-frontend.ps1` | 启动 Vite 开发服务；`node_modules` 缺失时先 `npm install` |
| `scripts\stop-all.ps1` | 按命令行匹配停止本项目后端 java 与前端 node 进程，不误杀其他程序 |

后端连接参数写在被 `.gitignore` 忽略的 `backend\src\main\resources\application-local.yml`，激活方式为 `-Dspring.profiles.active=local`。

## 方式二：在 IDEA 中启动

1. `File → Open` 选择仓库根目录 `zhongyan`，IDEA 识别 `backend\pom.xml` 后作为 Maven 项目导入（右侧 Maven 面板可点 `Reload All Maven Projects`）。
2. `File → Project Structure → Project`，SDK 选 `17`（`D:\jdk17`），语言级别 `17`。
3. 运行配置已预置为 **「后端：历史数据分析系统」**（`.idea\runConfigurations\`），主类 `com.hubeizhongyan.HistoricalAnalysisApplication`，VM 参数 `-Dspring.profiles.active=local`，直接点绿色三角运行即可。
   - 若导入后 Maven 模块名不是 `historical-analysis-backend`，在运行配置里把 `Use classpath of module` 选到后端模块即可。
4. 前端在 IDEA 内置终端进入 `frontend` 目录：`npm install`（首次）后 `npm run dev`，浏览器打开 `http://localhost:5173/`。

> Windows 中文路径环境下 `mvn spring-boot:run` 可能主类加载失败；后端推荐以可执行 jar 方式运行：
> `cd backend; mvn -DskipTests package; java -jar target\historical-analysis-backend-0.0.1-SNAPSHOT.jar --spring.profiles.active=local`

## 数据库初始化说明

- 正式表 DDL：`backend\src\main\resources\sql\postgresql\hbzy_schema.sql`
  - `process_info`（工序）、`dim_process_metric`（测点类别）、`fact_process_metric_value`（时序事实明细）、`ads_batch_metric_stat`（批次统计结果）、`uploaded_file` / `import_task`（导入记录）、`stg_import_sensor_record`（导入临时表）
- 演示种子数据：`scripts\local\seed_demo.sql`（3 条内置工序、2 个测点、3 个批次、18 条时序点、6 条统计结果；仅用于开发联调，不代表生产数据）

## 接口清单

- 健康检查：`GET http://localhost:8080/api/health`
- 系统信息：`GET http://localhost:8080/api/system/info`
- 演示分析：`/api/demo/overview`、`/api/demo/processes`、`/api/demo/variables`、`/api/demo/batches`、`/api/demo/batch-detail`、`/api/demo/trend`、`/api/demo/comparison`、`/api/demo/batch-statistics`、`/api/demo/quality-analysis`
- 接口文档：`http://localhost:8080/swagger-ui.html`

## 目录结构

```text
zhongyan/
├─ backend/        # Spring Boot 后端
├─ frontend/      # Vue3 前端
├─ scripts/       # 本机初始化与启停脚本
└─ README.md
```
