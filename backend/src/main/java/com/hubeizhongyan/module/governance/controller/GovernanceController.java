/*
 * 文件名称：GovernanceController
 * 文件说明：数据治理总览接口控制器，提供基于正式库实时计算的治理指标。
 * 主要职责：
 * 1. GET /api/governance/overview：数据资产、完整性与导入健康度总览。
 * 开发者：czd
 */
package com.hubeizhongyan.module.governance.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.governance.dto.GovernanceOverviewResponse;
import com.hubeizhongyan.module.governance.service.GovernanceService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/governance")
@RequiredArgsConstructor
public class GovernanceController {

    private final GovernanceService governanceService;

    @GetMapping("/overview")
    public ApiResponse<GovernanceOverviewResponse> overview() {
        return ApiResponse.success(governanceService.getOverview());
    }
}
