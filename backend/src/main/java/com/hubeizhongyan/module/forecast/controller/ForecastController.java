/*
 * 文件名称：ForecastController
 * 文件说明：预测结果接口控制器，提供预测序列筛选项、序列数据点查询与 Python 侧
 * 预测结果 CSV 导入三个接口，打通时序模型输出到前端展示页面的链路。
 * 主要职责：
 * 1. GET /api/forecast/options：可展示序列筛选项。
 * 2. GET /api/forecast/points：指定序列的预测数据点。
 * 3. POST /api/forecast/import：导入预测结果 CSV。
 * 开发者：czd
 */
package com.hubeizhongyan.module.forecast.controller;

import com.fasterxml.jackson.databind.JsonNode;
import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastImportResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastOptionResponse;
import com.hubeizhongyan.module.forecast.dto.ForecastPointResponse;
import com.hubeizhongyan.module.forecast.dto.RawImportResponse;
import com.hubeizhongyan.module.forecast.service.ForecastService;
import com.hubeizhongyan.module.imports.dto.UploadImportResponse;
import com.hubeizhongyan.module.imports.service.ImportDemoService;
import com.hubeizhongyan.common.exception.BusinessException;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/forecast")
@RequiredArgsConstructor
public class ForecastController {

    private final ForecastService forecastService;
    private final ImportDemoService importDemoService;

    @GetMapping("/options")
    public ApiResponse<List<ForecastOptionResponse>> options() {
        return ApiResponse.success(forecastService.listOptions());
    }

    @GetMapping("/points")
    public ApiResponse<List<ForecastPointResponse>> points(
        @RequestParam String processKey,
        @RequestParam String batchNo,
        @RequestParam int horizonSeconds) {
        return ApiResponse.success(
            forecastService.listPoints(processKey, batchNo, horizonSeconds));
    }

    @GetMapping("/train-status")
    public ApiResponse<JsonNode> trainStatus() {
        return ApiResponse.success(forecastService.trainStatus());
    }

    @GetMapping("/models")
    public ApiResponse<JsonNode> models() {
        return ApiResponse.success(forecastService.models());
    }

    @GetMapping("/training-capabilities")
    public ApiResponse<JsonNode> trainingCapabilities() {
        return ApiResponse.success(forecastService.trainingCapabilities());
    }

    @PostMapping("/experiments")
    public ApiResponse<JsonNode> createExperiment(@RequestBody JsonNode payload) {
        return ApiResponse.success("实验已创建", forecastService.createExperiment(payload));
    }

    @GetMapping("/experiments")
    public ApiResponse<JsonNode> experiments() {
        return ApiResponse.success(forecastService.experiments());
    }

    @GetMapping("/experiments/{experimentId}")
    public ApiResponse<JsonNode> experiment(@PathVariable String experimentId) {
        return ApiResponse.success(forecastService.experiment(experimentId));
    }

    @PostMapping("/experiments/{experimentId}/cancel")
    public ApiResponse<JsonNode> cancelExperiment(@PathVariable String experimentId) {
        return ApiResponse.success("已请求取消", forecastService.cancelExperiment(experimentId));
    }

    @PostMapping("/experiments/{experimentId}/publish")
    public ApiResponse<JsonNode> publishExperiment(@PathVariable String experimentId) {
        return ApiResponse.success("发布验证已启动", forecastService.publishExperiment(experimentId));
    }

    @GetMapping("/experiments/{experimentId}/report")
    public ResponseEntity<byte[]> downloadExperimentReport(
        @PathVariable String experimentId,
        @RequestParam(defaultValue = "json") String format) {
        byte[] content = forecastService.downloadExperimentReport(experimentId, format);
        MediaType type = "csv".equalsIgnoreCase(format)
            ? MediaType.parseMediaType("text/csv;charset=UTF-8") : MediaType.APPLICATION_JSON;
        return ResponseEntity.ok()
            .header(HttpHeaders.CONTENT_DISPOSITION,
                "attachment; filename=\"" + experimentId + "." + format + "\"")
            .contentType(type)
            .body(content);
    }

    @PostMapping("/models/preview")
    public ApiResponse<JsonNode> previewModel(@RequestBody JsonNode payload) {
        return ApiResponse.success(forecastService.previewModel(payload));
    }

    @GetMapping("/models/download")
    public ResponseEntity<byte[]> downloadModel(
        @RequestParam String processKey,
        @RequestParam int horizonSeconds,
        @RequestParam String version) {
        byte[] content = forecastService.downloadModel(processKey, horizonSeconds, version);
        String filename = processKey + "_" + horizonSeconds + "s_" + version + ".zip";
        return ResponseEntity.ok()
            .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"" + filename + "\"")
            .contentType(MediaType.parseMediaType("application/zip"))
            .body(content);
    }

    @GetMapping("/alert-config")
    public ApiResponse<JsonNode> alertConfig() {
        return ApiResponse.success(forecastService.alertConfig());
    }

    @GetMapping("/chain-analysis")
    public ApiResponse<JsonNode> chainAnalysis() {
        return ApiResponse.success(forecastService.chainAnalysis());
    }

    @GetMapping("/chain-whatif")
    public ApiResponse<JsonNode> chainWhatIf(
        @RequestParam String fromKey,
        @RequestParam double delta) {
        return ApiResponse.success(forecastService.chainWhatIf(fromKey, delta));
    }

    @PostMapping("/predict-latest")
    public ApiResponse<JsonNode> predictLatest(@RequestBody JsonNode payload) {
        return ApiResponse.success(forecastService.predictLatest(payload));
    }

    @PostMapping("/train")
    public ApiResponse<JsonNode> train(@RequestParam String processKey) {
        return ApiResponse.success("训练完成", forecastService.train(processKey));
    }

    @PostMapping("/upload-raw")
    public ApiResponse<RawImportResponse> uploadRaw(@RequestParam("file") MultipartFile file) {
        // 与导入任务页共用统一导入枢纽：一次上传同时进入分析库与模型训练数据区
        UploadImportResponse unified = importDemoService.upload(null, file);
        RawImportResponse forecast = unified.getForecast();
        if (forecast == null) {
            throw new BusinessException(unified.getMlMessage() == null
                ? "清洗预测未完成" : unified.getMlMessage());
        }
        forecast.setLibraryMessage(String.format("分析库同步：%s（任务 #%d）",
            unified.getStatus(), unified.getTaskId()));
        return ApiResponse.success("清洗预测完成", forecast);
    }

    @PostMapping("/import")
    public ApiResponse<ForecastImportResponse> importCsv(@RequestParam("file") MultipartFile file) {
        return ApiResponse.success("预测结果导入成功", forecastService.importCsv(file));
    }
}
