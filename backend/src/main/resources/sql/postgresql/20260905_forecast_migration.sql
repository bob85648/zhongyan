-- 非破坏性增量迁移：补齐预测分析依赖的结果表。
-- 不删除或重建任何现有业务表，适用于已有 hbzy Docker 数据卷。
CREATE TABLE IF NOT EXISTS ads_metric_forecast (
    id BIGINT PRIMARY KEY,
    process_key VARCHAR(64) NOT NULL,
    process_name VARCHAR(128) NOT NULL,
    metric_code VARCHAR(255) NOT NULL,
    metric_name VARCHAR(255) NOT NULL,
    batch_no VARCHAR(128),
    forecast_time TIMESTAMP NOT NULL,
    horizon_seconds INT NOT NULL,
    predicted_value DECIMAL(18, 6) NOT NULL,
    actual_value DECIMAL(18, 6),
    algo VARCHAR(64) NOT NULL,
    model_version VARCHAR(64) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ads_metric_forecast_series
    ON ads_metric_forecast (process_key, batch_no, horizon_seconds, forecast_time);
