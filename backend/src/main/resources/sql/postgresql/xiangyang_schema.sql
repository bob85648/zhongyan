/*
 * 襄阳卷烟厂制丝水分链路分析系统 —— 正式库表结构（M1 新建）
 * 适配真实数据：四工序过程时序、成品水分、水分仪修正值台账、车间温湿度。
 * 说明：旧 hbzy_schema.sql 为早期演示结构，本脚本为当前正式结构。
 */

-- ========== 维度 / 主数据 ==========

DROP TABLE IF EXISTS agg_env_daily;
DROP TABLE IF EXISTS agg_finished_moisture;
DROP TABLE IF EXISTS agg_batch_metric;
DROP TABLE IF EXISTS fact_batch_link;
DROP TABLE IF EXISTS fact_env_humidity;
DROP TABLE IF EXISTS fact_finished_moisture;
DROP TABLE IF EXISTS fact_sensor_value;
DROP TABLE IF EXISTS fact_batch;
DROP TABLE IF EXISTS dim_moisture_meter;
DROP TABLE IF EXISTS dim_metric;
DROP TABLE IF EXISTS dim_brand;
DROP TABLE IF EXISTS dim_process;

CREATE TABLE dim_process (
    id            SMALLINT PRIMARY KEY,
    process_code  VARCHAR(32)  NOT NULL UNIQUE,
    process_name  VARCHAR(64)  NOT NULL,
    stage_order   INT          NOT NULL,
    description   VARCHAR(255),
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE dim_brand (
    id          BIGSERIAL PRIMARY KEY,
    brand_code  VARCHAR(32)  NOT NULL UNIQUE,
    brand_name  VARCHAR(128),
    source      VARCHAR(32),
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE dim_metric (
    id            BIGSERIAL PRIMARY KEY,
    process_id    SMALLINT     NOT NULL REFERENCES dim_process(id),
    metric_code   VARCHAR(64)  NOT NULL,
    metric_name   VARCHAR(255) NOT NULL,
    unit          VARCHAR(32),
    category      VARCHAR(32),
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
    caliber_note  VARCHAR(255),
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (process_id, metric_name)
);

CREATE TABLE dim_moisture_meter (
    id             BIGSERIAL PRIMARY KEY,
    production_unit VARCHAR(64)  NOT NULL,
    param_code     VARCHAR(128) NOT NULL,
    baseline_value NUMERIC(18, 6),
    adjust_value   NUMERIC(18, 6),
    status         VARCHAR(16)  NOT NULL,
    modified_at    TIMESTAMP,
    created_at     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (production_unit, param_code, modified_at)
);

-- ========== 事实 / 明细 ==========

CREATE TABLE fact_batch (
    id              BIGSERIAL PRIMARY KEY,
    batch_no        VARCHAR(128) NOT NULL,
    process_id      SMALLINT     NOT NULL REFERENCES dim_process(id),
    brand_code      VARCHAR(32),
    source_file     VARCHAR(255),
    start_time      TIMESTAMP,
    end_time        TIMESTAMP,
    sample_count    INT          NOT NULL DEFAULT 0,
    steady_count    INT          NOT NULL DEFAULT 0,
    nonsteady_count INT          NOT NULL DEFAULT 0,
    missing_count   INT          NOT NULL DEFAULT 0,
    created_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (process_id, batch_no)
);

CREATE TABLE fact_sensor_value (
    id            BIGSERIAL PRIMARY KEY,
    batch_no      VARCHAR(128) NOT NULL,
    process_id    SMALLINT     NOT NULL,
    metric_id     BIGINT       REFERENCES dim_metric(id),
    metric_name   VARCHAR(255) NOT NULL,
    process_time  TIMESTAMP    NOT NULL,
    metric_value  NUMERIC(18, 6),
    validity_flag VARCHAR(16),
    source_file   VARCHAR(255),
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE fact_finished_moisture (
    id          BIGSERIAL PRIMARY KEY,
    brand_code  VARCHAR(32),
    batch_no    VARCHAR(128) NOT NULL,
    moisture    NUMERIC(18, 6),
    row_no      INT,
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (brand_code, batch_no)
);

CREATE TABLE fact_env_humidity (
    id          BIGSERIAL PRIMARY KEY,
    room_name   VARCHAR(64)  NOT NULL,
    collect_time TIMESTAMP   NOT NULL,
    avg_temp    NUMERIC(18, 6),
    avg_humidity NUMERIC(18, 6),
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE fact_batch_link (
    id              BIGSERIAL PRIMARY KEY,
    batch_no        VARCHAR(128) NOT NULL,
    process_id      SMALLINT     NOT NULL REFERENCES dim_process(id),
    matched_finished BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (batch_no, process_id)
);

-- ========== 聚合表（概览/对比/链路分析主查询，明细仅存稳态段） ==========

-- 批次 × 测点：稳态段统计量
CREATE TABLE agg_batch_metric (
    id            BIGSERIAL PRIMARY KEY,
    batch_no      VARCHAR(128) NOT NULL,
    process_id    SMALLINT     NOT NULL,
    metric_id     BIGINT       REFERENCES dim_metric(id),
    metric_name   VARCHAR(255) NOT NULL,
    brand_code    VARCHAR(32),
    year_month    VARCHAR(7),
    season        VARCHAR(4),
    steady_count  INT          NOT NULL DEFAULT 0,
    steady_min    NUMERIC(18, 6),
    steady_mean   NUMERIC(18, 6),
    steady_max    NUMERIC(18, 6),
    steady_std    NUMERIC(18, 6),
    missing_count INT          NOT NULL DEFAULT 0,
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (batch_no, metric_name)
);

-- 成品水分：牌号 × 月份分布
CREATE TABLE agg_finished_moisture (
    id                 BIGSERIAL PRIMARY KEY,
    brand_code         VARCHAR(32),
    year_month         VARCHAR(7),
    season             VARCHAR(4),
    batch_count        INT          NOT NULL DEFAULT 0,
    moisture_min       NUMERIC(18, 6),
    moisture_mean      NUMERIC(18, 6),
    moisture_max       NUMERIC(18, 6),
    moisture_std       NUMERIC(18, 6),
    out_of_spec_count  INT          NOT NULL DEFAULT 0,
    created_at         TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (brand_code, year_month)
);

-- 车间环境：房间 × 日 温湿度聚合
CREATE TABLE agg_env_daily (
    id                 BIGSERIAL PRIMARY KEY,
    room_name          VARCHAR(64) NOT NULL,
    day                DATE         NOT NULL,
    temp_mean          NUMERIC(18, 6),
    temp_min           NUMERIC(18, 6),
    temp_max           NUMERIC(18, 6),
    humidity_mean      NUMERIC(18, 6),
    humidity_min       NUMERIC(18, 6),
    humidity_max       NUMERIC(18, 6),
    sample_count       INT          NOT NULL DEFAULT 0,
    created_at         TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (room_name, day)
);

-- ========== 索引 ==========

CREATE INDEX idx_sensor_batch_metric ON fact_sensor_value (batch_no, metric_name);
CREATE INDEX idx_sensor_process_time  ON fact_sensor_value (process_id, process_time);
CREATE INDEX idx_batch_process       ON fact_batch (process_id, batch_no);
CREATE INDEX idx_finished_batch      ON fact_finished_moisture (batch_no);
CREATE INDEX idx_env_time            ON fact_env_humidity (room_name, collect_time);
CREATE INDEX idx_aggbm_process_metric ON agg_batch_metric (process_id, metric_name);
CREATE INDEX idx_aggbm_brand          ON agg_batch_metric (brand_code);
CREATE INDEX idx_aggbm_season         ON agg_batch_metric (season);
CREATE INDEX idx_aggfm_brand_month    ON agg_finished_moisture (brand_code, year_month);
CREATE INDEX idx_aggenv_room_day      ON agg_env_daily (room_name, day);

-- ========== 工序主数据 ==========

INSERT INTO dim_process (id, process_code, process_name, stage_order, description) VALUES
    (1, 'PROC_LOOSE_REMOIST', '松散回潮', 1, '增湿端：回潮机入口/出口水分、温度、加水量与蒸汽流量'),
    (2, 'PROC_LEAF_FEEDING',  '烟片加料', 2, '水分+料液耦合端：加料前后含水率、料液温度、加糖料/防霉剂比例'),
    (3, 'PROC_CIGAR_FEEDING', '烟丝加香', 3, '加香端：加香后含水率、加香比例与精度'),
    (4, 'PROC_SHEET_DRYING',  '叶丝干燥', 4, '脱水定型端：入口/出口叶丝含水率、风选后含水率、HT 温度与蒸汽');
