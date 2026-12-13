import axios from 'axios'
import router from '../router'

const client = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 统一的 401 处理：清掉本地登录态并跳登录页。
// 路由是 createWebHistory() 模式，必须用 router.push；
// 改 window.location.hash 只会拼出 /xxx#/login，路由不认。
export function handleUnauthorized() {
  localStorage.removeItem('token')
  localStorage.removeItem('user')
  if (router.currentRoute.value.name !== 'Login') {
    router.push({ name: 'Login' })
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

// 响应拦截器 - 统一处理 401
client.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      handleUnauthorized()
    }
    return Promise.reject(error)
  }
)

export default client
