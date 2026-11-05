/*
 * 文件名称：ForecastPointResponse
 * 文件说明：预测数据点响应对象，承载单个被预测时刻的模型预测值与同时刻实测值，
 * 供前端绘制实际 vs 预测对比曲线。
 * 主要职责：
 * 1. 承载被预测时刻。
 * 2. 承载预测值与实测值。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.dto;

import java.math.BigDecimal;
import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class ForecastPointResponse {

    private String forecastTime;
    private BigDecimal predictedValue;
    private BigDecimal actualValue;
}
