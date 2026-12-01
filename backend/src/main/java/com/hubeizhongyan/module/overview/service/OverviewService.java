package com.hubeizhongyan.module.overview.service;

import java.util.List;
import java.util.Map;

/**
 * 制丝总览看板：全链路规模、工序关键指标、季节分层、环境概览。
 */
public interface OverviewService {

    Map<String, Object> summary();

    List<Map<String, Object>> processStats();

    List<Map<String, Object>> seasonStats();

    List<Map<String, Object>> envOverview();
}
