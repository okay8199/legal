<script setup>
import { ref, computed } from 'vue'
import { useChatStore } from '../../stores/chat'

const chat = useChatStore()
// 通知外层（移动端抽屉）收起侧边栏
const emit = defineEmits(['close'])

const searchQuery = ref('')

function selectSession(sessionId) {
  chat.loadMessages(sessionId)
  emit('close')
}

function startNewSession() {
  chat.newSession()
  emit('close')
}

function confirmDelete(sessionId, e) {
  e.stopPropagation()
  if (confirm('确认删除此会话？')) {
    chat.removeSession(sessionId)
  }
}

// 按时间分组：今天 / 7 天内 / 更早（created_at 由后端返回；老数据没有则归入「更早」）
const groups = computed(() => {
  const q = searchQuery.value.trim()
  const filtered = chat.sessions.filter((s) => (s.title || '新对话').includes(q))
  const now = new Date()
  const bucket = { today: [], week: [], earlier: [] }
  for (const s of filtered) {
    const d = s.created_at ? new Date(s.created_at) : null
    if (!d || isNaN(d.getTime())) bucket.earlier.push(s)
    else if (d.toDateString() === now.toDateString()) bucket.today.push(s)
    else if (Date.now() - d.getTime() < 7 * 86400000) bucket.week.push(s)
    else bucket.earlier.push(s)
  }
  return [
    ['今天', bucket.today],
    ['7 天内', bucket.week],
    ['更早', bucket.earlier],
  ].filter(([, list]) => list.length > 0)
})

// 今天显示时分，更早显示月日
function timeLabel(s) {
  const d = s.created_at ? new Date(s.created_at) : null
  if (!d || isNaN(d.getTime())) return ''
  if (d.toDateString() === new Date().toDateString()) {
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  }
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
</script>

<template>
  <div class="w-72 border-r flex flex-col h-full" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
    <!-- 搜索 + 新建对话 -->
    <div class="p-3 space-y-2">
      <div class="relative">
        <svg class="w-3.5 h-3.5 absolute left-2.5 top-2.5" style="color: var(--text-muted)" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
        </svg>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索会话"
          class="w-full pl-8 pr-2.5 py-1.5 rounded-lg border text-[13px] outline-none"
          :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
        />
      </div>
      <button
        @click="startNewSession"
        class="w-full py-2 px-3 rounded-lg text-sm font-medium text-white transition-opacity cursor-pointer"
        :style="{ backgroundColor: 'var(--primary)' }"
      >
        ＋ 新建对话
      </button>
    </div>

    <!-- 分组会话列表 -->
    <div class="flex-1 overflow-y-auto px-2 pb-2">
      <template v-for="[label, list] in groups" :key="label">
        <div class="text-[11px] px-3 pt-2.5 pb-1 tracking-wider" :style="{ color: 'var(--text-muted)' }">
          {{ label }}
        </div>
        <div
          v-for="s in list"
          :key="s.session_id"
          @click="selectSession(s.session_id)"
          class="flex items-center gap-2 px-3 py-2 rounded-lg mb-0.5 cursor-pointer transition-colors group"
          :style="{
            backgroundColor: chat.currentSessionId === s.session_id ? 'rgba(30,58,110,0.08)' : 'transparent',
            boxShadow: chat.currentSessionId === s.session_id ? 'inset 2px 0 0 var(--accent)' : 'none',
            color: 'var(--text)',
          }"
        >
          <span class="truncate flex-1 text-[13px]">{{ s.title || '新对话' }}</span>
          <span class="text-[10px] flex-shrink-0" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">
            {{ timeLabel(s) }}
          </span>
          <!-- 删除按钮常显为半透明、悬停加深：触屏设备没有 hover，完全隐藏的话在手机上点不到 -->
          <button
            @click="confirmDelete(s.session_id, $event)"
            class="opacity-60 group-hover:opacity-100 text-xs px-1 py-0.5 rounded transition-opacity cursor-pointer"
            :style="{ color: 'var(--text-muted)' }"
            title="删除"
          >
            ✕
          </button>
        </div>
      </template>
      <div v-if="groups.length === 0" class="text-sm text-center py-8" :style="{ color: 'var(--text-secondary)' }">
        {{ searchQuery.trim() ? '没有找到匹配的会话' : '暂无会话记录' }}
      </div>
    </div>
  </div>
</template>
