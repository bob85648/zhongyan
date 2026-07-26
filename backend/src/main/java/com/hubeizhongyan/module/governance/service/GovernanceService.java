/*
 * 文件名称：GovernanceService
 * 文件说明：数据治理总览服务接口，面向正式库计算数据资产、完整性与导入任务
 * 健康度指标，供数据治理页展示。
 * 开发者：czd
 */
package com.hubeizhongyan.module.governance.service;

import com.hubeizhongyan.module.governance.dto.GovernanceOverviewResponse;

public interface GovernanceService {

    GovernanceOverviewResponse getOverview();
}
