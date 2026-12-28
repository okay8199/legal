import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import client from '../api/client'
import { useChatStore } from './chat'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('token') || null)
  const user = ref(JSON.parse(localStorage.getItem('user') || 'null'))

  const isLoggedIn = computed(() => !!token.value)
  const username = computed(() => user.value?.username || '')
  const nickname = computed(() => user.value?.nickname || user.value?.username || '')
  const email = computed(() => user.value?.email || '')
  const role = computed(() => user.value?.role || 'user')
  const isAdmin = computed(() => role.value === 'admin')

  function saveAuth(resp) {
    token.value = resp.access_token
    user.value = {
      username: resp.username,
      nickname: resp.nickname,
      role: resp.role || 'user',
    }
    localStorage.setItem('token', resp.access_token)
    localStorage.setItem('user', JSON.stringify(user.value))
    useChatStore().reset()
  }

  function syncUser(profile) {
    if (!profile) return
    user.value = {
      ...(user.value || {}),
      username: profile.username ?? user.value?.username ?? '',
      nickname: profile.nickname ?? profile.username ?? user.value?.nickname ?? '',
      email: profile.email ?? user.value?.email ?? '',
      role: profile.role ?? user.value?.role ?? 'user',
    }
    localStorage.setItem('user', JSON.stringify(user.value))
  }

  /**
   * 同步纯本地清理：供被动 401/403 下线、改密后重登及 logout() 的 finally 块统一调用。
   * 必须在 router.push('/login') 之前同步执行完，防止路由守卫看到残留 token 弹回首页。
   */
  function clearAuth() {
    token.value = null
    user.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    useChatStore().reset()
  }

  async function login(loginData) {
    const { data } = await client.post('/auth/login', loginData)
    saveAuth(data)
    return data
  }

  async function register(registerData) {
    const { data } = await client.post('/auth/register', registerData)
    saveAuth(data)
    return data
  }

  async function logout() {
    try {
      if (token.value || localStorage.getItem('token')) {
        await client.post('/auth/logout')
      }
    } catch {
      // 网络异常或旧凭证已过期均不阻断本地退出
    } finally {
      clearAuth()
    }
  }

  async function fetchProfile() {
    const { data } = await client.get('/auth/me')
    syncUser(data)
    return data
  }

  async function updateProfile(payload) {
    const { data } = await client.patch('/auth/me', payload)
    syncUser(data)
    return data
  }

  async function changePassword(payload) {
    const { data } = await client.post('/auth/change-password', payload)
    return data
  }

  function init() {
    token.value = localStorage.getItem('token')
    user.value = JSON.parse(localStorage.getItem('user') || 'null')
  }

  return {
    token,
    user,
    isLoggedIn,
    username,
    nickname,
    email,
    role,
    isAdmin,
    login,
    register,
    logout,
    clearAuth,
    syncUser,
    fetchProfile,
    updateProfile,
    changePassword,
    init,
  }
})
