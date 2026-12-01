package com.hubeizhongyan.module.linkage.service.impl;

import com.hubeizhongyan.module.linkage.service.LinkageService;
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
public class LinkageServiceImpl implements LinkageService {

    private static final Map<Integer, String> PROCESS_KEY_METRIC = Map.of(
        1, "A松散回潮回潮机出口含水率",
        2, "A叶片加料出口烟叶含水率",
        3, "A叶丝加香加香后含水率",
        4, "A叶丝风选柔性风选后物料含水率");

    private final JdbcTemplate jdbcTemplate;

    @Override
    public List<Map<String, Object>> listLinkedBatches(String brand) {
        StringBuilder sql = new StringBuilder(
            "SELECT l.batch_no AS batch_no, MAX(b.brand_code) AS brand_code, "
                + "MAX(CASE WHEN l.matched_finished THEN 1 ELSE 0 END) AS matched_finished, "
                + "MAX(f.moisture) AS finished_moisture "
                + "FROM fact_batch_link l "
                + "JOIN fact_batch b ON b.batch_no = l.batch_no AND b.process_id = l.process_id "
                + "LEFT JOIN fact_finished_moisture f ON f.batch_no = l.batch_no "
                + "AND EXISTS (SELECT 1 FROM fact_batch b2 WHERE b2.batch_no = f.batch_no) ");
        List<Object> args = new ArrayList<>();
        if (StringUtils.hasText(brand)) {
            sql.append("WHERE b.brand_code = ? ");
            args.add(brand);
        }
        sql.append("GROUP BY l.batch_no ORDER BY matched_finished DESC, l.batch_no");
        return jdbcTemplate.queryForList(sql.toString(), args.toArray());
    }

    @Override
    public Map<String, Object> trace(String batchNo) {
        String metrics = String.join("','", PROCESS_KEY_METRIC.values());
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
            "SELECT a.process_id AS process_id, p.process_name AS process_name, a.metric_name AS metric_name, "
                + "a.steady_mean AS steady_mean, a.steady_min AS steady_min, a.steady_max AS steady_max, "
                + "a.steady_std AS steady_std, a.steady_count AS steady_count "
                + "FROM agg_batch_metric a JOIN dim_process p ON p.id = a.process_id "
                + "WHERE a.batch_no = ? AND a.metric_name IN ('" + metrics + "') ", batchNo);
        Map<Integer, Map<String, Object>> byProcess = new HashMap<>();
        for (Map<String, Object> row : rows) {
            byProcess.put(((Number) row.get("process_id")).intValue(), row);
        }

        List<Map<String, Object>> processes = jdbcTemplate.queryForList(
            "SELECT id, process_name FROM dim_process ORDER BY stage_order");
        List<Map<String, Object>> chain = new ArrayList<>();
        for (Map<String, Object> p : processes) {
            Integer pid = ((Number) p.get("id")).intValue();
            Map<String, Object> hit = byProcess.get(pid);
            Map<String, Object> node = new HashMap<>();
            node.put("process_id", pid);
            node.put("process_name", p.get("process_name"));
            node.put("metric_name", PROCESS_KEY_METRIC.get(pid));
            if (hit != null) {
                node.put("steady_mean", hit.get("steady_mean"));
                node.put("steady_min", hit.get("steady_min"));
                node.put("steady_max", hit.get("steady_max"));
                node.put("steady_std", hit.get("steady_std"));
                node.put("steady_count", hit.get("steady_count"));
            } else {
                node.put("steady_mean", null);
                node.put("steady_min", null);
                node.put("steady_max", null);
                node.put("steady_std", null);
                node.put("steady_count", 0);
            }
            chain.add(node);
        }

        List<Map<String, Object>> finished = jdbcTemplate.queryForList(
            "SELECT f.brand_code, f.moisture FROM fact_finished_moisture f "
                + "WHERE f.batch_no = ? AND EXISTS (SELECT 1 FROM fact_batch b WHERE b.batch_no = f.batch_no) LIMIT 1",
            batchNo);
        Map<String, Object> out = new HashMap<>();
        out.put("batch_no", batchNo);
        out.put("chain", chain);
        out.put("finished", finished.isEmpty() ? null : finished.get(0));
        return out;
    }
}
