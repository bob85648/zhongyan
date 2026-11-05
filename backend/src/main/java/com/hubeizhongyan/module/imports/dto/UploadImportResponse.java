package com.hubeizhongyan.module.imports.dto;

import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class UploadImportResponse {

    private Long taskId;
    private String processName;
    private String generatedBatchCode;
    private String status;
    private String message;
    /** 清洗预测（模型训练数据区+预测序列）同步结果说明；null 表示未执行 */
    private String mlMessage;
    /** 清洗预测成功时的完整结果，供预测分析页复用同一入口 */
    private com.hubeizhongyan.module.forecast.dto.RawImportResponse forecast;
}
