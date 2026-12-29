<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useChatStore } from '../../stores/chat'

const chat = useChatStore()
const emit = defineEmits(['close'])

const searchQuery = ref('')
const activeTab = ref('active') // 'active' | 'archived'

// 相对时间实时刷新刻度（每 30 秒刷新一次）
const nowTick = ref(Date.now())
let tickTimer = null

// 悬浮「···」菜单状态
const openMenuSessionId = ref(null)
const menuPos = ref({ top: 0, left: 0 })

// 行内重命名状态
const renamingSessionId = ref(null)
const renameDraft = ref('')
const renameInputRef = ref(null)

// 多选批量操作状态
const multiMode = ref(false)
const selectedIds = ref([])
const batchLoading = ref(false)

const activeCount = computed(() => chat.sessions.filter((s) => !s.is_archived).length)
const archivedCount = computed(() => chat.sessions.filter((s) => !!s.is_archived).length)

const visibleList = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  return chat.sessions.filter((s) => {
    const isArch = !!s.is_archived
    if (activeTab.value === 'archived' ? !isArch : isArch) return false
    if (q && !(s.title || '新对话').toLowerCase().includes(q)) return false
    return true
  })
})

function sessionTimestamp(s) {
  const raw = s.updated_at || s.created_at
  if (!raw) return 0
  const d = new Date(raw)
  return isNaN(d.getTime()) ? 0 : d.getTime()
}

// 紧凑相对时间：刚刚 / 4m / 5h / 2d
function relativeTimeLabel(s) {
  const ts = sessionTimestamp(s)
  if (!ts) return ''
  const diffMs = Math.max(0, nowTick.value - ts)
  const mins = Math.floor(diffMs / 60000)
  if (mins < 1) return '刚刚'
  if (mins < 60) return `${mins}m`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h`
  const days = Math.floor(hours / 24)
  return `${days}d`
}

// 按置顶 + 时间分组
const groups = computed(() => {
  const list = [...visibleList.value].sort((a, b) => sessionTimestamp(b) - sessionTimestamp(a))
  if (activeTab.value === 'archived') {
    return list.length > 0 ? [['已归档会话', list]] : []
  }

  const pinned = list.filter((s) => !!s.is_pinned)
  const normal = list.filter((s) => !s.is_pinned)
  const now = new Date(nowTick.value)
  const bucket = { today: [], week: [], earlier: [] }
  for (const s of normal) {
    const ts = sessionTimestamp(s)
    if (!ts) {
      bucket.earlier.push(s)
      continue
    }
    const d = new Date(ts)
    if (d.toDateString() === now.toDateString() || ts >= nowTick.value - 60000) bucket.today.push(s)
    else if (nowTick.value - ts < 7 * 86400000) bucket.week.push(s)
    else bucket.earlier.push(s)
  }
  return [
    ['置顶', pinned],
    ['今天', bucket.today],
    ['7 天内', bucket.week],
    ['更早', bucket.earlier],
  ].filter(([, items]) => items.length > 0)
})

const openMenuSession = computed(() =>
  chat.sessions.find((s) => s.session_id === openMenuSessionId.value) || null
)

const isAllSelected = computed(() => {
  if (visibleList.value.length === 0) return false
  return visibleList.value.every((s) => selectedIds.value.includes(s.session_id))
})

function closeMenu() {
  openMenuSessionId.value = null
}

function handleGlobalClick(e) {
  if (!openMenuSessionId.value) return
  if (e.target.closest('[data-session-menu]') || e.target.closest('[data-session-menu-btn]')) return
  closeMenu()
}

onMounted(() => {
  tickTimer = setInterval(() => {
    nowTick.value = Date.now()
  }, 30000)
  document.addEventListener('click', handleGlobalClick)
})

onBeforeUnmount(() => {
  if (tickTimer) clearInterval(tickTimer)
  document.removeEventListener('click', handleGlobalClick)
})

function switchTab(tab) {
  activeTab.value = tab
  exitMultiSelect()
  cancelRename()
  closeMenu()
}

function startNewSession() {
  activeTab.value = 'active'
  exitMultiSelect()
  cancelRename()
  closeMenu()
  chat.newSession()
  emit('close')
}

function handleRowClick(s) {
  if (renamingSessionId.value === s.session_id) return
  if (multiMode.value) {
    toggleSelect(s.session_id)
    return
  }
  closeMenu()
  chat.loadMessages(s.session_id)
  emit('close')
}

function openMoreMenu(s, e) {
  e.stopPropagation()
  if (openMenuSessionId.value === s.session_id) {
    closeMenu()
    return
  }
  const rect = e.currentTarget.getBoundingClientRect()
  const menuW = 156
  const menuH = s.is_archived ? 185 : 220
  const top = Math.min(rect.bottom + 4, window.innerHeight - menuH - 12)
  const left = Math.max(8, Math.min(rect.right - menuW, window.innerWidth - menuW - 8))
  menuPos.value = { top: Math.max(8, top), left }
  openMenuSessionId.value = s.session_id
}

async function startRename(s) {
  closeMenu()
  renamingSessionId.value = s.session_id
  renameDraft.value = s.title || '新对话'
  await nextTick()
  const el = Array.isArray(renameInputRef.value) ? renameInputRef.value[0] : renameInputRef.value
  if (el) {
    el.focus()
    el.select()
  }
}

async function saveRename(sessionId) {
  const clean = renameDraft.value.trim()
  if (!clean) {
    cancelRename()
    return
  }
  try {
    await chat.renameSession(sessionId, clean)
  } finally {
    renamingSessionId.value = null
  }
}

function cancelRename() {
  renamingSessionId.value = null
  renameDraft.value = ''
}

async function handleTogglePin(s) {
  closeMenu()
  try {
    await chat.togglePinSession(s.session_id, !s.is_pinned)
  } catch {
    // 静默
  }
}

async function handleToggleArchive(s) {
  closeMenu()
  try {
    await chat.toggleArchiveSession(s.session_id, !s.is_archived)
  } catch {
    // 静默
  }
}

async function handleDeleteOne(s) {
  closeMenu()
  if (!confirm('确认删除此会话？')) return
  await chat.removeSession(s.session_id)
}

function enterMultiSelect(initialSessionId) {
  closeMenu()
  cancelRename()
  multiMode.value = true
  selectedIds.value = initialSessionId ? [initialSessionId] : []
}

function exitMultiSelect() {
  multiMode.value = false
  selectedIds.value = []
}

function toggleSelect(sessionId) {
  if (selectedIds.value.includes(sessionId)) {
    selectedIds.value = selectedIds.value.filter((id) => id !== sessionId)
  } else {
    selectedIds.value = [...selectedIds.value, sessionId]
  }
}

function toggleSelectAll(e) {
  if (e.target.checked) {
    selectedIds.value = visibleList.value.map((s) => s.session_id)
  } else {
    selectedIds.value = []
  }
}

async function handleBatchArchiveOrUnarchive() {
  if (selectedIds.value.length === 0 || batchLoading.value) return
  const action = activeTab.value === 'archived' ? 'unarchive' : 'archive'
  batchLoading.value = true
  try {
    await chat.batchUpdateSessions(selectedIds.value, action)
    exitMultiSelect()
  } finally {
    batchLoading.value = false
  }
}

async function handleBatchDelete() {
  // 安全约束：仅在「已归档」Tab 允许批量删除
  if (activeTab.value !== 'archived' || selectedIds.value.length === 0 || batchLoading.value) return
  if (!confirm(`确认永久删除选中的 ${selectedIds.value.length} 个已归档会话？`)) return
  batchLoading.value = true
  try {
    await chat.batchUpdateSessions(selectedIds.value, 'delete')
    exitMultiSelect()
  } finally {
    batchLoading.value = false
  }
}
</script>

<template>
  <div class="w-72 border-r flex flex-col h-full" :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }">
    <!-- 搜索 + 新建对话 + 全部会话 / 已归档 Tab -->
    <div class="p-3 space-y-2.5 border-b" :style="{ borderColor: 'var(--border)' }">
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

      <!-- 全部会话 / 已归档 双段 Tab -->
      <div
        class="grid grid-cols-2 p-0.5 rounded-lg border text-xs"
        :style="{ backgroundColor: 'var(--bg-tertiary)', borderColor: 'var(--border)' }"
      >
        <button
          @click="switchTab('active')"
          class="py-1.5 rounded-md font-medium cursor-pointer transition-all flex items-center justify-center gap-1.5"
          :style="activeTab === 'active'
            ? { backgroundColor: 'var(--bg)', color: 'var(--primary)', boxShadow: 'var(--shadow-sm)' }
            : { backgroundColor: 'transparent', color: 'var(--text-secondary)' }"
        >
          <span>全部会话</span>
          <span
            class="text-[11px] px-1.5 rounded-full"
            style="font-family: Consolas, monospace;"
            :style="activeTab === 'active'
              ? { backgroundColor: 'rgba(30,58,110,0.1)', color: 'var(--primary)' }
              : { backgroundColor: 'rgba(138,148,162,0.18)', color: 'var(--text-secondary)' }"
          >{{ activeCount }}</span>
        </button>

        <button
          @click="switchTab('archived')"
          class="py-1.5 rounded-md font-medium cursor-pointer transition-all flex items-center justify-center gap-1.5"
          :style="activeTab === 'archived'
            ? { backgroundColor: 'var(--bg)', color: 'var(--primary)', boxShadow: 'var(--shadow-sm)' }
            : { backgroundColor: 'transparent', color: 'var(--text-secondary)' }"
        >
          <span>已归档</span>
          <span
            class="text-[11px] px-1.5 rounded-full"
            style="font-family: Consolas, monospace;"
            :style="activeTab === 'archived'
              ? { backgroundColor: 'rgba(30,58,110,0.1)', color: 'var(--primary)' }
              : { backgroundColor: 'rgba(138,148,162,0.18)', color: 'var(--text-secondary)' }"
          >{{ archivedCount }}</span>
        </button>
      </div>
    </div>

    <!-- 归档视图提示条 -->
    <div
      v-if="activeTab === 'archived'"
      class="px-3 py-2 text-[11px] border-b"
      :style="{ backgroundColor: 'rgba(47,93,158,0.08)', borderColor: 'var(--border)', color: 'var(--primary)' }"
    >
      已归档会话，点击「···」或顶部按钮可取消归档
    </div>

    <!-- 分组会话列表 -->
    <div class="flex-1 overflow-y-auto px-2 pb-2 pt-1">
      <template v-for="[label, list] in groups" :key="label">
        <div class="text-[11px] px-2.5 pt-2.5 pb-1 tracking-wider font-medium" :style="{ color: 'var(--text-muted)' }">
          {{ label === '置顶' ? '📌 置顶' : label }}
        </div>

        <template v-for="s in list" :key="s.session_id">
          <!-- 行内重命名态 -->
          <div
            v-if="renamingSessionId === s.session_id"
            class="flex items-center gap-1.5 px-2 py-1.5 rounded-lg mb-0.5 border"
            :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--primary)' }"
          >
            <input
              ref="renameInputRef"
              v-model="renameDraft"
              type="text"
              maxlength="120"
              @keydown.enter="saveRename(s.session_id)"
              @keydown.esc="cancelRename"
              class="flex-1 min-w-0 text-[13px] outline-none bg-transparent"
              :style="{ color: 'var(--text)' }"
            />
            <button
              @click="saveRename(s.session_id)"
              class="px-1.5 py-0.5 rounded text-xs font-semibold text-white cursor-pointer"
              :style="{ backgroundColor: 'var(--primary)' }"
              title="保存"
            >✓</button>
            <button
              @click="cancelRename"
              class="px-1 py-0.5 rounded text-xs cursor-pointer"
              :style="{ color: 'var(--text-muted)' }"
              title="取消"
            >✕</button>
          </div>

          <!-- 正常会话行 -->
          <div
            v-else
            @click="handleRowClick(s)"
            class="flex items-center gap-2 px-2.5 py-2 rounded-lg mb-0.5 cursor-pointer transition-colors group"
            :style="{
              backgroundColor: (!multiMode && chat.currentSessionId === s.session_id) || selectedIds.includes(s.session_id)
                ? 'rgba(30,58,110,0.09)'
                : 'transparent',
              boxShadow: !multiMode && chat.currentSessionId === s.session_id ? 'inset 2px 0 0 var(--accent)' : 'none',
              color: 'var(--text)',
            }"
          >
            <input
              v-if="multiMode"
              type="checkbox"
              :checked="selectedIds.includes(s.session_id)"
              @click.stop="toggleSelect(s.session_id)"
              class="accent-[#1e3a6e] cursor-pointer flex-shrink-0"
            />

            <span class="truncate flex-1 text-[13px]">{{ s.title || '新对话' }}</span>

            <!-- 紧凑相对时间：4m / 5h / 2d -->
            <span
              class="text-[11px] flex-shrink-0"
              :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }"
            >
              {{ relativeTimeLabel(s) }}
            </span>

            <!-- 最右侧改为「···」更多操作按钮 -->
            <button
              v-if="!multiMode"
              data-session-menu-btn
              @click="openMoreMenu(s, $event)"
              class="w-6 h-6 rounded-md flex items-center justify-center flex-shrink-0 cursor-pointer transition-all"
              :class="openMenuSessionId === s.session_id ? 'opacity-100' : 'opacity-65 group-hover:opacity-100'"
              :style="{
                color: openMenuSessionId === s.session_id ? 'var(--primary)' : 'var(--text-secondary)',
                backgroundColor: openMenuSessionId === s.session_id ? 'rgba(30,58,110,0.12)' : 'transparent',
              }"
              title="更多操作"
            >
              <svg class="w-4 h-4" fill="currentColor" viewBox="0 0 20 20">
                <path d="M6 10a1.5 1.5 0 11-3 0 1.5 1.5 0 013 0zm5.5 0a1.5 1.5 0 11-3 0 1.5 1.5 0 013 0zm4 1.5a1.5 1.5 0 100-3 1.5 1.5 0 000 3z" />
              </svg>
            </button>
          </div>
        </template>
      </template>

      <div v-if="groups.length === 0" class="text-sm text-center py-8" :style="{ color: 'var(--text-secondary)' }">
        {{ searchQuery.trim() ? '没有找到匹配的会话' : (activeTab === 'archived' ? '暂无已归档会话' : '暂无会话记录') }}
      </div>
    </div>

    <!-- 多选批量操作栏：未归档仅允许归档；已归档允许取消归档或批量删除 -->
    <div
      v-if="multiMode"
      class="border-t p-2.5 space-y-2"
      :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }"
    >
      <div class="flex items-center justify-between text-xs px-0.5">
        <label class="inline-flex items-center gap-1.5 cursor-pointer select-none" :style="{ color: 'var(--text)' }">
          <input type="checkbox" :checked="isAllSelected" @change="toggleSelectAll" class="accent-[#1e3a6e]" />
          <span>全选</span>
        </label>
        <span class="text-[11px]" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">
          已选 {{ selectedIds.length }} 项
        </span>
        <button @click="exitMultiSelect" class="text-xs cursor-pointer border-none bg-transparent" :style="{ color: 'var(--text-secondary)' }">
          取消
        </button>
      </div>

      <div class="grid gap-2" :class="activeTab === 'archived' ? 'grid-cols-2' : 'grid-cols-1'">
        <button
          @click="handleBatchArchiveOrUnarchive"
          :disabled="selectedIds.length === 0 || batchLoading"
          class="py-1.5 rounded-lg text-xs font-medium cursor-pointer border transition-colors disabled:opacity-45"
          :style="{ borderColor: 'var(--primary)', color: 'var(--primary)', backgroundColor: 'rgba(30,58,110,0.06)' }"
        >
          {{ activeTab === 'archived' ? '取消归档' : '归档所选' }}
        </button>
        <button
          v-if="activeTab === 'archived'"
          @click="handleBatchDelete"
          :disabled="selectedIds.length === 0 || batchLoading"
          class="py-1.5 rounded-lg text-xs font-medium cursor-pointer border transition-colors disabled:opacity-45"
          style="border-color: rgba(185,28,28,0.35); color: #b91c1c; background-color: rgba(185,28,28,0.06);"
        >
          删除所选
        </button>
      </div>
    </div>

    <!-- 悬浮「···」操作菜单（Teleport 到 body 防侧边栏裁切，实底高对比配色） -->
    <Teleport to="body">
      <div
        v-if="openMenuSession"
        data-session-menu
        class="fixed z-50 w-40 rounded-xl border py-1.5"
        :style="{
          top: `${menuPos.top}px`,
          left: `${menuPos.left}px`,
          backgroundColor: 'var(--bg)',
          color: 'var(--text)',
          borderColor: 'var(--border)',
          boxShadow: 'var(--shadow-lg)',
        }"
      >
        <button
          @click="startRename(openMenuSession)"
          class="w-full px-3.5 py-2 text-left text-xs font-medium flex items-center gap-2.5 cursor-pointer border-none bg-transparent hover:opacity-80"
          :style="{ color: 'var(--text)' }"
        >
          <svg class="w-3.5 h-3.5 flex-shrink-0" :style="{ color: 'var(--text-secondary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
          </svg>
          <span>重命名</span>
        </button>

        <button
          v-if="!openMenuSession.is_archived"
          @click="handleTogglePin(openMenuSession)"
          class="w-full px-3.5 py-2 text-left text-xs font-medium flex items-center gap-2.5 cursor-pointer border-none bg-transparent hover:opacity-80"
          :style="{ color: 'var(--text)' }"
        >
          <svg class="w-3.5 h-3.5 flex-shrink-0" :style="{ color: 'var(--text-secondary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 5a2 2 0 012-2h10a2 2 0 012 2v16l-7-3.5L5 21V5z" />
          </svg>
          <span>{{ openMenuSession.is_pinned ? '取消置顶' : '置顶' }}</span>
        </button>

        <button
          @click="enterMultiSelect(openMenuSession.session_id)"
          class="w-full px-3.5 py-2 text-left text-xs font-medium flex items-center gap-2.5 cursor-pointer border-none bg-transparent hover:opacity-80"
          :style="{ color: 'var(--text)' }"
        >
          <svg class="w-3.5 h-3.5 flex-shrink-0" :style="{ color: 'var(--text-secondary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          <span>多选</span>
        </button>

        <button
          @click="handleToggleArchive(openMenuSession)"
          class="w-full px-3.5 py-2 text-left text-xs font-medium flex items-center gap-2.5 cursor-pointer border-none bg-transparent hover:opacity-80"
          :style="{ color: 'var(--text)' }"
        >
          <svg class="w-3.5 h-3.5 flex-shrink-0" :style="{ color: 'var(--text-secondary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4" />
          </svg>
          <span>{{ openMenuSession.is_archived ? '取消归档' : '归档' }}</span>
        </button>

        <div class="my-1 border-t" :style="{ borderColor: 'var(--border)' }"></div>

        <button
          @click="handleDeleteOne(openMenuSession)"
          class="w-full px-3.5 py-2 text-left text-xs font-medium flex items-center gap-2.5 cursor-pointer border-none bg-transparent hover:opacity-80"
          style="color: #b91c1c;"
        >
          <svg class="w-3.5 h-3.5 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
          </svg>
          <span>删除</span>
        </button>
      </div>
    </Teleport>
  </div>
</template>
