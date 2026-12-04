import axios from 'axios'

// 所有请求走 /api 前缀：开发时由 Vite 代理到 8000，生产时由 Caddy 反代到 api 容器。
// 前端永远不需要知道后端域名，这也是部署时"换域名不用改代码"的原因。
export const api = axios.create({
  baseURL: '/api',
  timeout: 120000 // 排课求解 + LLM 对话都可能慢，不能按普通接口设 30s
})

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 后端的错误体是 { code, message, details }，不是 FastAPI 默认的 detail。
// 统一在这里抽出来，页面只负责展示。
export function errorText(error) {
  const data = error?.response?.data
  if (data?.message) {
    return data.details?.conflict_type
      ? `${data.message}`
      : data.message
  }
  if (data?.detail) {
    return typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
  }
  return error?.message || '请求失败'
}

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const path = window.location.pathname
    // 登录过期：清掉本地凭证并回登录页。只在受保护页面里跳，
    // 公开页（登录/注册/学员确认页）不要被踢走。
    if (status === 401 && !['/login', '/register'].includes(path) && !path.startsWith('/confirm/')) {
      localStorage.removeItem('token')
      localStorage.removeItem('coach')
      if (path !== '/login') {
        const redirect = encodeURIComponent(path + window.location.search)
        window.location.replace(`/login?redirect=${redirect}`)
      }
    }
    console.error('[api]', errorText(error), error?.response?.data)
    return Promise.reject(error)
  }
)
