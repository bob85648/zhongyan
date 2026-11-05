/*
 * 文件名称：ForecastOptionResponse
 * 文件说明：预测分析页面可选序列响应对象，描述一条可展示的预测序列（工序 + 批次 +
 * 预测时域 + 算法）及其数据点规模，供前端下拉筛选使用。
 * 主要职责：
 * 1. 承载预测序列的筛选键信息。
 * 2. 承载序列数据点数量。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.dto;

import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class ForecastOptionResponse {

    private String processKey;
    private String processName;
    private String metricName;
    private String batchNo;
    private int horizonSeconds;
    private String algo;
    private String modelVersion;
    private int pointCount;
}
