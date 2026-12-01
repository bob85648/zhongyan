package com.hubeizhongyan.module.master.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.master.service.MasterService;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * 基础数据字典接口：工序、牌号、测点、修正值台账。
 */
@RestController
@RequestMapping("/api/master")
@RequiredArgsConstructor
public class MasterController {

    private final MasterService masterService;

    @GetMapping("/processes")
    public ApiResponse<List<Map<String, Object>>> processes() {
        return ApiResponse.success(masterService.listProcesses());
    }

    @GetMapping("/brands")
    public ApiResponse<List<Map<String, Object>>> brands() {
        return ApiResponse.success(masterService.listBrands());
    }

    @GetMapping("/metrics")
    public ApiResponse<List<Map<String, Object>>> metrics(@RequestParam(required = false) Long processId) {
        return ApiResponse.success(masterService.listMetrics(processId));
    }

    @GetMapping("/meters")
    public ApiResponse<List<Map<String, Object>>> meters(@RequestParam(required = false) String status) {
        return ApiResponse.success(masterService.listMeters(status));
    }
}
