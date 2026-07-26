/*
 * 文件说明：BusinessProcessRegistry
 * 文件业务说明：业务工序注册表，统一维护系统当前支持的生产工序基础信息，为导入、分析、工序管理、
 *          数据类别管理等模块提供一致的工序定义来源，避免业务代码重复硬编码工序常量。
 *          工序集合与 Python 侧 ml/closed_loop/real_data.py 的 PROCESS_SPECS 保持一一对应
 *          （同名同序），targetMetricName 即该工序导出宽表中的目标测点列，用于导入时
 *          按表头自动识别文件所属工序，避免人工选错。
 * 业务职责：
 * 1. 提供系统内置工序列表（应用启动时播种/更新至 process_info 表）。
 * 2. 按工序 ID 查询工序定义。
 * 3. 按导入文件的测点表头自动识别所属工序。
 * 开发者：czd
 */
package com.hubeizhongyan.common.support;

import com.hubeizhongyan.common.exception.BusinessException;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.stereotype.Component;

@Component
public class BusinessProcessRegistry {

    private static final List<BusinessProcessDefinition> DEFINITIONS = List.of(
        new BusinessProcessDefinition(
            1L, "PROC_LOOSENING", "松散回潮", "松散回潮工序历史数据分析",
            "A松散回潮回潮机出口含水率"),
        new BusinessProcessDefinition(
            2L, "PROC_CASING", "叶片加料", "叶片加料工序历史数据分析",
            "A叶片加料出口烟叶含水率"),
        new BusinessProcessDefinition(
            3L, "PROC_DRYING", "叶丝干燥", "叶丝干燥工序历史数据分析",
            "A叶丝干燥出口叶丝含水率"),
        new BusinessProcessDefinition(
            4L, "PROC_FLAVORING", "叶丝加香", "叶丝加香工序历史数据分析",
            "A叶丝加香加香后含水率")
    );

    public List<BusinessProcessDefinition> listAll() {
        return DEFINITIONS;
    }

    public BusinessProcessDefinition getById(Long processId) {
        return DEFINITIONS.stream()
            .filter(definition -> definition.id().equals(processId))
            .findFirst()
            .orElseThrow(() -> new BusinessException("未找到对应的工序定义，请先选择有效工序"));
    }

    /** 按导入文件的测点名集合自动识别工序：命中哪个工序的目标测点列即属于哪个工序。 */
    public Optional<BusinessProcessDefinition> detectByMetricNames(Collection<String> metricNames) {
        return DEFINITIONS.stream()
            .filter(definition -> metricNames.contains(definition.targetMetricName()))
            .findFirst();
    }

    public record BusinessProcessDefinition(
        Long id,
        String processCode,
        String processName,
        String description,
        String targetMetricName
    ) {
    }
}
