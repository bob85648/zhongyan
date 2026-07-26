/*
 * 文件名称：GovernanceServiceImpl
 * 文件说明：数据治理总览服务实现。全部指标实时来自正式库：
 * 1. 资产盘点：process_info / dim_process_metric / ads_batch_metric_stat /
 *    fact_process_metric_value 的计数。
 * 2. 完整性：各工序缺失率与统计异常率（|值-批次均值|>3σ，口径与质量分析一致），
 *    完整性得分 = 100 × (1-缺失率) × (1-异常率)。
 * 3. 导入健康度：import_task 成败计数与最近任务明细。
 * 开发者：czd
 */
package com.hubeizhongyan.module.governance.service.impl;

import com.hubeizhongyan.module.governance.dto.GovernanceOverviewResponse;
import com.hubeizhongyan.module.governance.dto.GovernanceOverviewResponse.ProcessGovernanceRow;
import com.hubeizhongyan.module.governance.dto.GovernanceOverviewResponse.RecentImportTask;
import com.hubeizhongyan.module.governance.service.GovernanceService;
import java.sql.Timestamp;
import java.time.format.DateTimeFormatter;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class GovernanceServiceImpl implements GovernanceService {

    private static final DateTimeFormatter TIME_FORMATTER =
        DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    private final JdbcTemplate jdbcTemplate;

    @Override
    public GovernanceOverviewResponse getOverview() {
        long processCount = count("SELECT COUNT(*) FROM process_info");
        long metricCount = count("SELECT COUNT(*) FROM dim_process_metric");
        long batchCount = count(
            "SELECT COUNT(*) FROM (SELECT DISTINCT process_id, batch_no FROM ads_batch_metric_stat) t");
        long dataPointCount = count("SELECT COUNT(*) FROM fact_process_metric_value");

        Map<String, Long> taskCounts = new HashMap<>();
        jdbcTemplate.query(
            "SELECT status, COUNT(*) AS cnt FROM import_task GROUP BY status",
            rs -> {
                taskCounts.put(rs.getString("status"), rs.getLong("cnt"));
            });
        long taskSuccess = taskCounts.getOrDefault("成功", 0L)
            + taskCounts.getOrDefault("部分成功", 0L);
        long taskFailed = taskCounts.getOrDefault("失败", 0L);
        long taskTotal = taskCounts.values().stream().mapToLong(Long::longValue).sum();

        // 各工序缺失率/异常率：口径与质量分析 METRIC_RATE_SUBQUERY 一致（3σ）
        Map<Long, double[]> rateByProcess = new HashMap<>();
        jdbcTemplate.query(
            """
            SELECT f.process_id,
                   COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE f.metric_value IS NULL) AS missing,
                   COUNT(*) FILTER (
                       WHERE f.metric_value IS NOT NULL
                         AND ABS(f.metric_value - a.avg_value) > 3 * NULLIF(a.stddev_value, 0)
                   ) AS outliers
            FROM fact_process_metric_value f
            JOIN ads_batch_metric_stat a
              ON a.process_id = f.process_id
             AND a.batch_no = f.batch_no
             AND a.metric_code = f.metric_code
            GROUP BY f.process_id
            """,
            rs -> {
                long total = rs.getLong("total");
                if (total > 0) {
                    rateByProcess.put(rs.getLong("process_id"), new double[] {
                        rs.getLong("missing") / (double) total,
                        rs.getLong("outliers") / (double) total,
                        total,
                    });
                }
            });

        List<ProcessGovernanceRow> rows = jdbcTemplate.query(
            """
            SELECT p.id,
                   p.process_name,
                   (SELECT COUNT(*) FROM dim_process_metric d WHERE d.process_id = p.id) AS metric_count,
                   (SELECT COUNT(DISTINCT s.batch_no) FROM ads_batch_metric_stat s WHERE s.process_id = p.id) AS batch_count,
                   (SELECT COUNT(*) FROM fact_process_metric_value f WHERE f.process_id = p.id) AS point_count
            FROM process_info p
            ORDER BY p.id
            """,
            (rs, rowNum) -> {
                long processId = rs.getLong("id");
                double[] rates = rateByProcess.get(processId);
                Double missingRate = rates == null ? null : round4(rates[0]);
                Double outlierRate = rates == null ? null : round4(rates[1]);
                return ProcessGovernanceRow.builder()
                    .processId(processId)
                    .processName(rs.getString("process_name"))
                    .metricCount(rs.getLong("metric_count"))
                    .batchCount(rs.getLong("batch_count"))
                    .dataPointCount(rs.getLong("point_count"))
                    .missingRate(missingRate)
                    .statOutlierRate(outlierRate)
                    .score(score(missingRate, outlierRate))
                    .build();
            });

        // 全库比率按数据点加权汇总
        double totalPoints = rateByProcess.values().stream().mapToDouble(r -> r[2]).sum();
        Double overallMissing = null;
        Double overallOutlier = null;
        if (totalPoints > 0) {
            overallMissing = round4(rateByProcess.values().stream()
                .mapToDouble(r -> r[0] * r[2]).sum() / totalPoints);
            overallOutlier = round4(rateByProcess.values().stream()
                .mapToDouble(r -> r[1] * r[2]).sum() / totalPoints);
        }

        List<RecentImportTask> recentTasks = jdbcTemplate.query(
            """
            SELECT t.id, t.process_name, u.file_name, t.status,
                   t.total_rows, t.success_rows, t.failed_rows, t.created_at
            FROM import_task t
            LEFT JOIN uploaded_file u ON u.id = t.file_id
            ORDER BY t.created_at DESC, t.id DESC
            LIMIT 5
            """,
            (rs, rowNum) -> RecentImportTask.builder()
                .taskId(rs.getLong("id"))
                .processName(rs.getString("process_name"))
                .fileName(rs.getString("file_name"))
                .status(rs.getString("status"))
                .totalRows(rs.getInt("total_rows"))
                .successRows(rs.getInt("success_rows"))
                .failedRows(rs.getInt("failed_rows"))
                .createdAt(formatTimestamp(rs.getTimestamp("created_at")))
                .build());

        return GovernanceOverviewResponse.builder()
            .processCount(processCount)
            .metricCount(metricCount)
            .batchCount(batchCount)
            .dataPointCount(dataPointCount)
            .importTaskTotal(taskTotal)
            .importTaskSuccess(taskSuccess)
            .importTaskFailed(taskFailed)
            .overallMissingRate(overallMissing)
            .overallStatOutlierRate(overallOutlier)
            .overallScore(score(overallMissing, overallOutlier))
            .processRows(rows)
            .recentTasks(recentTasks)
            .build();
    }

    private long count(String sql) {
        Long value = jdbcTemplate.queryForObject(sql, Long.class);
        return value == null ? 0L : value;
    }

    private static Double round4(double value) {
        return Math.round(value * 10000.0) / 10000.0;
    }

    /** 完整性得分 = 100 × (1-缺失率) × (1-异常率)；无数据时返回 null 而非编造分数 */
    private static Double score(Double missingRate, Double outlierRate) {
        if (missingRate == null || outlierRate == null) {
            return null;
        }
        return Math.round(100.0 * (1 - missingRate) * (1 - outlierRate) * 10.0) / 10.0;
    }

    private static String formatTimestamp(Timestamp timestamp) {
        return timestamp == null ? null : timestamp.toLocalDateTime().format(TIME_FORMATTER);
    }
}
