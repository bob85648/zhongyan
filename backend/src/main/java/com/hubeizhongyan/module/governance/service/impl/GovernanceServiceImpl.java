package com.hubeizhongyan.module.governance.service.impl;

import com.hubeizhongyan.module.governance.service.GovernanceService;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

@Service
@RequiredArgsConstructor
public class GovernanceServiceImpl implements GovernanceService {

    private final JdbcTemplate jdbcTemplate;

    @Override
    public Map<String, Object> overview() {
        Map<String, Object> out = new HashMap<>();
        out.put("batch_count", jdbcTemplate.queryForObject("SELECT COUNT(*) FROM fact_batch", Integer.class));
        out.put("metric_total", jdbcTemplate.queryForObject("SELECT COUNT(*) FROM dim_metric", Integer.class));
        out.put("metric_active", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM dim_metric WHERE is_active", Integer.class));
        out.put("metric_inactive", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM dim_metric WHERE NOT is_active", Integer.class));
        out.put("steady_points", jdbcTemplate.queryForObject("SELECT COALESCE(SUM(steady_count), 0) FROM agg_batch_metric", Long.class));
        out.put("batch_with_nonsteady", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM fact_batch WHERE nonsteady_count > 0", Integer.class));
        out.put("missing_points", jdbcTemplate.queryForObject(
            "SELECT COALESCE(SUM(missing_count), 0) FROM fact_batch", Long.class));
        out.put("meter_active", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM dim_moisture_meter WHERE status = '使用中'", Integer.class));
        out.put("meter_disabled", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM dim_moisture_meter WHERE status <> '使用中'", Integer.class));
        out.put("env_rooms", jdbcTemplate.queryForObject(
            "SELECT COUNT(DISTINCT room_name) FROM agg_env_daily", Integer.class));
        out.put("env_days", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM agg_env_daily", Integer.class));
        // 成品对照只统计属于本牌号制丝批次的成品记录，成品表中其他成品牌号不计入。
        out.put("finished_count", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM fact_finished_moisture f WHERE EXISTS ("
                + "SELECT 1 FROM fact_batch b WHERE b.batch_no = f.batch_no)", Integer.class));
        out.put("link_total", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM fact_batch_link", Integer.class));
        out.put("link_matched", jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM fact_batch_link WHERE matched_finished", Integer.class));
        return out;
    }

    @Override
    public List<Map<String, Object>> metricInventory() {
        return jdbcTemplate.queryForList(
            "SELECT m.process_id AS process_id, p.process_name AS process_name, m.metric_name AS metric_name, "
                + "m.category AS category, m.is_active AS is_active, m.caliber_note AS caliber_note, "
                + "COUNT(a.batch_no) AS batch_count, "
                + "ROUND(AVG(a.missing_count)::numeric, 1) AS avg_missing, "
                + "ROUND(AVG(a.steady_count)::numeric, 1) AS avg_steady "
                + "FROM dim_metric m JOIN dim_process p ON p.id = m.process_id "
                + "LEFT JOIN agg_batch_metric a ON a.process_id = m.process_id AND a.metric_name = m.metric_name "
                + "GROUP BY 1, 2, 3, 4, 5, 6 "
                + "ORDER BY m.process_id, m.is_active DESC, m.metric_name");
    }

    @Override
    public List<Map<String, Object>> meters(String status) {
        StringBuilder sql = new StringBuilder(
            "SELECT production_unit AS production_unit, param_code AS param_code, baseline_value AS baseline_value, "
                + "adjust_value AS adjust_value, status, modified_at AS modified_at "
                + "FROM dim_moisture_meter ");
        List<Object> args = new ArrayList<>();
        if (StringUtils.hasText(status)) {
            sql.append("WHERE status = ? ");
            args.add(status);
        }
        sql.append("ORDER BY production_unit, modified_at DESC");
        return jdbcTemplate.queryForList(sql.toString(), args.toArray());
    }

    @Override
    public List<Map<String, Object>> dirtyBatches() {
        // 只列本牌号制丝批次对应的成品记录；成品表中其他成品牌号不纳入台账对照。
        return jdbcTemplate.queryForList(
            "SELECT f.brand_code AS brand_code, f.batch_no AS batch_no, f.moisture AS moisture "
                + "FROM fact_finished_moisture f "
                + "WHERE EXISTS (SELECT 1 FROM fact_batch b WHERE b.batch_no = f.batch_no) "
                + "AND f.batch_no !~ '^[0-9]{5}-[0-9]-[AB]-[0-9]{4}-[0-9]{3}$' "
                + "ORDER BY f.batch_no");
    }
}
