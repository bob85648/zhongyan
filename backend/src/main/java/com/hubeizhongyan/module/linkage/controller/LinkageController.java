package com.hubeizhongyan.module.linkage.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.linkage.service.LinkageService;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * 水分链路追溯接口。
 */
@RestController
@RequestMapping("/api/linkage")
@RequiredArgsConstructor
public class LinkageController {

    private final LinkageService linkageService;

    @GetMapping("/batches")
    public ApiResponse<List<Map<String, Object>>> batches(@RequestParam(required = false) String brand) {
        return ApiResponse.success(linkageService.listLinkedBatches(brand));
    }

    @GetMapping("/trace")
    public ApiResponse<Map<String, Object>> trace(@RequestParam String batchNo) {
        return ApiResponse.success(linkageService.trace(batchNo));
    }
}
