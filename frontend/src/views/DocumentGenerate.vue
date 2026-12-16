<script setup>
import { ref, onMounted, computed } from 'vue'
import { getTemplates, streamGenerateDocument } from '../api/documents'
import { renderMarkdown } from '../utils/markdown'

const templates = ref([])
const selectedType = ref('')
const query = ref('')
// 补充参数：键值输入行（替代原"每行手打 键：值"的文本框，生成时直接组装成对象）
const kvParams = ref([{ k: '', v: '' }])
const isLoading = ref(false)
const isStreaming = ref(false)
const content = ref('')
const references = ref([])
const error = ref('')
const copied = ref(false)

const selectedTemplate = computed(() =>
  templates.value.find((t) => t.type === selectedType.value)
)

// 文书类型卡的图标：按类型名挑一个相近的线性图标
function iconFor(type = '') {
  if (type.includes('函')) return 'M3 8l9 6 9-6M3 8v10a2 2 0 002 2h14a2 2 0 002-2V8M3 8l2-4h14l2 4'
  if (type.includes('合同') || type.includes('协议')) return 'M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z'
  return 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z'
}

onMounted(async () => {
  try {
    templates.value = await getTemplates()
    if (templates.value.length > 0) {
      selectedType.value = templates.value[0].type
    }
  } catch {
    // 静默处理
  }
})

function addKvRow() {
  kvParams.value.push({ k: '', v: '' })
}

function removeKvRow(idx) {
  kvParams.value.splice(idx, 1)
  if (kvParams.value.length === 0) kvParams.value.push({ k: '', v: '' })
}

// 键值行 → 后端要的 params 对象（跳过没填完整的行）
function buildParams() {
  const params = {}
  for (const row of kvParams.value) {
    const k = row.k.trim()
    const v = row.v.trim()
    if (k && v) params[k] = v
  }
  return params
}

async function handleGenerate() {
  if (!query.value.trim()) {
    error.value = '请输入您的需求描述'
    return
  }

  error.value = ''
  content.value = ''
  references.value = []
  isLoading.value = true
  isStreaming.value = true

  try {
    const { stream } = streamGenerateDocument(selectedType.value, query.value, buildParams())
    for await (const chunk of stream) {
      if (chunk.done) break
      if (chunk.content !== undefined) {
        content.value += chunk.content
      }
      if (chunk.references) {
        references.value = chunk.references
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') {
      error.value = '生成失败，请重试'
    }
  } finally {
    isLoading.value = false
    isStreaming.value = false
  }
}

const renderedContent = computed(() => renderMarkdown(content.value))

async function copyContent() {
  try {
    await navigator.clipboard.writeText(content.value)
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch { /* 剪贴板不可用时静默 */ }
}

// 导出 Word：以 HTML 包裹生成 .doc（Word/WPS 均可打开），纯前端实现、零依赖
function exportWord() {
  const html = `<!DOCTYPE html><html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word"><head><meta charset="utf-8"><title>${selectedTemplate.value?.description || '法律文书'}</title></head><body style="font-family:宋体,SimSun,serif;font-size:14pt;line-height:2;">${renderedContent.value}</body></html>`
  const blob = new Blob(['\ufeff', html], { type: 'application/msword' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${selectedTemplate.value?.description || selectedType.value || '法律文书'}.doc`
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <div class="max-w-5xl mx-auto px-4 py-8">
    <h2 class="text-2xl font-bold mb-6" :style="{ color: 'var(--text)' }">法律文书生成</h2>

    <div class="grid md:grid-cols-10 gap-6 items-start">
      <!-- 左侧：分步表单 -->
      <div class="md:col-span-4 space-y-5">
        <div>
          <label class="block text-sm font-medium mb-2" :style="{ color: 'var(--text)' }">① 选择文书类型</label>
          <!-- 类型卡网格（替代原下拉框）：模板列表来自后端，图标按类型名匹配 -->
          <div v-if="templates.length > 0" class="grid grid-cols-3 gap-2">
            <div
              v-for="t in templates"
              :key="t.type"
              @click="selectedType = t.type"
              class="py-3 px-1 text-center rounded-lg cursor-pointer transition-all border"
              :style="selectedType === t.type
                ? { borderColor: 'var(--primary)', backgroundColor: 'rgba(26,54,93,0.05)' }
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
          <!-- 模板列表拉取失败时的兜底：保留下拉可用 -->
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
          <!-- 键值输入行（替代原"每行一个 原告：张三"的文本框） -->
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

        <div v-if="error" class="text-sm p-3 rounded-lg" style="color: #dc2626; background-color: rgba(220, 38, 38, 0.1);">
          {{ error }}
        </div>

        <button
          @click="handleGenerate"
          :disabled="isStreaming || !query.trim()"
          class="w-full py-2.5 rounded-lg text-white font-semibold text-sm transition-all disabled:opacity-50 cursor-pointer hover:shadow-lg"
          :style="{ backgroundColor: 'var(--accent)', boxShadow: '0 4px 14px rgba(201,168,76,0.35)' }"
        >
          <span v-if="isStreaming" class="inline-block w-3.5 h-3.5 mr-1 align-[-2px] border-2 border-white/40 border-t-white rounded-full" style="animation: spin 0.7s linear infinite"></span>
          {{ isStreaming ? '生成中...' : '生成文书' }}
        </button>
      </div>

      <!-- 右侧：A4 纸面预览 -->
      <div class="md:col-span-6 rounded-2xl border flex flex-col overflow-hidden min-h-[560px]" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }">
        <!-- 工具栏：文书名 + 字数 + 复制/导出 -->
        <div class="flex items-center justify-between px-4 py-2.5 border-b" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-secondary)' }">
          <span class="text-[13px] font-semibold" :style="{ color: 'var(--text)' }">
            {{ selectedTemplate?.description || selectedType || '文书预览' }}
          </span>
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
            <p class="text-sm m-0" :style="{ color: 'var(--text-secondary)' }">在左侧选择类型、描述需求后，点击"生成文书"</p>
            <p class="text-xs mt-1.5" :style="{ color: 'var(--text-muted)' }">右侧将以 A4 纸面样式实时预览，支持复制与导出</p>
          </div>
        </div>

        <!-- 生成内容：纸面样式 -->
        <div v-else class="flex-1 p-6 overflow-y-auto" :style="{ backgroundColor: 'var(--bg-tertiary)' }">
          <div
            class="max-w-xl mx-auto rounded p-8 md:p-12 min-h-[560px]"
            :style="{ backgroundColor: 'var(--bg)', boxShadow: 'var(--shadow-md)', fontSize: '14px', lineHeight: '2.1', color: 'var(--text)' }"
          >
            <div class="font-serif text-lg font-bold text-center tracking-[5px] mb-5">
              {{ selectedTemplate?.description || selectedType }}
            </div>
            <div class="markdown-body text-sm leading-loose" v-html="renderedContent"></div>
            <!-- 流式闪烁 -->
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
              v-for="(ref, i) in references"
              :key="i"
              class="flex gap-2 p-2 rounded-lg text-xs"
              :style="{ backgroundColor: 'var(--bg)', color: 'var(--text-secondary)' }"
            >
              <span
                class="flex-shrink-0 min-w-[18px] h-[18px] rounded flex items-center justify-center text-[11px] font-semibold"
                :style="{ backgroundColor: 'rgba(201,168,76,0.18)', color: 'var(--accent)' }"
              >{{ i + 1 }}</span>
              <div class="min-w-0">
                <b :style="{ color: 'var(--text)' }">{{ ref.title || `来源 ${i + 1}` }}</b>
                <div v-if="ref.content" class="mt-0.5">{{ ref.content.slice(0, 200) }}...</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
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
