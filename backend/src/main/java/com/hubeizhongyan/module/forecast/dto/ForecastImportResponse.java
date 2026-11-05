/*
 * 文件名称：ForecastImportResponse
 * 文件说明：预测结果导入响应对象，反馈本次 CSV 导入的新增行数与被替换的历史行数。
 * 主要职责：
 * 1. 承载导入统计信息。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.dto;

import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class ForecastImportResponse {

    private int importedRows;
    private int replacedRows;
}
