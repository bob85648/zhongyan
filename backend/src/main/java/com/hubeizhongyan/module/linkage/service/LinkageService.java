package com.hubeizhongyan.module.linkage.service;

import java.util.List;
import java.util.Map;

/**
 * 水分链路追溯：同批次跨工序水分串联 + 成品水分对照。
 */
public interface LinkageService {

    List<Map<String, Object>> listLinkedBatches(String brand);

    Map<String, Object> trace(String batchNo);
}
