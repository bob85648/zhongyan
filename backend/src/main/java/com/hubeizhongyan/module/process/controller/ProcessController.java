package com.hubeizhongyan.module.process.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.process.service.ProcessService;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * 工序过程分析接口。
 */
@RestController
@RequestMapping("/api/process")
@RequiredArgsConstructor
public class ProcessController {

    private final ProcessService processService;

    @GetMapping("/batches")
    public ApiResponse<List<Map<String, Object>>> batches(
        @RequestParam(required = false) Long processId,
        @RequestParam(required = false) String brand,
        @RequestParam(required = false) String season) {
        return ApiResponse.success(processService.listBatches(processId, brand, season));
    }

    @GetMapping("/batch-metrics")
    public ApiResponse<List<Map<String, Object>>> batchMetrics(
        @RequestParam Long processId, @RequestParam String batchNo) {
        return ApiResponse.success(processService.batchMetrics(processId, batchNo));
    }

    @GetMapping("/trend")
    public ApiResponse<List<Map<String, Object>>> trend(
        @RequestParam Long processId,
        @RequestParam String batchNo,
        @RequestParam String metricName) {
        return ApiResponse.success(processService.trend(processId, batchNo, metricName));
    }

    @GetMapping("/comparison")
    public ApiResponse<List<Map<String, Object>>> comparison(
        @RequestParam Long processId,
        @RequestParam String metricName,
        @RequestParam(required = false) String brand,
        @RequestParam(required = false) String season) {
        return ApiResponse.success(processService.comparison(processId, metricName, brand, season));
    }
}
