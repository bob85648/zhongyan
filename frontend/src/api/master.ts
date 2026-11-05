/**
 * 文件名称：master
 * 文件说明：主数据管理接口封装文件，负责统一处理工艺流程相关的前端请求，
 * 为工艺流程页面提供清晰稳定的 API 调用入口。
 * 主要职责：
 * 1. 封装工序管理查询接口。
 * 2. 定义工艺流程模块所需的前端类型。
 * 开发者：czd
 */
import http from './http'

interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

export interface ProcessSummary {
  processId: number
  processCode: string
  processName: string
  status: string
  variableCount: number
  batchCount: number
  dataPointCount: number
  lastCollectTime: string
}

export interface ProcessDetail extends ProcessSummary {
  sourceFileCount: number
  firstCollectTime: string
  description: string
}

export function getProcessManagementList() {
  return http.get<never, ApiResponse<ProcessSummary[]>>('/process-management')
}

export function getProcessManagementDetail(processId: number) {
  return http.get<never, ApiResponse<ProcessDetail>>(`/process-management/${processId}`)
}
