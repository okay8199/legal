<script setup>
import { ref, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { extractQueryString, resolveSafeRedirect } from '../utils/redirect'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const username = ref('')
const email = ref('')
const password = ref('')
const nickname = ref('')
const error = ref('')
const loading = ref(false)

const loginLink = computed(() => {
  const redirect = extractQueryString(route.query.redirect)
  return redirect ? { path: '/login', query: { redirect } } : '/login'
})

async function handleRegister() {
  error.value = ''
  if (!username.value.trim() || !email.value.trim() || !password.value) {
    error.value = '请填写所有必填字段'
    return
  }
  if (password.value.length < 6) {
    error.value = '密码长度不能少于 6 位'
    return
  }
  loading.value = true
  try {
    await auth.register({
      username: username.value.trim(),
      email: email.value.trim(),
      password: password.value,
      nickname: nickname.value.trim(),
    })
    const target = resolveSafeRedirect(route.query.redirect, '/chat')
    router.push(target)
  } catch (e) {
    error.value = e.response?.data?.detail || '注册失败，请重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <!-- 分屏布局：左侧深蓝品牌区 + 右侧表单 -->
  <div class="min-h-[calc(100vh-3.5rem)] flex items-center justify-center px-4 py-10">
    <div
      class="w-full max-w-3xl grid md:grid-cols-12 rounded-2xl overflow-hidden border"
      :style="{ borderColor: 'var(--border)', boxShadow: 'var(--shadow-lg)' }"
    >
      <!-- 左：品牌区 -->
      <div
        class="md:col-span-5 hidden md:flex flex-col p-10 text-white"
        :style="{ background: 'linear-gradient(160deg, var(--primary-dark), var(--primary) 70%)' }"
      >
        <h3 class="font-serif text-2xl leading-relaxed mb-3">创建账号<br />三步开始咨询</h3>
        <div class="w-10 h-0.5 mb-5" :style="{ backgroundColor: 'var(--accent)' }"></div>
        <ul class="list-none m-0 p-0 mb-auto space-y-3">
          <li v-for="point in ['免费注册，无隐藏收费', '咨询与文书按用户隔离存储', '昵称选填，保护隐私']" :key="point" class="flex gap-2 text-[13px]" :style="{ color: 'rgba(255,255,255,0.8)' }">
            <svg class="w-4 h-4 flex-shrink-0 mt-0.5" :style="{ color: 'var(--accent)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4" />
            </svg>
            {{ point }}
          </li>
        </ul>
        <svg class="mt-8 self-center opacity-50" width="150" height="130" viewBox="0 0 340 300" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round">
          <circle cx="170" cy="46" r="7" />
          <line x1="170" y1="53" x2="170" y2="262" />
          <line x1="110" y1="268" x2="230" y2="268" />
          <line x1="56" y1="70" x2="284" y2="70" />
          <path d="M18 150 A 38 38 0 0 0 94 150" />
          <path d="M246 150 A 38 38 0 0 0 322 150" />
        </svg>
      </div>

      <!-- 右：表单 -->
      <div class="md:col-span-7 p-8 md:p-11" :style="{ backgroundColor: 'var(--bg)' }">
        <h2 class="text-2xl font-bold mb-1.5" :style="{ color: 'var(--text)' }">创建账号</h2>
        <p class="text-sm mb-7" :style="{ color: 'var(--text-secondary)' }">注册法律咨询助手账号</p>

        <form @submit.prevent="handleRegister" class="space-y-4">
          <div>
            <label class="block text-sm font-medium mb-1" :style="{ color: 'var(--text)' }">用户名 <span class="text-red-500">*</span></label>
            <input
              v-model="username"
              type="text"
              maxlength="255"
              placeholder="请输入用户名"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-sm font-medium mb-1" :style="{ color: 'var(--text)' }">邮箱 <span class="text-red-500">*</span></label>
            <input
              v-model="email"
              type="email"
              maxlength="255"
              placeholder="请输入邮箱"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-sm font-medium mb-1" :style="{ color: 'var(--text)' }">密码 <span class="text-red-500">*</span></label>
            <input
              v-model="password"
              type="password"
              maxlength="128"
              placeholder="请输入密码（至少 6 位）"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-sm font-medium mb-1" :style="{ color: 'var(--text)' }">昵称</label>
            <input
              v-model="nickname"
              type="text"
              maxlength="255"
              placeholder="选填"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div v-if="error" class="text-sm p-3 rounded-lg" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
            {{ error }}
          </div>

          <button
            type="submit"
            :disabled="loading"
            class="w-full py-2.5 rounded-lg text-white font-medium text-sm transition-opacity disabled:opacity-50 cursor-pointer"
            :style="{ background: 'var(--grad)' }"
          >
            {{ loading ? '注册中...' : '注册' }}
          </button>
        </form>

        <p class="text-sm text-center mt-6" :style="{ color: 'var(--text-secondary)' }">
          已有账号？<router-link :to="loginLink" class="font-medium" :style="{ color: 'var(--primary)' }">立即登录</router-link>
        </p>
      </div>
    </div>
  </div>
</template>
