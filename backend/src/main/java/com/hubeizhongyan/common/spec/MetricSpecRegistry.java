package com.hubeizhongyan.common.spec;

import java.math.BigDecimal;
import java.util.Map;
import java.util.Optional;

/**
 * YS207 关键测点合格判据注册表。
 * 仅覆盖标准中明确给出公差的关键水分/温度测点；未单列公差的测点不做达标判定。
 * 判据来源：QB/HBZY.GY.ZS-YS207-4041-001《制丝工艺 YS207 成品烟丝加工技术要求》。
 */
public final class MetricSpecRegistry {

    public record MetricSpec(String metricName, BigDecimal low, BigDecimal high,
                             String unit, String note, boolean critical) {
        public boolean inSpec(BigDecimal value) {
            if (value == null || low == null || high == null) {
                return false;
            }
            return value.compareTo(low) >= 0 && value.compareTo(high) <= 0;
        }
    }

    private static final Map<String, MetricSpec> SPECS = Map.ofEntries(
        Map.entry("A松散回潮回潮机出口含水率",
            new MetricSpec("A松散回潮回潮机出口含水率", bd("15.00"), bd("18.00"), "%",
                "出口烟叶含水率 16.50±1.50%", true)),
        Map.entry("A松散回潮回潮机出口温度",
            new MetricSpec("A松散回潮回潮机出口温度", bd("60.00"), bd("70.00"), "℃",
                "出口烟叶温度 65.00±5.00℃", false)),
        Map.entry("A叶片加料出口烟叶含水率",
            new MetricSpec("A叶片加料出口烟叶含水率", bd("18.30"), bd("20.30"), "%",
                "出口烟叶含水率 19.30±1.00%", true)),
        Map.entry("A叶片加料料液温度",
            new MetricSpec("A叶片加料料液温度", bd("45.00"), bd("55.00"), "℃",
                "料液温度 50.00±5.00℃", false)),
        Map.entry("A叶丝加香加香后含水率",
            new MetricSpec("A叶丝加香加香后含水率", bd("12.10"), bd("13.10"), "%",
                "加香后含水率 12.60±0.50%", true)),
        Map.entry("A叶丝增温增湿入口烟丝含水率",
            new MetricSpec("A叶丝增温增湿入口烟丝含水率", bd("18.00"), bd("18.60"), "%",
                "HT 入口烟丝含水率 18.30±0.30%", true)),
        Map.entry("A叶丝干燥出口叶丝含水率",
            new MetricSpec("A叶丝干燥出口叶丝含水率", bd("12.40"), bd("13.40"), "%",
                "出口叶丝含水率 12.90±0.50%", true)),
        Map.entry("A叶丝干燥出口叶丝温度",
            new MetricSpec("A叶丝干燥出口叶丝温度", bd("58.00"), bd("68.00"), "℃",
                "出口叶丝温度 63.00±5.00℃", false)),
        Map.entry("A叶丝风选柔性风选后物料含水率",
            new MetricSpec("A叶丝风选柔性风选后物料含水率", null, null, "%",
                "风选出口口径优先；标准未单列公差，参考干燥出口口径，暂不判定达标", true))
    );

    private MetricSpecRegistry() {
    }

    private static BigDecimal bd(String v) {
        return new BigDecimal(v);
    }

    public static Optional<MetricSpec> get(String metricName) {
        return Optional.ofNullable(SPECS.get(metricName));
    }

    public static boolean hasSpec(String metricName) {
        return SPECS.containsKey(metricName);
    }
}
