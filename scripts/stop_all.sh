#!/usr/bin/env bash
# 文件名称：stop_all.sh
# 文件说明：停止 start_all.sh 拉起的三个服务（前端 Vite、Java 后端、Python 清洗
# 预测服务）。优先按 logs/ 下 PID 文件停止，并按进程特征兜底清理；不触碰
# PostgreSQL 数据库服务。
# 用法：bash scripts/stop_all.sh
# 开发者：czd

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT/logs"

stop_one() { # 参数：服务名 pid文件 进程特征
  local name="$1" pid_file="$2" pattern="$3" stopped=0 pid=""
  if [ -f "$pid_file" ]; then
    pid="$(cat "$pid_file" 2>/dev/null)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null && stopped=1
    fi
    rm -f "$pid_file"
  fi
  pkill -f "$pattern" 2>/dev/null && stopped=1
  if [ "$stopped" = 1 ]; then
    printf '[stop-all] 已停止 %s\n' "$name"
  else
    printf '[stop-all] %s 未在运行\n' "$name"
  fi
}

stop_one "前端 Vite" "$LOG_DIR/frontend.pid" "frontend/node_modules"
stop_one "Java 后端" "$LOG_DIR/backend.pid" "historical-analysis-backend.*\.jar"
stop_one "Python 服务" "$LOG_DIR/ml-service.pid" "uvicorn ml\.service:app"
