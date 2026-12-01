package com.hubeizhongyan.module.governance.service;

import java.util.List;
import java.util.Map;

/**
 * 数据治理台账：文件/测点清单、稳态与缺失占比、修正值台账、环境覆盖、脏批次号标记。
 */
public interface GovernanceService {

    Map<String, Object> overview();

    List<Map<String, Object>> metricInventory();

    List<Map<String, Object>> meters(String status);

    List<Map<String, Object>> dirtyBatches();
}
