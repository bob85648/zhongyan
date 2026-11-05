#!/usr/bin/env bash
# 文件名称：start_all.sh
# 文件说明：Linux/服务器一键启动脚本。依次确保 PostgreSQL 可用（必要时启动服务并
# 初始化 hbzy 库表）、安装缺失依赖、构建缺失产物，然后后台拉起三个服务：
# Python 清洗预测服务(8001)、Java 后端(8080)、前端 Vite 开发服务(5173)。
# 已在运行的服务自动跳过，可重复执行；日志与 PID 记录于 logs/ 目录。
# 用法：bash scripts/start_all.sh        停止：bash scripts/stop_all.sh
# 开发者：czd

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"
cd "$ROOT"

DB_HOST="${HBZY_DB_HOST:-localhost}"
DB_PORT="${HBZY_DB_PORT:-5432}"
DB_NAME="${HBZY_DB_NAME:-hbzy}"
DB_USER="${HBZY_DB_USERNAME:-postgres}"
export PGPASSWORD="${HBZY_DB_PASSWORD:-123456}"

say() { printf '[start-all] %s\n' "$*"; }
fail() { printf '[start-all] 错误：%s\n' "$*" >&2; exit 1; }
db() { psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$@"; }
http_up() { curl -sf -o /dev/null --max-time 2 "$1"; }
wait_http() { # 参数：url 超时秒数 服务名
  local url="$1" timeout="$2" name="$3" i=0
  while ! http_up "$url"; do
    i=$((i + 1))
    [ "$i" -ge "$timeout" ] && fail "$name 在 ${timeout}s 内未就绪，请查看 logs/ 下对应日志"
    sleep 1
  done
  say "$name 已就绪：$url"
}

# ---------- 1. PostgreSQL ----------
if ! pg_isready -h "$DB_HOST" -p "$DB_PORT" -q 2>/dev/null; then
  say "PostgreSQL 未运行，尝试启动本机服务..."
  (service postgresql start 2>/dev/null \
    || systemctl start postgresql 2>/dev/null \
    || pg_ctlcluster 16 main start 2>/dev/null) || true
  for _ in $(seq 1 15); do
    pg_isready -h "$DB_HOST" -p "$DB_PORT" -q 2>/dev/null && break
    sleep 1
  done
fi
pg_isready -h "$DB_HOST" -p "$DB_PORT" -q 2>/dev/null \
  || fail "PostgreSQL ($DB_HOST:$DB_PORT) 不可达，请先启动数据库"

# 首装场景：本机 postgres 用户尚无密码时，走管理员通道补设（仅 root + 本机库时尝试）
if ! db -d postgres -tAc 'SELECT 1' >/dev/null 2>&1; then
  if [ "$(id -u)" = "0" ] && [ "$DB_HOST" = "localhost" ]; then
    say "为本机 $DB_USER 用户设置初始密码..."
    su - postgres -c "psql -tAc \"ALTER USER $DB_USER WITH PASSWORD '$PGPASSWORD';\"" \
      >/dev/null 2>&1 || true
  fi
  db -d postgres -tAc 'SELECT 1' >/dev/null 2>&1 \
    || fail "数据库认证失败，请检查 HBZY_DB_USERNAME/HBZY_DB_PASSWORD"
fi

if ! db -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1; then
  say "创建数据库 $DB_NAME..."
  db -d postgres -c "CREATE DATABASE $DB_NAME" >/dev/null || fail "建库失败"
fi
# 建表：hbzy_schema.sql 是唯一的库表来源（含预测表），且为 DROP 重建脚本——
# 仅在核心表全部缺失（全新库）时执行；部分缺失说明库处于人工改动过的中间态，
# 提示人工处理，绝不自动重建以免清掉已有数据
has_dim=$(db -d "$DB_NAME" -c 'SELECT 1 FROM dim_process_metric LIMIT 1' >/dev/null 2>&1 && echo 1 || echo 0)
has_forecast=$(db -d "$DB_NAME" -c 'SELECT 1 FROM ads_metric_forecast LIMIT 1' >/dev/null 2>&1 && echo 1 || echo 0)
if [ "$has_dim" = 0 ] && [ "$has_forecast" = 0 ]; then
  say "初始化库表 (hbzy_schema.sql)..."
  db -d "$DB_NAME" -q -f backend/src/main/resources/sql/postgresql/hbzy_schema.sql >/dev/null \
    || fail "hbzy_schema.sql 执行失败"
elif [ "$has_dim" = 0 ] || [ "$has_forecast" = 0 ]; then
  say "警告：库表不完整（部分核心表缺失）。请人工核对后执行 hbzy_schema.sql（注意其为 DROP 重建脚本）"
fi

MIGRATION="backend/src/main/resources/sql/postgresql/20260905_forecast_migration.sql"
if [ -f "$MIGRATION" ]; then
  say "执行非破坏性数据库迁移..."
  db -d "$DB_NAME" -q -f "$MIGRATION" >/dev/null || fail "预测表增量迁移失败"
fi

# ---------- 2. Python 清洗预测服务 (8001) ----------
if http_up http://localhost:8001/health; then
  say "Python 服务已在运行，跳过"
else
  python3 -c 'import fastapi, uvicorn, sklearn, pandas, openpyxl' 2>/dev/null || {
    say "安装 Python 依赖..."
    pip3 install -q -r ml/requirements.txt || fail "Python 依赖安装失败"
  }
  say "启动 Python 清洗预测服务..."
  nohup python3 -m uvicorn ml.service:app --port 8001 >>"$LOG_DIR/ml-service.log" 2>&1 &
  echo $! >"$LOG_DIR/ml-service.pid"
  wait_http http://localhost:8001/health 30 "Python 服务"
fi

# ---------- 3. Java 后端 (8080) ----------
if http_up http://localhost:8080/api/health; then
  say "Java 后端已在运行，跳过"
else
  JAR=$(ls backend/target/historical-analysis-backend-*.jar 2>/dev/null | head -1)
  if [ -z "$JAR" ]; then
    say "打包 Java 后端（首次运行需下载依赖，约数分钟）..."
    (cd backend && mvn -q -Dmaven.repo.local=.mvn-repo package -DskipTests) \
      || fail "后端打包失败"
    JAR=$(ls backend/target/historical-analysis-backend-*.jar 2>/dev/null | head -1)
  fi
  [ -n "$JAR" ] || fail "未找到后端 jar"
  say "启动 Java 后端..."
  nohup java -jar "$JAR" >>"$LOG_DIR/backend.log" 2>&1 &
  echo $! >"$LOG_DIR/backend.pid"
  wait_http http://localhost:8080/api/health 90 "Java 后端"
fi

# ---------- 4. 前端 Vite (5173) ----------
if http_up http://localhost:5173; then
  say "前端已在运行，跳过"
else
  if [ ! -d frontend/node_modules ]; then
    say "安装前端依赖..."
    # replace-registry-host：锁文件固定了 npmmirror 源，换环境时自动改写为本机
    # 配置的 registry，镜像不可达也能装（版本与完整性校验不受影响）
    (cd frontend && npm ci --no-audit --no-fund --replace-registry-host=always) \
      || fail "前端依赖安装失败"
  fi
  say "启动前端开发服务..."
  (cd frontend && nohup npm run dev >>"$LOG_DIR/frontend.log" 2>&1 &
    echo $! >"$LOG_DIR/frontend.pid")
  wait_http http://localhost:5173 60 "前端"
fi

say "全部就绪：页面 http://localhost:5173 （Java 后端 8080 / Python 服务 8001）"
