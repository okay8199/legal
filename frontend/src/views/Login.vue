<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)

async function handleLogin() {
  error.value = ''
  if (!username.value || !password.value) {
    error.value = '请填写用户名和密码'
    return
  }
  loading.value = true
  try {
    await auth.login({ username: username.value, password: password.value })
    const redirect = route.query.redirect || '/chat'
    router.push(redirect)
  } catch (e) {
    error.value = e.response?.data?.detail || '登录失败，请重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <!-- 分屏布局：左侧深蓝品牌区 + 右侧表单（替代原居中小卡片） -->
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
        <h3 class="font-serif text-2xl leading-relaxed mb-3">让专业法律帮助<br />触手可及</h3>
        <div class="w-10 h-0.5 mb-5" :style="{ backgroundColor: 'var(--accent)' }"></div>
        <ul class="list-none m-0 p-0 mb-auto space-y-3">
          <li v-for="point in ['回答逐条标注法条与类案来源', '50,000+ 裁判案例随时检索', '咨询记录云端保存，随时回看']" :key="point" class="flex gap-2 text-[13px]" :style="{ color: 'rgba(255,255,255,0.8)' }">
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
        <h2 class="text-2xl font-bold mb-1.5" :style="{ color: 'var(--text)' }">欢迎回来</h2>
        <p class="text-sm mb-7" :style="{ color: 'var(--text-secondary)' }">登录您的法律咨询助手账号</p>

        <form @submit.prevent="handleLogin" class="space-y-4">
          <div>
            <label class="block text-sm font-medium mb-1" :style="{ color: 'var(--text)' }">用户名</label>
            <input
              v-model="username"
              type="text"
              placeholder="请输入用户名"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none transition-colors"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div>
            <label class="block text-sm font-medium mb-1" :style="{ color: 'var(--text)' }">密码</label>
            <input
              v-model="password"
              type="password"
              placeholder="请输入密码"
              class="w-full px-3 py-2 rounded-lg border text-sm outline-none transition-colors"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
          </div>

          <div v-if="error" class="text-sm p-3 rounded-lg" style="color: #dc2626; background-color: rgba(220, 38, 38, 0.1);">
            {{ error }}
          </div>

          <button
            type="submit"
            :disabled="loading"
            class="w-full py-2.5 rounded-lg text-white font-medium text-sm transition-opacity disabled:opacity-50 cursor-pointer"
            :style="{ backgroundColor: 'var(--primary)' }"
          >
            {{ loading ? '登录中...' : '登录' }}
          </button>
        </form>

        <p class="text-sm text-center mt-6" :style="{ color: 'var(--text-secondary)' }">
          还没有账号？
          <router-link to="/register" class="font-medium" :style="{ color: 'var(--primary)' }">立即注册</router-link>
        </p>
      </div>
    </div>
  </div>
</template>
