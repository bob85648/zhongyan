package com.hubeizhongyan.module.overview.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.overview.service.OverviewService;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 制丝总览看板接口。
 */
@RestController
@RequestMapping("/api/overview")
@RequiredArgsConstructor
public class OverviewController {

    private final OverviewService overviewService;

    @GetMapping("/summary")
    public ApiResponse<Map<String, Object>> summary() {
        return ApiResponse.success(overviewService.summary());
    }

    @GetMapping("/process-stats")
    public ApiResponse<List<Map<String, Object>>> processStats() {
        return ApiResponse.success(overviewService.processStats());
    }

    @GetMapping("/season-stats")
    public ApiResponse<List<Map<String, Object>>> seasonStats() {
        return ApiResponse.success(overviewService.seasonStats());
    }

    @GetMapping("/env-overview")
    public ApiResponse<List<Map<String, Object>>> envOverview() {
        return ApiResponse.success(overviewService.envOverview());
    }
}
