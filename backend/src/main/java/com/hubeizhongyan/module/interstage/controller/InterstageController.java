package com.hubeizhongyan.module.interstage.controller;

import com.hubeizhongyan.common.domain.ApiResponse;
import com.hubeizhongyan.module.interstage.dto.InterstageStateResponse;
import com.hubeizhongyan.module.interstage.service.InterstageService;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/interstage")
@RequiredArgsConstructor
public class InterstageController {

    private final InterstageService interstageService;

    @GetMapping("/states")
    public ApiResponse<List<InterstageStateResponse>> states() {
        return ApiResponse.success(interstageService.listStates());
    }
}
