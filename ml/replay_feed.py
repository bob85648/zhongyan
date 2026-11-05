"""
文件名称：replay_feed
文件说明：实时链路回放验证器。把一个真实归档批次文件按时间顺序回放进
"仿真历史库"表 stg_realtime_feed（长表结构与工厂数采中间库同型），用于在
没有工厂实时数据源的环境下，端到端验证 搬运工→预测服务→回流→自动重训
的完整链路。回放的数值是真实生产数据，只是时间被加速。
开发者：czd
运行方式：python -m ml.replay_feed <批次xlsx路径> [--speed 60] [--truncate]
  --speed N   加速倍数（默认 60：真实 10 秒采样间隔压缩为 1/6 秒）
  --truncate  回放前清空仿真历史库表
依赖：pip install psycopg2-binary
"""

import sys
import time
from pathlib import Path

import psycopg2

from ml.closed_loop.real_data import parse_wide_excel

DDL = """
CREATE TABLE IF NOT EXISTS stg_realtime_feed (
    id BIGSERIAL PRIMARY KEY,
    collect_time TIMESTAMP NOT NULL,
    batch_no VARCHAR(128) NOT NULL,
    metric_name VARCHAR(255) NOT NULL,
    metric_value DOUBLE PRECISION,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_stg_realtime_feed_time ON stg_realtime_feed (collect_time);
"""


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    path = Path(sys.argv[1])
    speed = 60.0
    if "--speed" in sys.argv:
        speed = float(sys.argv[sys.argv.index("--speed") + 1])

    data = parse_wide_excel(path)
    print(f"回放 {data.spec.name} 批次 {data.batch_no}（{len(data.values)} 个时刻，"
          f"{data.values.shape[1]} 个测点，加速 {speed}x）")

    conn = psycopg2.connect(host="localhost", port=5432, dbname="hbzy",
                            user="postgres", password="123456")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(DDL)
    if "--truncate" in sys.argv:
        cur.execute("TRUNCATE stg_realtime_feed")
        print("已清空仿真历史库表")

    tick = 10.0 / speed  # 真实采样间隔 10 秒
    inserted = 0
    started = time.time()
    for ts, row in data.values.iterrows():
        records = [(ts, data.batch_no, metric, float(value))
                   for metric, value in row.items() if value == value]  # 跳过 NaN
        if records:
            cur.executemany(
                "INSERT INTO stg_realtime_feed (collect_time, batch_no, metric_name, metric_value) "
                "VALUES (%s, %s, %s, %s)", records)
            inserted += len(records)
        time.sleep(tick)
    print(f"回放完成：{inserted} 条测点记录，耗时 {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
