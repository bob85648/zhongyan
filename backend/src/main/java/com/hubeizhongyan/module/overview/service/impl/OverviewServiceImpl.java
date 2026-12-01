package com.hubeizhongyan.module.overview.service.impl;

import com.hubeizhongyan.common.spec.MetricSpecRegistry;
import com.hubeizhongyan.module.overview.service.OverviewService;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class OverviewServiceImpl implements OverviewService {

    /** 各工序总览采用的关键水分测点（P4 采用风选后物料含水率，口径优先）。 */
    private static final Map<Integer, String> PROCESS_KEY_METRIC = Map.of(
        1, "A松散回潮回潮机出口含水率",
        2, "A叶片加料出口烟叶含水率",
        3, "A叶丝加香加香后含水率",
        4, "A叶丝风选柔性风选后物料含水率");

    private final JdbcTemplate jdbcTemplate;

    @Override
    public Map<String, Object> summary() {
        Map<String, Object> out = new HashMap<>();
        out.put("process_count", jdbcTemplate.queryForObject("SELECT COUNT(*) FROM dim_process", Integer.class));
        out.put("batch_count", jdbcTemplate.queryForObject("SELECT COUNT(*) FROM fact_batch", Integer.class));
        out.put("metric_count", jdbcTemplate.queryForObject("SELECT COUNT(*) FROM dim_metric", Integer.class));
        // 成品对照只统计属于本牌号制丝批次的成品记录，成品表中其他成品牌号不计入。
        out.put("finished_count", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM fact_finished_moisture f WHERE EXISTS ("
                + "SELECT 1 FROM fact_batch b WHERE b.batch_no = f.batch_no)", Integer.class));
        out.put("steady_points", jdbcTemplate.queryForObject("SELECT COALESCE(SUM(steady_count), 0) FROM agg_batch_metric", Long.class));
        out.put("linked_count", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM fact_batch_link WHERE matched_finished", Integer.class));
        out.put("env_count", jdbcTemplate.queryForObject("SELECT COALESCE(SUM(sample_count), 0) FROM agg_env_daily", Long.class));
        return out;
    }

    @Override
    public List<Map<String, Object>> processStats() {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
            "SELECT b.process_id AS process_id, p.process_name AS process_name, "
                + "COUNT(DISTINCT b.batch_no) AS batch_count, "
                + "COALESCE(SUM(b.steady_count), 0) AS steady_points "
                + "FROM fact_batch b JOIN dim_process p ON p.id = b.process_id "
                + "GROUP BY b.process_id, p.process_name ORDER BY b.process_id");
        rows.forEach(row -> {
            int processId = ((Number) row.get("process_id")).intValue();
            String metric = PROCESS_KEY_METRIC.get(processId);
            row.put("key_metric", metric);
            if (metric != null) {
                row.put("metric_stat", keyMetricStat(processId, metric));
            }
        });
        return rows;
    }

    private Map<String, Object> keyMetricStat(int processId, String metricName) {
        var spec = MetricSpecRegistry.get(metricName).orElse(null);
        String sql = "SELECT COUNT(*) AS batch_count, AVG(steady_mean) AS mean_value, "
            + "MIN(steady_min) AS min_value, MAX(steady_max) AS max_value, "
            + (spec != null && spec.low() != null
                ? "COUNT(*) FILTER (WHERE steady_mean >= ? AND steady_mean <= ?) AS in_spec_count "
                : "NULL AS in_spec_count ")
            + "FROM agg_batch_metric WHERE process_id = ? AND metric_name = ?";
        List<Object> args = new ArrayList<>();
        if (spec != null && spec.low() != null) {
            args.add(spec.low());
            args.add(spec.high());
        }
        args.add(processId);
        args.add(metricName);
        Map<String, Object> stat = jdbcTemplate.queryForMap(sql, args.toArray());
        stat.put("spec_note", spec != null ? spec.note() : "标准未单列公差，不判定达标");
        return stat;
    }

    @Override
    public List<Map<String, Object>> seasonStats() {
        String critical = String.join("','", PROCESS_KEY_METRIC.values());
        String sql = "SELECT season, metric_name AS metric_name, COUNT(*) AS batch_count, "
            + "ROUND(AVG(steady_mean)::numeric, 3) AS mean_value "
            + "FROM agg_batch_metric WHERE metric_name IN ('" + critical + "') "
            + "GROUP BY season, metric_name ORDER BY metric_name, season";
        return jdbcTemplate.queryForList(sql);
    }

    @Override
    public List<Map<String, Object>> envOverview() {
        return jdbcTemplate.queryForList(
            "SELECT room_name, COUNT(*) AS day_count, "
                + "ROUND(AVG(temp_mean)::numeric, 2) AS temp_mean, "
                + "ROUND(AVG(humidity_mean)::numeric, 2) AS humidity_mean, "
                + "MAX(day) AS latest_day "
                + "FROM agg_env_daily GROUP BY room_name ORDER BY room_name");
    }
}
