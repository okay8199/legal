<script setup>
import { ref, onMounted, onBeforeUnmount, computed } from 'vue'
import { useRoute } from 'vue-router'
import {
  getTemplates,
  streamGenerateDocument,
  getDocumentHistory,
  getDocumentDetail,
  deleteDocument,
} from '../api/documents'
import { renderMarkdown } from '../utils/markdown'

const route = useRoute()
const templates = ref([])
const selectedType = ref('')
// 右侧 A4 预览与导出 Word 绑定的独立文书类型（与左侧未提交的 selectedType 解耦）
const previewType = ref('')
const query = ref('')
const kvParams = ref([{ k: '', v: '' }])
const isLoading = ref(false)
const isStreaming = ref(false)
const content = ref('')
const references = ref([])
const error = ref('')
const copied = ref(false)
const activeDocId = ref(null)

// 当前流式请求的 abort 句柄
let activeStreamAbort = null

// 历史文书抽屉状态
const showHistory = ref(false)
const historyLoading = ref(false)
const historyList = ref([])
const historyTypeFilter = ref('')
const historyPage = ref(1)
const historyPageSize = 10
// 抽屉当前筛选条件下的条数（用于抽屉翻页）
const filteredHistoryTotal = ref(0)
// 顶栏「我的历史文书」角标绑定的全部文书总条数（不被抽屉分类筛选覆盖）
const allHistoryTotal = ref(0)

const historyTotalPages = computed(() =>
  Math.max(1, Math.ceil(filteredHistoryTotal.value / historyPageSize))
)

const previewTemplate = computed(() =>
  templates.value.find((t) => t.type === previewType.value)
)

function iconFor(type = '') {
  if (type.includes('函')) return 'M3 8l9 6 9-6M3 8v10a2 2 0 002 2h14a2 2 0 002-2V8M3 8l2-4h14l2 4'
  if (type.includes('合同') || type.includes('协议')) return 'M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z'
  return 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z'
}

function formatTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function stopActiveStream() {
  if (activeStreamAbort) {
    activeStreamAbort()
    activeStreamAbort = null
  }
  isStreaming.value = false
  isLoading.value = false
}

async function fetchHistory(page = 1) {
  historyLoading.value = true
  try {
    const params = {
      limit: historyPageSize,
      offset: (page - 1) * historyPageSize,
    }
    if (historyTypeFilter.value) {
      params.document_type = historyTypeFilter.value
    }
    const data = await getDocumentHistory(params)
    historyList.value = data.documents || []
    filteredHistoryTotal.value = data.total ?? 0
    if (typeof data.all_total === 'number') {
      allHistoryTotal.value = data.all_total
    } else if (!historyTypeFilter.value) {
      allHistoryTotal.value = data.total ?? 0
    }
    if (historyList.value.length === 0 && filteredHistoryTotal.value > 0 && page > historyTotalPages.value) {
      await fetchHistory(historyTotalPages.value)
      return
    }
    historyPage.value = page
  } catch {
    // 401/403 已由拦截器统一处理
  } finally {
    historyLoading.value = false
  }
}

onMounted(async () => {
  if (route.query.q) {
    query.value = String(Array.isArray(route.query.q) ? route.query.q[0] : route.query.q).trim()
  }
  try {
    templates.value = await getTemplates()
    if (templates.value.length > 0) {
      selectedType.value = templates.value[0].type
      previewType.value = templates.value[0].type
    }
  } catch {
    // 静默处理
  }
  fetchHistory(1)
})

onBeforeUnmount(() => {
  stopActiveStream()
})

function addKvRow() {
  kvParams.value.push({ k: '', v: '' })
}

function removeKvRow(idx) {
  kvParams.value.splice(idx, 1)
  if (kvParams.value.length === 0) kvParams.value.push({ k: '', v: '' })
}

function buildParams() {
  const params = {}
  for (const row of kvParams.value) {
    const k = row.k.trim()
    const v = row.v.trim()
    if (k && v) params[k] = v
  }
  return params
}

function startNewDocument() {
  stopActiveStream()
  error.value = ''
  query.value = ''
  kvParams.value = [{ k: '', v: '' }]
  content.value = ''
  references.value = []
  activeDocId.value = null
  if (templates.value.length > 0) {
    selectedType.value = templates.value[0].type
    previewType.value = templates.value[0].type
  }
}

async function handleGenerate() {
  if (!query.value.trim()) {
    error.value = '请输入您的需求描述'
    return
  }

  stopActiveStream()
  error.value = ''
  content.value = ''
  references.value = []
  activeDocId.value = null
  // 发起生成时锁定本次右侧预览的文书类型
  previewType.value = selectedType.value
  isLoading.value = true
  isStreaming.value = true

  const { abort, stream } = streamGenerateDocument(selectedType.value, query.value, buildParams())
  activeStreamAbort = abort

  try {
    for await (const chunk of stream) {
      if (chunk.done) break
      if (chunk.content !== undefined) {
        content.value += chunk.content
      }
      if (chunk.references) {
        references.value = chunk.references
      }
      if (chunk.document_id) {
        activeDocId.value = chunk.document_id
        allHistoryTotal.value += 1
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') {
      error.value = '生成失败，请重试'
    }
  } finally {
    activeStreamAbort = null
    isLoading.value = false
    isStreaming.value = false
  }
}

function openHistoryDrawer() {
  showHistory.value = true
  fetchHistory(1)
}

function closeHistoryDrawer() {
  showHistory.value = false
}

function changeHistoryFilter(type) {
  historyTypeFilter.value = type
  fetchHistory(1)
}

async function loadHistoryDocument(docId) {
  stopActiveStream()
  error.value = ''
  try {
    const doc = await getDocumentDetail(docId)
    selectedType.value = doc.document_type || selectedType.value
    previewType.value = doc.document_type || previewType.value
    query.value = doc.query || ''

    // 空对象或空值回填兜底为一行空键值输入框
    const entries =
      doc.params && typeof doc.params === 'object'
        ? Object.entries(doc.params).filter(
            ([k, v]) => String(k).trim() && v !== null && v !== undefined && String(v).trim() !== ''
          )
        : []
    kvParams.value =
      entries.length > 0
        ? entries.map(([k, v]) => ({ k: String(k), v: String(v) }))
        : [{ k: '', v: '' }]

    content.value = doc.content || ''
    references.value = Array.isArray(doc.references) ? doc.references : []
    activeDocId.value = doc.id
    closeHistoryDrawer()
  } catch (e) {
    error.value = e.response?.data?.detail || '加载历史文书失败'
  }
}

async function handleDeleteHistory(docId, e) {
  e.stopPropagation()
  if (!confirm('确认删除此历史文书？')) return
  try {
    await deleteDocument(docId)
    if (activeDocId.value === docId) {
      activeDocId.value = null
    }
    await fetchHistory(historyPage.value)
  } catch {
    // 静默或由拦截器处理
  }
}

const renderedContent = computed(() => renderMarkdown(content.value))

async function copyContent() {
  try {
    await navigator.clipboard.writeText(content.value)
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch {
    /* 剪贴板不可用时静默 */
  }
}

function exportWord() {
  const docTitle = previewTemplate.value?.description || previewType.value || '法律文书'
  const html = `<!DOCTYPE html><html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word"><head><meta charset="utf-8"><title>${docTitle}</title></head><body style="font-family:宋体,SimSun,serif;font-size:14pt;line-height:2;">${renderedContent.value}</body></html>`
  const blob = new Blob(['\ufeff', html], { type: 'application/msword' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${docTitle}.doc`
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <div class="max-w-5xl mx-auto px-4 py-8">
    <!-- 顶部标题栏 + 新建文书 / 我的历史文书入口 -->
    <div class="flex flex-wrap items-center justify-between gap-3 mb-6">
      <h2 class="text-2xl font-bold m-0" :style="{ color: 'var(--text)' }">法律文书生成</h2>
      <div class="flex items-center gap-2.5">
        <button
          @click="startNewDocument"
          class="px-3.5 py-1.5 rounded-lg border text-xs sm:text-sm font-medium cursor-pointer transition-colors hover:opacity-80"
          :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
        >
          ＋ 新建文书
        </button>
        <button
          @click="openHistoryDrawer"
          class="px-3.5 py-1.5 rounded-lg border text-xs sm:text-sm font-semibold cursor-pointer flex items-center gap-1.5 transition-all hover:shadow-sm"
          :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--primary)', color: 'var(--primary)' }"
        >
          <span>我的历史文书</span>
          <span
            class="px-1.5 py-0.5 rounded-full text-xs"
            :style="{ backgroundColor: 'rgba(30,58,110,0.1)', color: 'var(--primary)', fontFamily: 'Consolas, monospace' }"
          >{{ allHistoryTotal }}</span>
        </button>
      </div>
    </div>

    <div class="grid md:grid-cols-10 gap-6 items-start">
      <!-- 左侧：分步表单 -->
      <div class="md:col-span-4 space-y-5">
        <div>
          <label class="block text-sm font-medium mb-2" :style="{ color: 'var(--text)' }">① 选择文书类型</label>
          <div v-if="templates.length > 0" class="grid grid-cols-3 gap-2">
            <div
              v-for="t in templates"
              :key="t.type"
              @click="selectedType = t.type"
              class="py-3 px-1 text-center rounded-lg cursor-pointer transition-all border"
              :style="selectedType === t.type
                ? { borderColor: 'var(--primary)', backgroundColor: 'rgba(30,58,110,0.05)' }
                : { borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >
              <svg
                class="w-5 h-5 mx-auto mb-1"
                :style="{ color: selectedType === t.type ? 'var(--primary)' : 'var(--text-muted)' }"
                fill="none" stroke="currentColor" viewBox="0 0 24 24"
              >
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" :d="iconFor(t.type + t.description)" />
              </svg>
              <div class="text-xs leading-snug" :style="{ color: selectedType === t.type ? 'var(--primary)' : 'var(--text-secondary)' }">
                {{ t.description }}
              </div>
            </div>
          </div>
          <select
            v-else
            v-model="selectedType"
            class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
          >
            <option value="">加载中…</option>
          </select>
        </div>

        <div>
          <label class="block text-sm font-medium mb-1.5" :style="{ color: 'var(--text)' }">② 描述你的需求</label>
          <textarea
            v-model="query"
            placeholder="请详细描述您的需求，例如：我要起诉某公司拖欠货款..."
            rows="6"
            class="w-full px-3 py-2 rounded-lg border text-sm outline-none resize-none"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
          ></textarea>
        </div>

        <div>
          <label class="block text-sm font-medium mb-1.5" :style="{ color: 'var(--text)' }">③ 补充关键信息（选填）</label>
          <div class="space-y-2">
            <div v-for="(row, idx) in kvParams" :key="idx" class="grid gap-2 items-center" style="grid-template-columns: 130px 1fr 24px;">
              <input
                v-model="row.k"
                type="text"
                placeholder="名称，如：原告"
                class="px-2.5 py-1.5 rounded-lg border text-[13px] outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
              <input
                v-model="row.v"
                type="text"
                placeholder="内容"
                class="px-2.5 py-1.5 rounded-lg border text-[13px] outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
              <button
                @click="removeKvRow(idx)"
                class="border-none bg-transparent cursor-pointer text-sm p-0"
                :style="{ color: 'var(--text-muted)' }"
                title="删除这一项"
              >✕</button>
            </div>
          </div>
          <button
            @click="addKvRow"
            class="w-full mt-2 py-1.5 rounded-lg border border-dashed text-[13px] cursor-pointer bg-transparent transition-colors"
            :style="{ borderColor: 'var(--border)', color: 'var(--text-muted)' }"
            @mouseenter="$event.currentTarget.style.color = 'var(--primary)'"
            @mouseleave="$event.currentTarget.style.color = 'var(--text-muted)'"
          >＋ 添加一项信息</button>
        </div>

        <div v-if="error" class="text-sm p-3 rounded-lg" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
          {{ error }}
        </div>

        <div class="flex gap-2">
          <button
            v-if="!isStreaming"
            @click="handleGenerate"
            :disabled="!query.trim()"
            class="w-full py-2.5 rounded-lg text-white font-semibold text-sm transition-all disabled:opacity-50 cursor-pointer hover:shadow-lg"
            :style="{ background: 'var(--grad)', boxShadow: '0 4px 14px rgba(30,58,110,0.3)' }"
          >
            生成文书
          </button>
          <button
            v-else
            @click="stopActiveStream"
            class="w-full py-2.5 rounded-lg font-semibold text-sm border cursor-pointer transition-colors"
            style="color: #b91c1c; border-color: rgba(185,28,28,0.35); background-color: rgba(185,28,28,0.08);"
          >
            ■ 停止生成
          </button>
        </div>
      </div>

      <!-- 右侧：A4 纸面预览（绑定独立的 previewType） -->
      <div class="md:col-span-6 rounded-2xl border flex flex-col overflow-hidden min-h-[560px]" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }">
        <div class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-secondary)' }">
          <div class="flex items-center gap-2">
            <span class="text-[13px] font-semibold" :style="{ color: 'var(--text)' }">
              {{ previewTemplate?.description || previewType || '文书预览' }}
            </span>
            <span
              v-if="activeDocId && !isStreaming"
              class="px-2 py-0.5 rounded-full text-[11px] font-medium"
              style="background-color: rgba(14, 124, 95, 0.12); color: #0e7c5f;"
            >✓ 已保存至历史文书</span>
          </div>
          <div class="flex items-center gap-1.5">
            <span v-if="content" class="text-[11px] mr-1" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">
              {{ content.length }} 字
            </span>
            <button
              v-if="content"
              @click="copyContent"
              class="text-xs px-2.5 py-1 rounded-md border cursor-pointer"
              :style="{ color: 'var(--text-secondary)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >
              {{ copied ? '已复制' : '⧉ 复制' }}
            </button>
            <button
              v-if="content"
              @click="exportWord"
              class="text-xs px-2.5 py-1 rounded-md border cursor-pointer"
              :style="{ color: 'var(--text-secondary)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >
              ⭳ 导出 Word
            </button>
          </div>
        </div>

        <!-- 空状态 -->
        <div
          v-if="!content && !isStreaming"
          class="flex-1 flex items-center justify-center text-center p-8"
          :style="{ backgroundColor: 'var(--bg-tertiary)' }"
        >
          <div>
            <div class="text-4xl mb-3">📄</div>
            <p class="text-sm m-0" :style="{ color: 'var(--text-secondary)' }">在左侧选择类型、描述需求后，点击“生成文书”</p>
            <p class="text-xs mt-1.5" :style="{ color: 'var(--text-muted)' }">生成完成后将自动保存至「我的历史文书」，支持随时回看与导出</p>
          </div>
        </div>

        <!-- 生成内容：纸面样式 -->
        <div v-else class="flex-1 p-6 overflow-y-auto" :style="{ backgroundColor: 'var(--bg-tertiary)' }">
          <div
            class="max-w-xl mx-auto rounded p-8 md:p-12 min-h-[560px]"
            :style="{ backgroundColor: 'var(--bg)', boxShadow: 'var(--shadow-md)', fontSize: '14px', lineHeight: '2.1', color: 'var(--text)' }"
          >
            <div class="font-serif text-lg font-bold text-center tracking-[5px] mb-5">
              {{ previewTemplate?.description || previewType }}
            </div>
            <div class="markdown-body text-sm leading-loose" v-html="renderedContent"></div>
            <span
              v-if="isStreaming"
              class="inline-block w-2 h-4 ml-1 rounded align-[-2px]"
              :style="{ backgroundColor: 'var(--text-secondary)' }"
              style="animation: blink 1s infinite;"
            ></span>
          </div>
        </div>

        <!-- 参考来源 -->
        <div v-if="references.length > 0" class="border-t p-4" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-secondary)' }">
          <div class="text-xs font-semibold mb-2" :style="{ color: 'var(--text)' }">参考来源（{{ references.length }}）</div>
          <div class="space-y-1.5">
            <div
              v-for="(refItem, i) in references"
              :key="i"
              class="flex gap-2 p-2 rounded-lg text-xs"
              :style="{ backgroundColor: 'var(--bg)', color: 'var(--text-secondary)' }"
            >
              <span
                class="flex-shrink-0 min-w-[18px] h-[18px] rounded flex items-center justify-center text-[11px] font-semibold"
                :style="{ backgroundColor: 'rgba(47,93,158,0.18)', color: 'var(--accent)' }"
              >{{ i + 1 }}</span>
              <div class="min-w-0">
                <b :style="{ color: 'var(--text)' }">{{ refItem.title || `来源 ${i + 1}` }}</b>
                <div v-if="refItem.content" class="mt-0.5">{{ refItem.content.slice(0, 200) }}...</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 右侧滑出抽屉：我的历史文书 -->
    <Teleport to="body">
      <div
        v-if="showHistory"
        @click.self="closeHistoryDrawer"
        class="fixed inset-0 z-50 flex justify-end"
        style="background-color: rgba(20, 42, 82, 0.45);"
      >
        <div
          class="w-full sm:w-[500px] h-full overflow-y-auto p-6 flex flex-col"
          :style="{ backgroundColor: 'var(--bg)', color: 'var(--text)', boxShadow: '-12px 0 40px rgba(20,42,82,0.25)' }"
        >
          <div class="flex items-center justify-between gap-3 pb-3.5 mb-4 border-b" :style="{ borderColor: 'var(--border)' }">
            <div class="flex items-center gap-2">
              <h3 class="font-serif text-base font-bold m-0">我的历史文书</h3>
              <span
                class="text-xs px-2 py-0.5 rounded-full"
                :style="{ backgroundColor: 'rgba(47,93,158,0.12)', color: 'var(--accent)', fontFamily: 'Consolas, monospace' }"
              >{{ allHistoryTotal }}</span>
            </div>
            <button
              @click="closeHistoryDrawer"
              class="flex-shrink-0 w-7 h-7 rounded-lg border-none cursor-pointer text-xs"
              :style="{ backgroundColor: 'var(--bg-tertiary)', color: 'var(--text-secondary)' }"
            >✕</button>
          </div>

          <!-- 类型筛选胶囊 -->
          <div class="flex flex-wrap gap-1.5 mb-4">
            <button
              @click="changeHistoryFilter('')"
              class="px-3 py-1 rounded-full text-xs border cursor-pointer transition-colors"
              :style="historyTypeFilter === ''
                ? { backgroundColor: 'var(--primary)', color: '#fff', borderColor: 'var(--primary)' }
                : { backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)', borderColor: 'var(--border)' }"
            >全部</button>
            <button
              v-for="t in templates"
              :key="t.type"
              @click="changeHistoryFilter(t.type)"
              class="px-3 py-1 rounded-full text-xs border cursor-pointer transition-colors"
              :style="historyTypeFilter === t.type
                ? { backgroundColor: 'var(--primary)', color: '#fff', borderColor: 'var(--primary)' }
                : { backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)', borderColor: 'var(--border)' }"
            >{{ t.type }}</button>
          </div>

          <!-- 列表主体 -->
          <div v-if="historyLoading" class="flex-1 flex items-center justify-center py-10">
            <span class="text-sm" :style="{ color: 'var(--text-secondary)' }">加载中...</span>
          </div>

          <div v-else-if="historyList.length === 0" class="flex-1 flex items-center justify-center py-12 text-center">
            <div>
              <div class="text-3xl mb-2">🗂️</div>
              <p class="text-sm m-0" :style="{ color: 'var(--text-secondary)' }">
                {{ historyTypeFilter ? '该分类下暂无历史文书' : '暂无已保存的法律文书' }}
              </p>
            </div>
          </div>

          <div v-else class="flex-1 overflow-y-auto space-y-2.5">
            <div
              v-for="item in historyList"
              :key="item.id"
              @click="loadHistoryDocument(item.id)"
              class="p-3.5 rounded-xl border cursor-pointer transition-all hover:shadow-md"
              :style="activeDocId === item.id
                ? { backgroundColor: 'rgba(30,58,110,0.06)', borderColor: 'var(--primary)' }
                : { backgroundColor: 'var(--bg)', borderColor: 'var(--border)' }"
            >
              <div class="flex items-start justify-between gap-2 mb-1.5">
                <div class="font-semibold text-sm leading-snug" :style="{ color: 'var(--text)' }">
                  {{ item.title || '未命名文书' }}
                </div>
                <span
                  class="flex-shrink-0 text-xs px-2 py-0.5 rounded"
                  :style="{ backgroundColor: 'rgba(30,58,110,0.08)', color: 'var(--primary)' }"
                >{{ item.document_type || '文书' }}</span>
              </div>
              <p v-if="item.query_preview" class="text-xs line-clamp-2 m-0 mb-2 leading-relaxed" :style="{ color: 'var(--text-secondary)' }">
                {{ item.query_preview }}
              </p>
              <div class="flex items-center justify-between text-xs" :style="{ color: 'var(--text-muted)' }">
                <span style="font-family: Consolas, monospace;">{{ formatTime(item.created_at) }}</span>
                <div class="flex items-center gap-2">
                  <span class="font-medium" :style="{ color: 'var(--accent)' }">载入预览/编辑 →</span>
                  <button
                    @click="handleDeleteHistory(item.id, $event)"
                    class="px-2 py-0.5 rounded border cursor-pointer hover:opacity-80"
                    :style="{ borderColor: 'var(--border)', color: '#b91c1c', backgroundColor: 'var(--bg)' }"
                  >删除</button>
                </div>
              </div>
            </div>
          </div>

          <!-- 抽屉内分页 -->
          <div
            v-if="!historyLoading && filteredHistoryTotal > historyPageSize"
            class="flex items-center justify-between pt-4 mt-3 border-t text-xs"
            :style="{ borderColor: 'var(--border)' }"
          >
            <button
              @click="fetchHistory(historyPage - 1)"
              :disabled="historyPage <= 1"
              class="px-3 py-1.5 rounded-lg border cursor-pointer disabled:opacity-40 disabled:cursor-default"
              :style="{ color: 'var(--text)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >上一页</button>
            <span :style="{ color: 'var(--text-secondary)' }">第 {{ historyPage }} / {{ historyTotalPages }} 页</span>
            <button
              @click="fetchHistory(historyPage + 1)"
              :disabled="historyPage >= historyTotalPages"
              class="px-3 py-1.5 rounded-lg border cursor-pointer disabled:opacity-40 disabled:cursor-default"
              :style="{ color: 'var(--text)', borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }"
            >下一页</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style>
@keyframes spin {
  to { transform: rotate(360deg); }
}
@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
</style>
