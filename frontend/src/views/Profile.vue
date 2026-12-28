<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()

// 个人资料状态
const profileLoading = ref(false)
const profileSaving = ref(false)
const username = ref(auth.username)
const nickname = ref(auth.nickname)
const email = ref(auth.email)
const createdAt = ref('')
const profileMsg = ref('')
const profileError = ref('')

// 修改密码状态
const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const pwdSaving = ref(false)
const pwdError = ref('')

function formatDate(iso) {
  if (!iso) return '-'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

onMounted(async () => {
  profileLoading.value = true
  try {
    const data = await auth.fetchProfile()
    username.value = data.username || ''
    nickname.value = data.nickname || ''
    email.value = data.email || ''
    createdAt.value = data.created_at || ''
  } catch (e) {
    profileError.value = e.response?.data?.detail || '加载个人资料失败'
  } finally {
    profileLoading.value = false
  }
})

async function handleSaveProfile() {
  profileMsg.value = ''
  profileError.value = ''
  const trimmedNick = nickname.value.trim()
  const trimmedEmail = email.value.trim()
  if (!trimmedNick) {
    profileError.value = '昵称不能为空'
    return
  }
  if (!trimmedEmail || !trimmedEmail.includes('@')) {
    profileError.value = '请输入有效的邮箱地址'
    return
  }

  profileSaving.value = true
  try {
    const updated = await auth.updateProfile({
      nickname: trimmedNick,
      email: trimmedEmail,
    })
    nickname.value = updated.nickname
    email.value = updated.email
    profileMsg.value = '个人资料已更新'
  } catch (e) {
    profileError.value = e.response?.data?.detail || '保存失败，请重试'
  } finally {
    profileSaving.value = false
  }
}

async function handleChangePassword() {
  pwdError.value = ''
  if (!oldPassword.value || !newPassword.value || !confirmPassword.value) {
    pwdError.value = '请完整填写密码字段'
    return
  }
  if (newPassword.value.length < 6) {
    pwdError.value = '新密码长度不能少于 6 位'
    return
  }
  if (newPassword.value === oldPassword.value) {
    pwdError.value = '新密码不能与当前密码相同'
    return
  }
  if (newPassword.value !== confirmPassword.value) {
    pwdError.value = '两次输入的新密码不一致'
    return
  }

  pwdSaving.value = true
  try {
    await auth.changePassword({
      old_password: oldPassword.value,
      new_password: newPassword.value,
    })
    // 服务端已递增 token_version 作废所有旧 Token：
    // 先同步清理本地凭证，再跳转登录页，避免被路由守卫弹回首页
    auth.clearAuth()
    router.push({ name: 'Login', query: { reason: 'password_changed' } })
  } catch (e) {
    pwdError.value = e.response?.data?.detail || '修改密码失败，请重试'
  } finally {
    pwdSaving.value = false
  }
}
</script>

<template>
  <div class="max-w-3xl mx-auto px-4 py-8 space-y-6">
    <!-- 顶部账号概览卡 -->
    <div
      class="p-6 rounded-2xl border flex flex-wrap items-center justify-between gap-4"
      :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-sm)' }"
    >
      <div class="flex items-center gap-4">
        <div
          class="w-12 h-12 rounded-2xl text-white text-lg font-bold flex items-center justify-center flex-shrink-0"
          :style="{ background: 'var(--grad)', boxShadow: '0 6px 16px rgba(30,58,110,0.28)' }"
        >
          {{ (auth.nickname || username || '用').slice(0, 1) }}
        </div>
        <div>
          <div class="flex items-center gap-2.5 flex-wrap">
            <h2 class="text-lg font-bold m-0" :style="{ color: 'var(--text)' }">{{ auth.nickname || username }}</h2>
            <span
              class="px-2.5 py-0.5 rounded-full text-xs font-medium"
              style="background-color: rgba(14, 124, 95, 0.12); color: #0e7c5f;"
            >● 账号正常</span>
          </div>
          <div class="text-xs mt-1" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">
            @{{ username || '-' }} · 注册时间：{{ formatDate(createdAt) }}
          </div>
        </div>
      </div>
    </div>

    <div class="grid md:grid-cols-2 gap-6 items-start">
      <!-- 左卡：个人资料 -->
      <div
        class="p-6 rounded-2xl border"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-sm)' }"
      >
        <h3 class="text-base font-bold mb-1" :style="{ color: 'var(--text)' }">个人资料</h3>
        <p class="text-xs mb-5" :style="{ color: 'var(--text-secondary)' }">修改您的显示昵称与绑定邮箱</p>

        <form @submit.prevent="handleSaveProfile" class="space-y-4">
          <div>
            <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text-secondary)' }">用户名（不可修改）</label>
            <input
              type="text"
              disabled
              :value="username"
              class="w-full px-3 py-2 rounded-lg border text-sm opacity-75 cursor-not-allowed"
              :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-muted)' }"
            />
          </div>

          <div>
            <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">昵称</label>
            <input
              v-model="nickname"
              type="text"
              maxlength="255"
              placeholder="请输入昵称"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">绑定邮箱</label>
            <input
              v-model="email"
              type="email"
              maxlength="255"
              placeholder="请输入邮箱"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div v-if="profileError" class="text-xs p-3 rounded-lg" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
            {{ profileError }}
          </div>
          <div v-if="profileMsg" class="text-xs p-3 rounded-lg" style="color: #0e7c5f; background-color: rgba(14, 124, 95, 0.1);">
            {{ profileMsg }}
          </div>

          <button
            type="submit"
            :disabled="profileSaving || profileLoading"
            class="w-full py-2.5 rounded-lg text-white font-semibold text-sm transition-opacity disabled:opacity-50 cursor-pointer"
            :style="{ background: 'var(--grad)' }"
          >
            {{ profileSaving ? '保存中...' : '保存个人资料' }}
          </button>
        </form>
      </div>

      <!-- 右卡：修改密码 -->
      <div
        class="p-6 rounded-2xl border"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-sm)' }"
      >
        <h3 class="text-base font-bold mb-1" :style="{ color: 'var(--text)' }">安全设置 · 修改密码</h3>
        <p class="text-xs mb-5" :style="{ color: 'var(--text-secondary)' }">修改密码后所有设备已登录的旧会话将立即失效，需重新登录</p>

        <form @submit.prevent="handleChangePassword" class="space-y-4">
          <div>
            <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">当前密码</label>
            <input
              v-model="oldPassword"
              type="password"
              maxlength="128"
              placeholder="请输入当前密码"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">新密码</label>
            <input
              v-model="newPassword"
              type="password"
              maxlength="128"
              placeholder="至少 6 位，且与当前密码不同"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">确认新密码</label>
            <input
              v-model="confirmPassword"
              type="password"
              maxlength="128"
              placeholder="请再次输入新密码"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div v-if="pwdError" class="text-xs p-3 rounded-lg" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
            {{ pwdError }}
          </div>

          <button
            type="submit"
            :disabled="pwdSaving"
            class="w-full py-2.5 rounded-lg text-white font-semibold text-sm transition-opacity disabled:opacity-50 cursor-pointer"
            :style="{ backgroundColor: 'var(--primary-dark)' }"
          >
            {{ pwdSaving ? '提交中...' : '确认修改密码' }}
          </button>
        </form>
      </div>
    </div>
  </div>
</template>
