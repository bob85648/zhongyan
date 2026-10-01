"""独立回放进程，禁止导入 service（避免触发服务启动恢复逻辑）。"""
import sys
from ml.replay import run

if __name__ == "__main__":
    run(sys.argv[1])
