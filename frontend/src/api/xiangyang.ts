/**
 * 襄阳卷烟厂制丝水分链路分析系统 —— 统一接口层。
 * 字段命名与后端保持 snake_case；响应体为 ApiResponse<T>。
 */
import http from './http'
import type { ApiResponse } from './system'

// ============ 总览看板 ============

export interface OverviewSummary {
  process_count: number
  batch_count: number
  metric_count: number
  finished_count: number
  steady_points: number
  linked_count: number
  env_count: number
}

export interface KeyMetricStat {
  batch_count: number
  mean_value: number | null
  min_value: number | null
  max_value: number | null
  in_spec_count: number | null
  spec_note: string
}

export interface ProcessStat {
  process_id: number
  process_name: string
  batch_count: number
  steady_points: number
  key_metric: string | null
  metric_stat: KeyMetricStat
}

export interface SeasonStat {
  season: string
  metric_name: string
  batch_count: number
  mean_value: number
}

export interface EnvOverview {
  room_name: string
  day_count: number
  temp_mean: number
  humidity_mean: number
  latest_day: string
}

// ============ 工序过程分析 ============

export interface BatchRow {
  batch_no: string
  brand_code: string
  start_time: string
  end_time: string
  sample_count: number
  steady_count: number
  nonsteady_count: number
  missing_count: number
  matched_finished: boolean
}

export interface BatchMetric {
  metric_name: string
  category: string | null
  steady_count: number
  steady_min: number | null
  steady_mean: number | null
  steady_max: number | null
  steady_std: number | null
  missing_count: number
  spec_low?: number | null
  spec_high?: number | null
  spec_note?: string
  in_spec?: boolean
}

export interface TrendPoint {
  time: string
  value: number | null
}

export interface ComparisonRow {
  batch_no: string
  brand_code: string
  year_month: string
  season: string
  steady_count: number
  steady_mean: number | null
  steady_std: number | null
  steady_min: number | null
  steady_max: number | null
}

// ============ 质量指标分析 ============

export interface QualityMetric {
  batch_count: number
  mean_value: number | null
  avg_std: number | null
  steady_count: number
  missing_count: number
  in_spec_count: number | null
  missing_rate: number | null
  in_spec_rate: number | null
  spec_note: string
}

export interface BrandRank {
  brand_code: string
  batch_count: number
  mean_value: number | null
  avg_std: number | null
  in_spec_count: number | null
  in_spec_rate: number | null
}

// ============ 水分链路追溯 ============

export interface LinkageBatch {
  batch_no: string
  brand_code: string
  matched_finished: number
  finished_moisture: number | null
}

export interface ChainNode {
  process_id: number
  process_name: string
  metric_name: string
  steady_mean: number | null
  steady_min: number | null
  steady_max: number | null
  steady_std: number | null
  steady_count: number
}

export interface LinkageTrace {
  batch_no: string
  chain: ChainNode[]
  finished: { brand_code: string; moisture: number | null } | null
}

// ============ 数据治理台账 ============

export interface GovernanceOverview {
  batch_count: number
  metric_total: number
  metric_active: number
  metric_inactive: number
  steady_points: number
  batch_with_nonsteady: number
  missing_points: number
  meter_active: number
  meter_disabled: number
  env_rooms: number
  env_days: number
  finished_count: number
  link_total: number
  link_matched: number
}

export interface MetricInventory {
  process_id: number
  process_name: string
  metric_name: string
  category: string | null
  is_active: boolean
  caliber_note: string | null
  batch_count: number
  avg_missing: number | null
  avg_steady: number | null
}

export interface Meter {
  production_unit: string
  param_code: string
  baseline_value: number | null
  adjust_value: number | null
  status: string
  modified_at: string | null
}

export interface DirtyBatch {
  brand_code: string
  batch_no: string
  moisture: number | null
}

// ============ 基础数据字典 ============

export interface MasterProcess {
  id: number
  process_code: string
  process_name: string
  stage_order: number
  description: string
}

export interface MasterBrand {
  brand_code: string
  batch_count: number
}

export interface MasterMetric {
  id: number
  process_id: number
  process_name: string
  metric_code: string
  metric_name: string
  unit: string | null
  category: string | null
  is_active: boolean
  caliber_note: string | null
  spec_low?: number | null
  spec_high?: number | null
  spec_note?: string
  critical?: boolean
}

export interface ForecastStatus {
  enabled: boolean
  module: string
  message: string
  plannedModels: string[]
}

// ============ 请求封装 ============

const resp = <T>(p: Promise<ApiResponse<T>>) => p.then((r) => r.data)

export const overviewApi = {
  summary: () => resp(http.get<never, ApiResponse<OverviewSummary>>('/overview/summary')),
  processStats: () => resp(http.get<never, ApiResponse<ProcessStat[]>>('/overview/process-stats')),
  seasonStats: () => resp(http.get<never, ApiResponse<SeasonStat[]>>('/overview/season-stats')),
  envOverview: () => resp(http.get<never, ApiResponse<EnvOverview[]>>('/overview/env-overview')),
}

export const processApi = {
  batches: (params: { processId?: number; brand?: string; season?: string }) =>
    resp(http.get<never, ApiResponse<BatchRow[]>>('/process/batches', { params })),
  batchMetrics: (processId: number, batchNo: string) =>
    resp(http.get<never, ApiResponse<BatchMetric[]>>('/process/batch-metrics', { params: { processId, batchNo } })),
  trend: (processId: number, batchNo: string, metricName: string) =>
    resp(http.get<never, ApiResponse<TrendPoint[]>>('/process/trend', { params: { processId, batchNo, metricName } })),
  comparison: (params: { processId: number; metricName: string; brand?: string; season?: string }) =>
    resp(http.get<never, ApiResponse<ComparisonRow[]>>('/process/comparison', { params })),
}

export const linkageApi = {
  batches: (brand?: string) => resp(http.get<never, ApiResponse<LinkageBatch[]>>('/linkage/batches', { params: { brand } })),
  trace: (batchNo: string) => resp(http.get<never, ApiResponse<LinkageTrace>>('/linkage/trace', { params: { batchNo } })),
}

export const qualityApi = {
  metricQuality: (params: { processId: number; metricName: string; brand?: string; season?: string }) =>
    resp(http.get<never, ApiResponse<QualityMetric>>('/quality/metric-quality', { params })),
  brandRanking: (params: { processId: number; metricName: string; season?: string }) =>
    resp(http.get<never, ApiResponse<BrandRank[]>>('/quality/brand-ranking', { params })),
}

export const governanceApi = {
  overview: () => resp(http.get<never, ApiResponse<GovernanceOverview>>('/governance/overview')),
  metricInventory: () => resp(http.get<never, ApiResponse<MetricInventory[]>>('/governance/metric-inventory')),
  meters: (status?: string) => resp(http.get<never, ApiResponse<Meter[]>>('/governance/meters', { params: { status } })),
  dirtyBatches: () => resp(http.get<never, ApiResponse<DirtyBatch[]>>('/governance/dirty-batches')),
}

export const masterApi = {
  processes: () => resp(http.get<never, ApiResponse<MasterProcess[]>>('/master/processes')),
  brands: () => resp(http.get<never, ApiResponse<MasterBrand[]>>('/master/brands')),
  metrics: (processId?: number) => resp(http.get<never, ApiResponse<MasterMetric[]>>('/master/metrics', { params: { processId } })),
  meters: (status?: string) => resp(http.get<never, ApiResponse<Meter[]>>('/master/meters', { params: { status } })),
}

export const forecastApi = {
  status: () => resp(http.get<never, ApiResponse<ForecastStatus>>('/forecast/status')),
}
