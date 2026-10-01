import http from './http'

interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

/** 现场测点与模型尚未接入时，接口返回空列表。 */
export interface InterstageState {
  linkId: string
  status: string
}

export function getInterstageStates() {
  return http.get<never, ApiResponse<InterstageState[]>>('/interstage/states')
}
