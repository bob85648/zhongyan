/**
 * 文件名称：governance
 * 文件说明：数据治理总览接口封装。全部指标由后端基于正式库实时计算，
 * 页面不再包含任何演示占位数据。
 * 开发者：czd
 */
import http from './http'
import type { ApiResponse } from './system'

export interface ProcessGovernanceRow {
  processId: number
  processName: string
  metricCount: number
  batchCount: number
  dataPointCount: number
  missingRate: number | null
  statOutlierRate: number | null
  score: number | null
}

export interface RecentImportTask {
  taskId: number
  processName: string
  fileName: string | null
  status: string
  totalRows: number
  successRows: number
  failedRows: number
  createdAt: string | null
}

export interface GovernanceOverview {
  processCount: number
  metricCount: number
  batchCount: number
  dataPointCount: number
  importTaskTotal: number
  importTaskSuccess: number
  importTaskFailed: number
  overallMissingRate: number | null
  overallStatOutlierRate: number | null
  overallScore: number | null
  processRows: ProcessGovernanceRow[]
  recentTasks: RecentImportTask[]
}

export function getGovernanceOverview() {
  return http.get<never, ApiResponse<GovernanceOverview>>('/governance/overview')
}
