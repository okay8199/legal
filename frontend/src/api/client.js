import axios from 'axios'
import router from '../router'
import { useAuthStore } from '../stores/auth'

const client = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 登录、注册、注销接口自身返回 401/403 时不触发全局被动踢出跳转：
// 防止冲掉登录页 URL 上的 ?redirect=...，也防止携带过期/禁用 Token 点主动退出时重入
const SKIP_AUTH_REDIRECT_RE = /\/auth\/(login|register|logout)(?:$|\?)/

/**
 * 统一的被动下线处理（401 登录过期/吊销，403 账号被禁用）：
 * 必须在函数内部惰性获取 useAuthStore()，严禁在模块加载期顶层调用。
 */
export function handleUnauthorized(reason = 'expired') {
  try {
    useAuthStore().clearAuth()
  } catch {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
  }

  const current = router.currentRoute.value
  if (current.name !== 'Login') {
    const query = {}
    if (
      current.name !== 'Register' &&
      current.fullPath &&
      !current.fullPath.startsWith('/login')
    ) {
      query.redirect = current.fullPath
    }
    if (reason === 'disabled' || reason === 'expired') {
      query.reason = reason
    }
    router.push({ name: 'Login', query })
  }
}

// 请求拦截器 - 自动附加 JWT
client.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// 响应拦截器 - 统一处理业务接口 401（凭证失效）与账号禁用 403（X-Auth-Error: ACCOUNT_DISABLED）
// 普通角色权限不足返回的 403 不带 ACCOUNT_DISABLED 头，绝不把已登录普通用户误踢下线
client.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const reqUrl = error.config?.url || ''
    const authErr = error.response?.headers?.['x-auth-error']
    if (!SKIP_AUTH_REDIRECT_RE.test(reqUrl)) {
      if (status === 401) {
        handleUnauthorized('expired')
      } else if (status === 403 && authErr === 'ACCOUNT_DISABLED') {
        handleUnauthorized('disabled')
      }
    }
    return Promise.reject(error)
  }
)

export default client
