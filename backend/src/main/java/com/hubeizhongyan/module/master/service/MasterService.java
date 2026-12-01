package com.hubeizhongyan.module.master.service;

import java.util.List;
import java.util.Map;

/**
 * 基础数据字典：工序、牌号、测点、水分仪修正值台账主数据查询。
 */
public interface MasterService {

    List<Map<String, Object>> listProcesses();

    List<Map<String, Object>> listBrands();

    List<Map<String, Object>> listMetrics(Long processId);

    List<Map<String, Object>> listMeters(String status);
}
