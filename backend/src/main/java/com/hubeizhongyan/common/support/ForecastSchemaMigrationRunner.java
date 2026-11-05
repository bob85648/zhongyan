/*
 * 文件说明：预测结果表的非破坏性增量迁移。
 * 旧 Docker 数据卷可能已经存在正式分析表，但缺少后来加入的预测结果表。
 * 应用启动时使用 IF NOT EXISTS 补齐结构，避免重新执行会 DROP 表的完整 schema。
 */
package com.hubeizhongyan.common.support;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Slf4j
@Component
@RequiredArgsConstructor
public class ForecastSchemaMigrationRunner implements ApplicationRunner {

    private final JdbcTemplate jdbcTemplate;

    @Override
    public void run(ApplicationArguments args) {
        jdbcTemplate.execute("""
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
            )
            """);
        jdbcTemplate.execute("""
            CREATE INDEX IF NOT EXISTS idx_ads_metric_forecast_series
                ON ads_metric_forecast (process_key, batch_no, horizon_seconds, forecast_time)
            """);
        log.info("预测结果表结构检查完成：ads_metric_forecast");
    }
}
