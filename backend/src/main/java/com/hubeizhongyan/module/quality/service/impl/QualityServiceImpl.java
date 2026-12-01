package com.hubeizhongyan.module.quality.service.impl;

import com.hubeizhongyan.common.spec.MetricSpecRegistry;
import com.hubeizhongyan.common.spec.MetricSpecRegistry.MetricSpec;
import com.hubeizhongyan.module.quality.service.QualityService;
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
public class QualityServiceImpl implements QualityService {

    private final JdbcTemplate jdbcTemplate;

    @Override
    public Map<String, Object> metricQuality(Long processId, String metricName, String brand, String season) {
        MetricSpec spec = MetricSpecRegistry.get(metricName).orElse(null);
        boolean judgeSpec = spec != null && spec.low() != null;

        StringBuilder sql = new StringBuilder(
            "SELECT COUNT(*) AS batch_count, ROUND(AVG(steady_mean)::numeric, 3) AS mean_value, "
                + "ROUND(AVG(steady_std)::numeric, 4) AS avg_std, "
                + "COALESCE(SUM(steady_count), 0) AS steady_count, "
                + "COALESCE(SUM(missing_count), 0) AS missing_count, ");
        sql.append(judgeSpec
            ? "COUNT(*) FILTER (WHERE steady_mean >= ? AND steady_mean <= ?) AS in_spec_count "
            : "NULL AS in_spec_count ");
        sql.append("FROM agg_batch_metric WHERE process_id = ? AND metric_name = ? ");

        List<Object> args = new ArrayList<>();
        if (judgeSpec) {
            args.add(spec.low());
            args.add(spec.high());
        }
        args.add(processId);
        args.add(metricName);
        if (StringUtils.hasText(brand)) {
            sql.append("AND brand_code = ? ");
            args.add(brand);
        }
        if (StringUtils.hasText(season)) {
            sql.append("AND season = ? ");
            args.add(season);
        }
        Map<String, Object> row = jdbcTemplate.queryForMap(sql.toString(), args.toArray());

        long batchCount = ((Number) row.get("batch_count")).longValue();
        long missing = ((Number) row.get("missing_count")).longValue();
        long steady = ((Number) row.get("steady_count")).longValue();
        row.put("missing_rate", steady + missing == 0 ? null : (double) missing / (steady + missing));
        if (judgeSpec) {
            long inSpec = ((Number) row.get("in_spec_count")).longValue();
            row.put("in_spec_rate", batchCount == 0 ? null : (double) inSpec / batchCount);
            row.put("spec_note", spec.note());
        } else {
            row.put("in_spec_count", null);
            row.put("in_spec_rate", null);
            row.put("spec_note", "标准未单列公差，不判定达标");
        }
        return row;
    }

    @Override
    public List<Map<String, Object>> brandRanking(Long processId, String metricName, String season) {
        MetricSpec spec = MetricSpecRegistry.get(metricName).orElse(null);
        boolean judgeSpec = spec != null && spec.low() != null;

        StringBuilder sql = new StringBuilder(
            "SELECT brand_code AS brand_code, COUNT(*) AS batch_count, "
                + "ROUND(AVG(steady_mean)::numeric, 3) AS mean_value, "
                + "ROUND(AVG(steady_std)::numeric, 4) AS avg_std, ");
        sql.append(judgeSpec
            ? "COUNT(*) FILTER (WHERE steady_mean >= ? AND steady_mean <= ?) AS in_spec_count "
            : "NULL AS in_spec_count ");
        sql.append("FROM agg_batch_metric WHERE process_id = ? AND metric_name = ? ");
        List<Object> args = new ArrayList<>();
        if (judgeSpec) {
            args.add(spec.low());
            args.add(spec.high());
        }
        args.add(processId);
        args.add(metricName);
        if (StringUtils.hasText(season)) {
            sql.append("AND season = ? ");
            args.add(season);
        }
        sql.append("GROUP BY brand_code ORDER BY mean_value");
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(sql.toString(), args.toArray());
        rows.forEach(row -> {
            long batchCount = ((Number) row.get("batch_count")).longValue();
            if (judgeSpec) {
                long inSpec = ((Number) row.get("in_spec_count")).longValue();
                row.put("in_spec_rate", batchCount == 0 ? null : (double) inSpec / batchCount);
            }
        });
        return rows;
    }
}
