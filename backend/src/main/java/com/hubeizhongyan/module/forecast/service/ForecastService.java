/*
 * 文件名称：ForecastService
 * 文件说明：预测结果服务接口，面向 ads_metric_forecast 预测结果表提供序列查询与
 * Python 侧预测结果 CSV 的导入能力，是时序模型输出接入展示页面的统一入口。
 * 主要职责：
 * 1. 提供可展示预测序列的筛选项查询。
 * 2. 提供指定序列的预测数据点查询。
 * 3. 提供预测结果 CSV 导入（同序列覆盖式更新）。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.service;

import com.hubeizhongyan.module.forecast.dto.ForecastImportResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastOptionResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastPointResponse;
import com.fasterxml.jackson.databind.JsonNode;
import com.hubeizhongyan.module.forecast.dto.RawImportResponse;
import java.util.List;
import org.springframework.web.multipart.MultipartFile;

public interface ForecastService {

    List<ForecastOptionResponse> listOptions();

    List<ForecastPointResponse> listPoints(String processKey, String batchNo, int horizonSeconds);

    ForecastImportResponse importCsv(MultipartFile file);

    RawImportResponse importRawExcel(MultipartFile file);

    JsonNode trainStatus();

    JsonNode models();

    JsonNode trainingCapabilities();

    JsonNode createExperiment(JsonNode payload);

    JsonNode experiments();

    JsonNode experiment(String experimentId);

    JsonNode cancelExperiment(String experimentId);

    JsonNode publishExperiment(String experimentId);

    byte[] downloadExperimentReport(String experimentId, String format);

    JsonNode previewModel(JsonNode payload);

    byte[] downloadModel(String processKey, int horizonSeconds, String version);

    JsonNode train(String processKey);

    JsonNode alertConfig();

    JsonNode chainAnalysis();

    JsonNode chainWhatIf(String fromKey, double delta);

    JsonNode predictLatest(JsonNode payload);
}
