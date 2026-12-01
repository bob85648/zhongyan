package com.hubeizhongyan.module.quality.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.quality.service.QualityService;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * 质量指标分析接口。
 */
@RestController
@RequestMapping("/api/quality")
@RequiredArgsConstructor
public class QualityController {

    private final QualityService qualityService;

    @GetMapping("/metric-quality")
    public ApiResponse<Map<String, Object>> metricQuality(
        @RequestParam Long processId,
        @RequestParam String metricName,
        @RequestParam(required = false) String brand,
        @RequestParam(required = false) String season) {
        return ApiResponse.success(qualityService.metricQuality(processId, metricName, brand, season));
    }

    @GetMapping("/brand-ranking")
    public ApiResponse<List<Map<String, Object>>> brandRanking(
        @RequestParam Long processId,
        @RequestParam String metricName,
        @RequestParam(required = false) String season) {
        return ApiResponse.success(qualityService.brandRanking(processId, metricName, season));
    }
}
