package com.hubeizhongyan.module.governance.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.governance.service.GovernanceService;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * 数据治理台账接口。
 */
@RestController
@RequestMapping("/api/governance")
@RequiredArgsConstructor
public class GovernanceController {

    private final GovernanceService governanceService;

    @GetMapping("/overview")
    public ApiResponse<Map<String, Object>> overview() {
        return ApiResponse.success(governanceService.overview());
    }

    @GetMapping("/metric-inventory")
    public ApiResponse<List<Map<String, Object>>> metricInventory() {
        return ApiResponse.success(governanceService.metricInventory());
    }

    @GetMapping("/meters")
    public ApiResponse<List<Map<String, Object>>> meters(@RequestParam(required = false) String status) {
        return ApiResponse.success(governanceService.meters(status));
    }

    @GetMapping("/dirty-batches")
    public ApiResponse<List<Map<String, Object>>> dirtyBatches() {
        return ApiResponse.success(governanceService.dirtyBatches());
    }
}
