-- 本地演示种子数据（仅用于开发联调，不代表正式生产数据）
-- 与 backend/src/main/resources/sql/postgresql/hbzy_schema.sql 表结构对应

-- 内置工序主数据（与 BusinessProcessRegistry 保持一致）
INSERT INTO process_info (id, process_code, process_name, description, enabled, created_at, updated_at)
VALUES
    (1, 'PROC_SHEET_DRYING', '薄板烘丝', '薄板烘丝工序历史数据分析', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    (2, 'PROC_LOOSE_REMOISTENING', '松散回潮', '松散回潮工序历史数据分析', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    (3, 'PROC_TOBACCO_DRYING', '烟丝干燥', '烟丝干燥工序历史数据分析', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;

-- 数据类别（测点）主数据，先挂在 1 号工序下供页面展示
INSERT INTO dim_process_metric (id, process_id, metric_code, metric_name, source_column_name, metric_order, created_at)
VALUES
    (1, 1, 'P001', '出口温度', '出口温度', 1, CURRENT_TIMESTAMP),
    (2, 1, 'P002', '出口水分', '出口水分', 2, CURRENT_TIMESTAMP)
ON CONFLICT (process_id, metric_code) DO NOTHING;

-- 批次统计结果
INSERT INTO ads_batch_metric_stat (
    id, process_id, import_run_id, source_file, batch_no, metric_code, metric_name, sample_count,
    avg_value, variance_value, stddev_value, min_value, max_value, start_time, end_time, created_at
) VALUES
    (1, 1, 'RUN-001', 'hbzy.xlsx', 'BATCH-A-001', 'P001', '出口温度', 3, 100.000000, 1.000000, 1.000000, 99.000000, 104.000000, '2025-01-21 09:35:10', '2025-01-21 09:35:30', CURRENT_TIMESTAMP),
    (2, 1, 'RUN-001', 'hbzy.xlsx', 'BATCH-A-001', 'P002', '出口水分', 3, 12.000000, 0.002500, 0.050000, 11.950000, 12.050000, '2025-01-21 09:35:10', '2025-01-21 09:35:30', CURRENT_TIMESTAMP),
    (3, 1, 'RUN-001', 'hbzy.xlsx', 'BATCH-B-001', 'P001', '出口温度', 3, 101.000000, 9.000000, 3.000000, 98.000000, 104.000000, '2025-01-21 10:35:10', '2025-01-21 10:35:30', CURRENT_TIMESTAMP),
    (4, 1, 'RUN-001', 'hbzy.xlsx', 'BATCH-B-001', 'P002', '出口水分', 3, 12.300000, 0.040000, 0.200000, 12.000000, 12.500000, '2025-01-21 10:35:10', '2025-01-21 10:35:30', CURRENT_TIMESTAMP),
    (5, 1, 'RUN-001', 'hbzy.xlsx', 'BATCH-C-001', 'P001', '出口温度', 3, 102.000000, 49.000000, 7.000000, 95.000000, 109.000000, '2025-01-21 11:35:10', '2025-01-21 11:35:30', CURRENT_TIMESTAMP),
    (6, 1, 'RUN-001', 'hbzy.xlsx', 'BATCH-C-001', 'P002', '出口水分', 3, 12.800000, 0.250000, 0.500000, 12.000000, 13.400000, '2025-01-21 11:35:10', '2025-01-21 11:35:30', CURRENT_TIMESTAMP);

-- 时序事实明细
INSERT INTO fact_process_metric_value (
    id, process_id, import_run_id, source_file, source_sheet, process_time, batch_no, metric_code, metric_name, metric_value, created_at
) VALUES
    (1, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 09:35:10', 'BATCH-A-001', 'P001', '出口温度', 99.800000, CURRENT_TIMESTAMP),
    (2, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 09:35:20', 'BATCH-A-001', 'P001', '出口温度', 100.200000, CURRENT_TIMESTAMP),
    (3, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 09:35:30', 'BATCH-A-001', 'P001', '出口温度', 104.500000, CURRENT_TIMESTAMP),
    (4, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 09:35:10', 'BATCH-A-001', 'P002', '出口水分', 11.980000, CURRENT_TIMESTAMP),
    (5, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 09:35:20', 'BATCH-A-001', 'P002', '出口水分', NULL, CURRENT_TIMESTAMP),
    (6, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 09:35:30', 'BATCH-A-001', 'P002', '出口水分', 12.050000, CURRENT_TIMESTAMP),
    (7, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 10:35:10', 'BATCH-B-001', 'P001', '出口温度', 98.500000, CURRENT_TIMESTAMP),
    (8, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 10:35:20', 'BATCH-B-001', 'P001', '出口温度', 101.500000, CURRENT_TIMESTAMP),
    (9, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 10:35:30', 'BATCH-B-001', 'P001', '出口温度', 103.000000, CURRENT_TIMESTAMP),
    (10, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 10:35:10', 'BATCH-B-001', 'P002', '出口水分', 12.100000, CURRENT_TIMESTAMP),
    (11, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 10:35:20', 'BATCH-B-001', 'P002', '出口水分', 12.300000, CURRENT_TIMESTAMP),
    (12, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 10:35:30', 'BATCH-B-001', 'P002', '出口水分', 12.450000, CURRENT_TIMESTAMP),
    (13, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 11:35:10', 'BATCH-C-001', 'P001', '出口温度', 95.500000, CURRENT_TIMESTAMP),
    (14, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 11:35:20', 'BATCH-C-001', 'P001', '出口温度', 102.200000, CURRENT_TIMESTAMP),
    (15, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 11:35:30', 'BATCH-C-001', 'P001', '出口温度', 108.300000, CURRENT_TIMESTAMP),
    (16, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 11:35:10', 'BATCH-C-001', 'P002', '出口水分', 12.100000, CURRENT_TIMESTAMP),
    (17, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 11:35:20', 'BATCH-C-001', 'P002', '出口水分', 12.900000, CURRENT_TIMESTAMP),
    (18, 1, 'RUN-001', 'hbzy.xlsx', '0', '2025-01-21 11:35:30', 'BATCH-C-001', 'P002', '出口水分', 13.300000, CURRENT_TIMESTAMP);

-- 演示导入任务记录
INSERT INTO uploaded_file (id, process_id, file_name, file_size, file_type, uploaded_at)
VALUES (1, 1, 'hbzy.xlsx', 18, 'xlsx', CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;

INSERT INTO import_task (id, file_id, process_id, process_name, generated_batch_code, status, total_rows, success_rows, failed_rows, message, created_at, finished_at)
VALUES (1, 1, 1, '薄板烘丝', 'BATCH-A-001, BATCH-B-001, BATCH-C-001', '成功', 18, 18, 0, '本地演示种子数据', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;
