package com.hubeizhongyan.module.interstage.service;

import com.hubeizhongyan.module.interstage.dto.InterstageStateResponse;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class InterstageService {

    /** 尚无逐链路实测数据；返回空列表，由前端显示真实的待接入状态。 */
    public List<InterstageStateResponse> listStates() {
        return List.of();
    }
}
