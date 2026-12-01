package com.hubeizhongyan.module.forecast.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.forecast.service.ForecastService;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 水分预测模型占位接口。
 */
@RestController
@RequestMapping("/api/forecast")
@RequiredArgsConstructor
public class ForecastController {

    private final ForecastService forecastService;

    @GetMapping("/status")
    public ApiResponse<Map<String, Object>> status() {
        return ApiResponse.success(forecastService.status());
    }
}
