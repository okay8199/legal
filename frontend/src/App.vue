<script setup>
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from './stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

// 先等待服务端注销与本地 clearAuth() 同步清理完毕，再执行路由跳转
async function handleLogout() {
  await auth.logout()
  router.push('/')
}
</script>

<template>
  <div class="min-h-screen" :style="{ backgroundColor: 'var(--bg-page)' }">
    <!-- 顶部导航栏 -->
    <header class="app-header-bg border-b sticky top-0 z-50 backdrop-blur-sm" :style="{ borderColor: 'var(--border)' }">
      <div class="max-w-7xl mx-auto px-4 h-14 flex items-center justify-between">
        <router-link to="/" class="flex items-center gap-2 no-underline font-semibold text-lg" :style="{ color: 'var(--text)' }">
          <span class="w-8 h-8 rounded-lg flex items-center justify-center text-white" :style="{ backgroundColor: 'var(--primary)' }">法</span>
          <span class="font-serif">法律咨询助手</span>
          <span class="hidden sm:inline-block w-px h-5 mx-1" :style="{ backgroundColor: 'var(--accent)' }"></span>
          <span class="hidden sm:inline-block text-xs font-normal tracking-wider uppercase" :style="{ color: 'var(--accent)' }">AI Legal</span>
        </router-link>

        <nav class="mainnav hidden md:flex items-center gap-1">
          <router-link to="/chat" class="no-underline text-sm px-3 py-1.5 rounded-md transition-colors hover:opacity-80" :style="{ color: 'var(--text-secondary)' }">法律咨询</router-link>
          <router-link to="/documents" class="no-underline text-sm px-3 py-1.5 rounded-md transition-colors hover:opacity-80" :style="{ color: 'var(--text-secondary)' }">文书生成</router-link>
          <router-link to="/cases" class="no-underline text-sm px-3 py-1.5 rounded-md transition-colors hover:opacity-80" :style="{ color: 'var(--text-secondary)' }">案例检索</router-link>
          <router-link
            v-if="auth.isAdmin"
            to="/admin/knowledge"
            class="no-underline text-sm px-3 py-1.5 rounded-md transition-colors hover:opacity-80"
            :style="{ color: 'var(--text-secondary)' }"
          >管理后台</router-link>
        </nav>

        <div class="flex items-center gap-2.5">
          <template v-if="auth.isLoggedIn">
            <router-link
              to="/profile"
              title="账号设置"
              class="flex items-center gap-1.5 text-sm px-2.5 py-1.5 rounded-lg border no-underline transition-colors hover:opacity-90"
              :style="route.name === 'Profile'
                ? { color: 'var(--primary)', borderColor: 'var(--primary)', backgroundColor: 'rgba(30,58,110,0.08)' }
                : { color: 'var(--text)', borderColor: 'var(--border)', backgroundColor: 'var(--bg-secondary)' }"
            >
              <span
                class="w-5 h-5 rounded-full text-white text-[11px] font-bold flex items-center justify-center flex-shrink-0"
                :style="{ background: 'var(--grad)' }"
              >{{ (auth.nickname || '用').slice(0, 1) }}</span>
              <span class="max-w-[96px] truncate font-medium">{{ auth.nickname }}</span>
            </router-link>
            <button
              @click="handleLogout"
              class="text-sm px-3 py-1.5 rounded-md border cursor-pointer transition-colors hover:opacity-80"
              :style="{ color: 'var(--text-secondary)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >退出</button>
          </template>
          <template v-else>
            <router-link to="/login" class="text-sm px-4 py-1.5 rounded-md border no-underline transition-colors hover:opacity-80" :style="{ color: 'var(--text-secondary)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }">登录</router-link>
            <router-link to="/register" class="text-sm px-4 py-1.5 rounded-md text-white no-underline transition-all hover:shadow-md" :style="{ backgroundColor: 'var(--primary)' }">注册</router-link>
          </template>
        </div>
      </div>
    </header>

    <!-- 主内容区 -->
    <main>
      <router-view />
    </main>
  </div>
</template>
