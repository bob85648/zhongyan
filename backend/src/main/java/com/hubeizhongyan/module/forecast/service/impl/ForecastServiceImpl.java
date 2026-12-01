package com.hubeizhongyan.module.forecast.service.impl;

import com.hubeizhongyan.module.forecast.service.ForecastService;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Service;

@Service
public class ForecastServiceImpl implements ForecastService {

    @Override
    public Map<String, Object> status() {
        return Map.of(
            "enabled", false,
            "module", "forecast",
            "message", "本期仅预留入口，时序预测模型后续接入",
            "plannedModels", List.of("基线均值", "Ridge 回归", "HGBDT 梯度提升")
        );
    }
}
