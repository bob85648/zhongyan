/*
 * 文件名称：GovernanceOverviewResponse
 * 文件说明：数据治理总览响应对象。全部指标由正式库实时计算，无任何演示占位：
 * 资产/批次/数据点计数来自 dim_process_metric、ads_batch_metric_stat 与
 * fact_process_metric_value；完整性得分 = 100 × (1 − 缺失率) × (1 − 统计异常率)，
 * 异常口径与质量分析一致（|值 − 批次均值| > 3σ）。
 * 开发者：czd
 */
package com.hubeizhongyan.module.governance.dto;

import java.util.List;
import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class GovernanceOverviewResponse {

    private long processCount;
    private long metricCount;
    private long batchCount;
    private long dataPointCount;

    private long importTaskTotal;
    private long importTaskSuccess;
    private long importTaskFailed;

    private Double overallMissingRate;
    private Double overallStatOutlierRate;
    private Double overallScore;

    private List<ProcessGovernanceRow> processRows;
    private List<RecentImportTask> recentTasks;

    @Data
    @Builder
    public static class ProcessGovernanceRow {
        private long processId;
        private String processName;
        private long metricCount;
        private long batchCount;
        private long dataPointCount;
        private Double missingRate;
        private Double statOutlierRate;
        private Double score;
    }

    @Data
    @Builder
    public static class RecentImportTask {
        private long taskId;
        private String processName;
        private String fileName;
        private String status;
        private int totalRows;
        private int successRows;
        private int failedRows;
        private String createdAt;
    }
}
