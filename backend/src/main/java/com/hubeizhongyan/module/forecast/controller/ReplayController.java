package com.hubeizhongyan.module.forecast.controller;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.common.exception.BusinessException;
import com.hubeizhongyan.module.forecast.service.ReplayService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/forecast/replays")
@RequiredArgsConstructor
public class ReplayController {
    private final ReplayService service;

    @GetMapping("/sources")
    public ApiResponse<JsonNode> sources() { return ApiResponse.success(service.request("/sources", null)); }
    @GetMapping
    public ApiResponse<JsonNode> list() { return ApiResponse.success(service.request("", null)); }
    @PostMapping
    public ApiResponse<JsonNode> create(@RequestBody JsonNode payload) {
        return ApiResponse.success(service.request("", payload));
    }
    @PostMapping("/inspect")
    public ApiResponse<JsonNode> inspect(@RequestBody JsonNode payload) {
        return ApiResponse.success(service.request("/inspect", payload));
    }
    @GetMapping("/{id}")
    public ApiResponse<JsonNode> get(@PathVariable String id, @RequestParam(defaultValue="0") int after) {
        validateId(id);
        return ApiResponse.success(service.request("/" + id + "?after=" + Math.max(0, after), null));
    }
    @PostMapping("/{id}/{action}")
    public ApiResponse<JsonNode> control(@PathVariable String id, @PathVariable String action) {
        validateId(id);
        if (!java.util.Set.of("pause", "resume", "stop").contains(action)) {
            throw new BusinessException("不支持的回放操作");
        }
        return ApiResponse.success(service.request("/" + id + "/" + action, JsonNodeFactory.instance.objectNode()));
    }
    @GetMapping("/{id}/report")
    public ResponseEntity<byte[]> report(@PathVariable String id) {
        validateId(id);
        return ResponseEntity.ok().contentType(MediaType.parseMediaType("text/csv;charset=UTF-8"))
            .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"" + id + ".csv\"")
            .body(service.report(id));
    }
    private void validateId(String id) {
        if (!id.matches("replay-\\d{8}-\\d{6}-[a-f0-9]{8}")) throw new BusinessException("回放编号不合法");
    }
}
