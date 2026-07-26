/**
 * 文件名称：http
 * 文件说明：Axios 实例封装。统一基础路径与超时，并在响应拦截器里把两类失败
 * 都转成携带后端真实提示的 rejection：HTTP 非 2xx（全局异常处理器已按语义返回
 * 400/500），以及历史遗留的 200 包裹业务失败（code !== 200）。Blob 响应（文件
 * 下载）原样透传，由调用方校验内容类型。
 * 开发者：czd
 */
import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

http.interceptors.response.use(
  (response) => {
    const payload = response.data
    if (
      payload !== null &&
      typeof payload === 'object' &&
      !(payload instanceof Blob) &&
      'code' in payload &&
      (payload as { code: number }).code !== 200
    ) {
      const message = (payload as { message?: string }).message
      return Promise.reject(new Error(message || '请求失败'))
    }
    return payload
  },
  (error) => {
    const message = error?.response?.data?.message
    return Promise.reject(message ? new Error(message) : error)
  },
)

export default http
