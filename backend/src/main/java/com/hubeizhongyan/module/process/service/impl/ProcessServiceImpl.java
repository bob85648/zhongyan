package com.hubeizhongyan.module.process.service.impl;

import com.hubeizhongyan.common.spec.MetricSpecRegistry;
import com.hubeizhongyan.module.process.service.ProcessService;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

@Service
@RequiredArgsConstructor
public class ProcessServiceImpl implements ProcessService {

    private final JdbcTemplate jdbcTemplate;

    @Override
    public List<Map<String, Object>> listBatches(Long processId, String brand, String season) {
        StringBuilder sql = new StringBuilder(
            "SELECT b.batch_no AS batch_no, b.brand_code AS brand_code, b.start_time AS start_time, "
                + "b.end_time AS end_time, b.sample_count AS sample_count, b.steady_count AS steady_count, "
                + "b.nonsteady_count AS nonsteady_count, b.missing_count AS missing_count, "
                + "l.matched_finished AS matched_finished "
                + "FROM fact_batch b "
                + "LEFT JOIN fact_batch_link l ON l.batch_no = b.batch_no AND l.process_id = b.process_id "
                + "WHERE 1=1 ");
        List<Object> args = new ArrayList<>();
        if (processId != null) {
            sql.append("AND b.process_id = ? ");
            args.add(processId);
        }
        if (StringUtils.hasText(brand)) {
            sql.append("AND b.brand_code = ? ");
            args.add(brand);
        }
        if (StringUtils.hasText(season)) {
            sql.append("AND b.batch_no IN (SELECT batch_no FROM agg_batch_metric WHERE season = ?) ");
            args.add(season);
        }
        sql.append("ORDER BY b.start_time DESC");
        return jdbcTemplate.queryForList(sql.toString(), args.toArray());
    }

    @Override
    public List<Map<String, Object>> batchMetrics(Long processId, String batchNo) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
            "SELECT a.metric_name AS metric_name, m.category AS category, a.steady_count AS steady_count, "
                + "a.steady_min AS steady_min, a.steady_mean AS steady_mean, a.steady_max AS steady_max, "
                + "a.steady_std AS steady_std, a.missing_count AS missing_count "
                + "FROM agg_batch_metric a "
                + "LEFT JOIN dim_metric m ON m.process_id = a.process_id AND m.metric_name = a.metric_name "
                + "WHERE a.process_id = ? AND a.batch_no = ? ORDER BY m.category, a.metric_name",
            processId, batchNo);
        rows.forEach(row -> MetricSpecRegistry.get((String) row.get("metric_name")).ifPresent(spec -> {
            row.put("spec_low", spec.low());
            row.put("spec_high", spec.high());
            row.put("spec_note", spec.note());
            if (spec.low() != null && row.get("steady_mean") != null) {
                row.put("in_spec", spec.inSpec(new BigDecimal(row.get("steady_mean").toString())));
            }
        }));
        return rows;
    }

    @Override
    public List<Map<String, Object>> trend(Long processId, String batchNo, String metricName) {
        return jdbcTemplate.queryForList(
            "SELECT process_time AS time, metric_value AS value "
                + "FROM fact_sensor_value "
                + "WHERE process_id = ? AND batch_no = ? AND metric_name = ? ORDER BY process_time",
            processId, batchNo, metricName);
    }

    @Override
    public List<Map<String, Object>> comparison(Long processId, String metricName, String brand, String season) {
        StringBuilder sql = new StringBuilder(
            "SELECT a.batch_no AS batch_no, a.brand_code AS brand_code, a.year_month AS year_month, "
                + "a.season, a.steady_count AS steady_count, a.steady_mean AS steady_mean, "
                + "a.steady_std AS steady_std, a.steady_min AS steady_min, a.steady_max AS steady_max "
                + "FROM agg_batch_metric a WHERE a.process_id = ? AND a.metric_name = ? ");
        List<Object> args = new ArrayList<>();
        args.add(processId);
        args.add(metricName);
        if (StringUtils.hasText(brand)) {
            sql.append("AND a.brand_code = ? ");
            args.add(brand);
        }
        if (StringUtils.hasText(season)) {
            sql.append("AND a.season = ? ");
            args.add(season);
        }
        sql.append("ORDER BY a.steady_mean");
        return jdbcTemplate.queryForList(sql.toString(), args.toArray());
    }
}
