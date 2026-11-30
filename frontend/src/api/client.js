import axios from 'axios'

// 所有请求走 /api 前缀：开发时由 Vite 代理到 8000，生产时由 Caddy 反代到 api 容器。
// 前端永远不需要知道后端域名，这也是部署时"换域名不用改代码"的原因。
export const api = axios.create({
  baseURL: '/api',
  timeout: 30000
})

// 统一带上登录令牌；没有就照常发（公开接口如 /confirm 不需要）。
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 统一错误提示：页面里只处理业务成功分支，失败弹出可读信息。
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const detail = error.response?.data?.detail || error.message || '请求失败'
    console.error('[api]', detail)
    return Promise.reject(error)
  }
)
