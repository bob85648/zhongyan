/*
 * 文件名称：RawImportResponse
 * 文件说明：原始批次 Excel 一键导入响应对象，汇总 Python 清洗预测服务返回的
 * 清洗统计与模型指标，以及本次入库的预测数据点数量。
 * 主要职责：
 * 1. 承载工序与批次识别结果。
 * 2. 承载清洗统计、模型指标与入库统计。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.dto;

import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class RawImportResponse {

    private String processName;
    private String batchNo;
    private int totalRows;
    private int normalRows;
    private int headRows;
    private int tailRows;
    private int outOfRangeRows;
    private double maePersistence;
    private double maeModel;
    private double skill;
    private int importedPoints;
    /** 分析库（批次/质量/概览页数据）同步结果说明，由统一导入入口填充 */
    private String libraryMessage;
}
