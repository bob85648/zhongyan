package com.hubeizhongyan.module.master.service.impl;

import com.hubeizhongyan.common.spec.MetricSpecRegistry;
import com.hubeizhongyan.module.master.service.MasterService;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

@Service
@RequiredArgsConstructor
public class MasterServiceImpl implements MasterService {

    private final JdbcTemplate jdbcTemplate;

    @Override
    public List<Map<String, Object>> listProcesses() {
        return jdbcTemplate.queryForList(
            "SELECT id, process_code, process_name, stage_order, description "
                + "FROM dim_process ORDER BY stage_order");
    }

    @Override
    public List<Map<String, Object>> listBrands() {
        String sql = "SELECT brand_code, SUM(batch_count) AS batch_count FROM ("
            + "  SELECT brand_code, count(*) AS batch_count FROM fact_batch WHERE brand_code IS NOT NULL GROUP BY brand_code "
            + "  UNION ALL "
            + "  SELECT brand_code, count(*) AS batch_count FROM fact_finished_moisture WHERE brand_code IS NOT NULL GROUP BY brand_code"
            + ") t GROUP BY brand_code ORDER BY batch_count DESC";
        return jdbcTemplate.queryForList(sql);
    }

    @Override
    public List<Map<String, Object>> listMetrics(Long processId) {
        StringBuilder sql = new StringBuilder(
            "SELECT m.id, m.process_id, p.process_name, m.metric_code, m.metric_name, "
                + "m.unit, m.category, m.is_active, m.caliber_note "
                + "FROM dim_metric m JOIN dim_process p ON p.id = m.process_id ");
        List<Object> args = new ArrayList<>();
        if (processId != null) {
            sql.append("WHERE m.process_id = ? ");
            args.add(processId);
        }
        sql.append("ORDER BY m.process_id, m.is_active DESC, m.metric_name");
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(sql.toString(), args.toArray());
        rows.forEach(row -> MetricSpecRegistry.get((String) row.get("metric_name"))
            .ifPresent(spec -> {
                row.put("spec_low", spec.low());
                row.put("spec_high", spec.high());
                row.put("spec_note", spec.note());
                row.put("critical", spec.critical());
            }));
        return rows;
    }

    @Override
    public List<Map<String, Object>> listMeters(String status) {
        StringBuilder sql = new StringBuilder(
            "SELECT id, production_unit, param_code, baseline_value, adjust_value, status, modified_at "
                + "FROM dim_moisture_meter ");
        List<Object> args = new ArrayList<>();
        if (StringUtils.hasText(status)) {
            sql.append("WHERE status = ? ");
            args.add(status);
        }
        sql.append("ORDER BY production_unit, modified_at DESC");
        return jdbcTemplate.queryForList(sql.toString(), args.toArray());
    }
}
