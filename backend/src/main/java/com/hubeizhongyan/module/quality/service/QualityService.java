package com.hubeizhongyan.module.quality.service;

import java.util.List;
import java.util.Map;

/**
 * 质量指标分析：按牌号/季节/批次的均值、波动、缺失率、达标率。
 */
public interface QualityService {

    Map<String, Object> metricQuality(Long processId, String metricName, String brand, String season);

    List<Map<String, Object>> brandRanking(Long processId, String metricName, String season);
}
