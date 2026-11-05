package com.hubeizhongyan.module.interstage.dto;

/** 工序间链路的数据状态；链路定义由前端工艺图暂定，现场核对后再接入实测数据。 */
public record InterstageStateResponse(String linkId, String status) {
}
