import http from './http'

interface Response<T> { code: number; message: string; data: T }
export interface ReplaySource {
  id: string; processKey: string; processName: string; batchNo: string; filename: string
  kind: 'archive' | 'evaluation'
}
export interface ReplayRequest {
  sourceId: string; processKey: string; horizonSeconds: number; modelVersion: string; speed: number
}
export interface ReplayInspection {
  source: ReplaySource; processKey: string; processName: string; batchNo: string; modelVersion: string
  algo: string; horizonSeconds: number; totalSamples: number; validSamples: number
  startTime: string; endTime: string; requiredSamples: number; longestWindow: number; timeGaps: number; exposure: string; exposureLabel: string
}
export interface Prediction {
  predictionSeq: number; currentTime: string; forecastTime: string; currentValue: number
  predictedValue: number; actualValue: number | null; alert: boolean; baseline: number; alertBand: number
}
export interface ReplayEvent {
  seq: number; time: string; batchNo: string; actualValue: number | null; prediction: Prediction | null
  settled: Array<{ predictionSeq: number; actualValue: number | null }>
}
export interface ReplaySession extends ReplayInspection {
  id: string; status: string; command: string; speed: number; createdAt: string; finishedAt: string | null
  position: number; progressPct: number; currentTime: string | null; stage: string; error: string | null
  events: ReplayEvent[]; cursor: number
  metrics: { evaluated: number; predictions: number; pending: number; unavailable: number
    mae: number | null; rmse: number | null; baselineMae: number | null; skillPct: number | null; alerts: number }
}
export const getReplaySources = () => http.get<never, Response<ReplaySource[]>>('/forecast/replays/sources')
export const getReplays = () => http.get<never, Response<ReplaySession[]>>('/forecast/replays')
export const inspectReplay = (body: ReplayRequest) => http.post<never, Response<ReplayInspection>>('/forecast/replays/inspect', body, { timeout: 120000 })
export const createReplay = (body: ReplayRequest) => http.post<never, Response<ReplaySession>>('/forecast/replays', body, { timeout: 120000 })
export const getReplay = (id: string, after = 0) => http.get<never, Response<ReplaySession>>(`/forecast/replays/${id}`, { params: { after } })
export const controlReplay = (id: string, action: 'pause' | 'resume' | 'stop') => http.post<never, Response<ReplaySession>>(`/forecast/replays/${id}/${action}`)
export const replayReport = (id: string) => http.get<never, Blob>(`/forecast/replays/${id}/report`, { responseType: 'blob' })
export function uploadEvaluation(file: File) {
  const body = new FormData()
  body.append('file', file)
  return http.post<never, Response<ReplaySource[]>>('/imports/upload', body, { params: { purpose: 'evaluation' }, timeout: 120000 })
}
