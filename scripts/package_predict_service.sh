#!/usr/bin/env bash
# 文件名称：package_predict_service.sh
# 文件说明：打包"工厂预测服务"交付物。产物为一个自包含 zip：预测服务代码 +
# 已训练模型 + 依赖清单 + 双平台启动脚本 + 部署对接手册。训练数据归档
# （ml/data/，保密）与试验报告一律不入包；工厂侧无需 Java/数据库/前端。
# 用法：bash scripts/package_predict_service.sh   产物在 dist/ 目录
# 开发者：czd

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date +%Y%m%d-%H%M)"
STAGE="$ROOT/dist/predict-service"
ZIP="$ROOT/dist/predict-service-$STAMP.zip"

rm -rf "$STAGE"
mkdir -p "$STAGE/ml"

# 代码与模型（排除保密归档、报告与缓存）
cp "$ROOT"/ml/*.py "$ROOT/ml/requirements.txt" "$STAGE/ml/"
cp -r "$ROOT/ml/closed_loop" "$STAGE/ml/closed_loop"
cp -r "$ROOT/ml/models" "$STAGE/ml/models"
find "$STAGE" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

# 手册随包分发：部署手册作 README，模型维护/扩展手册进 docs/，
# 保证接手方（含 AI 助手）拿到包即拥有完整改造说明
cp "$ROOT/docs/factory-deployment-guide.md" "$STAGE/README.md"
mkdir -p "$STAGE/docs"
cp "$ROOT/docs/model-maintenance-guide.md" \
   "$ROOT/docs/extension-and-realtime-guide.md" "$STAGE/docs/"

# Linux 启动脚本
cat > "$STAGE/start-service.sh" << 'EOF'
#!/usr/bin/env bash
# 工厂预测服务启动脚本（Linux）。首次运行自动安装依赖；默认端口 8001。
set -e
cd "$(dirname "$0")"
PORT="${PREDICT_SERVICE_PORT:-8001}"
python3 -c 'import fastapi, uvicorn, sklearn, pandas' 2>/dev/null \
  || pip3 install -r ml/requirements.txt
echo "预测服务启动：http://0.0.0.0:$PORT （健康检查 /health，接口文档 /docs）"
exec python3 -m uvicorn ml.service:app --host 0.0.0.0 --port "$PORT"
EOF
chmod +x "$STAGE/start-service.sh"

# Windows 启动脚本
cat > "$STAGE/start-service.ps1" << 'EOF'
# 工厂预测服务启动脚本（Windows）。首次运行自动安装依赖；默认端口 8001。
Set-Location $PSScriptRoot
$port = if ($env:PREDICT_SERVICE_PORT) { $env:PREDICT_SERVICE_PORT } else { 8001 }
python -c "import fastapi, uvicorn, sklearn, pandas" 2>$null
if ($LASTEXITCODE -ne 0) { python -m pip install -r ml\requirements.txt }
Write-Host "预测服务启动：http://0.0.0.0:$port （健康检查 /health，接口文档 /docs）"
python -m uvicorn ml.service:app --host 0.0.0.0 --port $port
EOF

(cd "$ROOT/dist" && rm -f predict-service-*.zip \
  && zip -qr "$(basename "$ZIP")" predict-service)
echo "交付包已生成：$ZIP"
du -sh "$ZIP" | awk '{print "体积：" $1}'
