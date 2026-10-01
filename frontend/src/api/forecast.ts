/**
 * 文件名称：forecast
 * 文件说明：预测分析接口封装文件，负责预测序列筛选项查询、序列数据点查询与
 * 预测结果 CSV 上传导入，为预测分析页面提供统一 API 入口。
 * 主要职责：
 * 1. 封装预测序列筛选项与数据点查询接口。
 * 2. 封装预测结果导入接口。
 * 3. 定义预测分析模块所需的前端类型。
 * 开发者：czd
 */
import http from './http'

interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

export interface ForecastOption {
  processKey: string
  processName: string
  metricName: string
  batchNo: string
  horizonSeconds: number
  algo: string
  modelVersion: string
  pointCount: number
}

export interface ForecastPoint {
  forecastTime: string
  predictedValue: number
  actualValue: number | null
}

export interface ForecastImportResult {
  importedRows: number
  replacedRows: number
}

export function getForecastOptions() {
  return http.get<never, ApiResponse<ForecastOption[]>>('/forecast/options')
}

export function getForecastPoints(processKey: string, batchNo: string, horizonSeconds: number) {
  return http.get<never, ApiResponse<ForecastPoint[]>>('/forecast/points', {
    params: { processKey, batchNo, horizonSeconds },
  })
}

export function importForecastCsv(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  return http.post<never, ApiResponse<ForecastImportResult>>('/forecast/import', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export interface RawImportResult {
  processName: string
  batchNo: string
  totalRows: number
  normalRows: number
  headRows: number
  tailRows: number
  outOfRangeRows: number
  maePersistence: number
  maeModel: number
  skill: number
  importedPoints: number
  libraryMessage: string | null
}

export function uploadRawExcel(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  return http.post<never, ApiResponse<RawImportResult>>('/forecast/upload-raw', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
  })
}

export interface TrainStatusRow {
  processKey: string
  processName: string
  archivedBatches: number
  batchNos: string[]
  latestModel: {
    version: string
    algo: string
    trainBatches: number
    cvSkillPct: number | null
  } | null
  latestModels: ModelInfo[]
}

export interface ModelInfo {
  processKey: string
  processName: string
  horizonSeconds: number
  version: string
  algo: string
  trainedAt: string
  trainBatches: number
  trainRows: number
  cvMaeBest: number | null
  cvMaePersistence: number | null
  cvSkillPct: number | null
  modelFormat: 'joblib' | 'torch'
  sourceExperimentId: string | null
  historyWindowPoints: number
  active: boolean
}

export interface AlgorithmCapability {
  key: string
  name: string
  available: boolean
}

export interface TrainingCapabilities {
  algorithms: AlgorithmCapability[]
  torchAvailable: boolean
  message: string
  horizons: number[]
  minimumBatches: number
  minimumSamplesPerBatch: number
  quickFolds: number
  quickEpochs: number
}

export interface RankingRow {
  algorithm: string
  mae: number
  rmse: number
  skillPct: number
  seconds: number
}

export interface FoldRow {
  heldOut: string
  algorithm: string
  samples: number
  mae: number
  rmse: number
  seconds: number
}

export interface ExperimentResult {
  winner: string
  ranking: string[]
  rankingRows: RankingRow[]
  foldRows: FoldRow[]
  folds: string[]
  validBatches: string[]
  skippedBatches: Array<{ batchNo: string; reason: string }>
  algorithmErrors: Record<string, string>
  config: Record<string, unknown>
  results?: Array<Record<string, unknown>>
}

export interface ExperimentInfo {
  id: string
  processKey: string
  processName: string
  horizonSeconds: number
  status: string
  stage: string
  currentAlgorithm: string | null
  currentFold: number
  totalFolds: number
  currentEpoch: number
  totalEpochs: number
  progressPct: number
  elapsedSeconds: number
  createdAt: string
  finishedAt: string | null
  error: string | null
  historical?: boolean
  result: ExperimentResult | null
  publication: {
    published: boolean
    algorithm?: string
    version?: string
    reason?: string
    validation?: ExperimentResult
  } | null
}

export interface ModelPreview {
  processKey: string
  processName: string
  batchNo: string
  horizonSeconds: number
  algorithm: string
  version: string
  trainingDataPreview: boolean
  points: Array<{ time: string; predictedValue: number; actualValue: number }>
}

export interface TrainResult {
  processKey: string
  results: Array<{
    horizonSeconds: number
    version: string
    algo: string
    trainBatches: number
    cvMaeBest: number
    cvMaePersistence: number
    cvSkillPct: number
    published: boolean
    note: string | null
  }>
}

export interface AlertConfigRow {
  processKey: string
  processName: string
  target: string
  alertBand: number
  modelErrorBand: Record<string, number | null>
}

export function getAlertConfig() {
  return http.get<never, ApiResponse<AlertConfigRow[]>>('/forecast/alert-config')
}

export interface ChainRegression {
  gain: number
  intercept: number
  r: number
  r2: number
}

export interface ChainLink {
  fromKey: string
  fromName: string
  toKey: string
  toName: string
  relation: string
  fromMetric: string
  toMetric: string
  pairedBatches: number
  gapHoursMedian: number | null
  regression: ChainRegression | null
  fromMean?: number
  toMean?: number
}

export interface ChainInternal {
  processKey: string
  processName: string
  batches: number
  regression: ChainRegression
}

export interface ChainAnalysis {
  batchCounts: Record<string, number>
  links: ChainLink[]
  internals: ChainInternal[]
  endToEnd: {
    fromName: string
    toName: string
    pairedBatches: number
    regression: ChainRegression | null
    composedGain: number | null
  }
}

export interface WhatIfStep {
  processKey: string
  processName: string
  deltaInlet: number | null
  deltaExit: number | null
  verdict: string
  detail: string
}

export interface WhatIfResult {
  fromKey: string
  fromName: string
  delta: number
  steps: WhatIfStep[]
  method: string
}

export function getChainWhatIf(fromKey: string, delta: number) {
  // 归档变化后传递链缓存失效，冷缓存推演与 chain-analysis 同样需要全量重算
  return http.get<never, ApiResponse<WhatIfResult>>('/forecast/chain-whatif', {
    params: { fromKey, delta },
    timeout: 300000,
  })
}

export function getChainAnalysis() {
  // 首次计算需解析全部归档批次（百批次约一分多钟），此后走服务端缓存即时返回
  return http.get<never, ApiResponse<ChainAnalysis>>('/forecast/chain-analysis', {
    timeout: 300000,
  })
}

export function getTrainStatus() {
  return http.get<never, ApiResponse<TrainStatusRow[]>>('/forecast/train-status')
}

export function getModels() {
  return http.get<never, ApiResponse<ModelInfo[]>>('/forecast/models')
}

export function getTrainingCapabilities() {
  return http.get<never, ApiResponse<TrainingCapabilities>>('/forecast/training-capabilities')
}

export function createExperiment(processKey: string, horizonSeconds: number) {
  return http.post<never, ApiResponse<ExperimentInfo>>('/forecast/experiments', {
    processKey,
    horizonSeconds,
  })
}

export function getExperiments() {
  return http.get<never, ApiResponse<ExperimentInfo[]>>('/forecast/experiments')
}

export function getExperiment(id: string) {
  return http.get<never, ApiResponse<ExperimentInfo>>(`/forecast/experiments/${id}`)
}

export function cancelExperiment(id: string) {
  return http.post<never, ApiResponse<ExperimentInfo>>(`/forecast/experiments/${id}/cancel`)
}

export function publishExperiment(id: string) {
  return http.post<never, ApiResponse<ExperimentInfo>>(`/forecast/experiments/${id}/publish`)
}

export function downloadExperimentReport(id: string, format: 'json' | 'csv') {
  return http.get<never, Blob>(`/forecast/experiments/${id}/report`, {
    params: { format },
    responseType: 'blob',
    timeout: 120000,
  })
}

export function previewModel(model: Pick<ModelInfo, 'processKey' | 'horizonSeconds' | 'version'>, batchNo: string) {
  return http.post<never, ApiResponse<ModelPreview>>('/forecast/models/preview', {
    ...model,
    batchNo,
  }, { timeout: 120000 })
}

export function downloadModel(model: Pick<ModelInfo, 'processKey' | 'horizonSeconds' | 'version'>) {
  return http.get<never, Blob>('/forecast/models/download', {
    params: model,
    responseType: 'blob',
    timeout: 120000,
  })
}

export function trainProcess(processKey: string) {
  return http.post<never, ApiResponse<TrainResult>>('/forecast/train', null, {
    params: { processKey },
    timeout: 600000,
  })
}
