package com.hubeizhongyan.module.process.service;

import java.util.List;
import java.util.Map;

/**
 * 工序过程分析：批次列表、批次×测点统计、单批次时序趋势、多批次对比。
 */
public interface ProcessService {

    List<Map<String, Object>> listBatches(Long processId, String brand, String season);

    List<Map<String, Object>> batchMetrics(Long processId, String batchNo);

    List<Map<String, Object>> trend(Long processId, String batchNo, String metricName);

    List<Map<String, Object>> comparison(Long processId, String metricName, String brand, String season);
}
