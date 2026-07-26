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
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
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

    @GetMapping("/alert-config")
    public ApiResponse<JsonNode> alertConfig() {
        return ApiResponse.success(forecastService.alertConfig());
    }

    @GetMapping("/chain-analysis")
    public ApiResponse<JsonNode> chainAnalysis() {
        return ApiResponse.success(forecastService.chainAnalysis());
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
        return ApiResponse.success("清洗预测完成", forecastService.importRawExcel(file));
    }

    @PostMapping("/import")
    public ApiResponse<ForecastImportResponse> importCsv(@RequestParam("file") MultipartFile file) {
        return ApiResponse.success("预测结果导入成功", forecastService.importCsv(file));
    }
}
