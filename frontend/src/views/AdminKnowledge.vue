<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '../stores/auth'
import {
  parseKnowledgeFile,
  ingestKnowledge,
  listKnowledge,
  deleteKnowledge,
  reindexKnowledge,
  listUsers,
  updateUserStatus,
} from '../api/admin'

const auth = useAuthStore()
const activeTab = ref('knowledge') // 'knowledge' | 'users'

const ALLOWED_EXTS = ['.pdf', '.docx', '.txt', '.md']
const MAX_FILE_SIZE = 10 * 1024 * 1024
const caseTypeOptions = ['民事', '刑事', '行政', '劳动争议', '知识产权', '海事海商', '其他']

// ==================== Tab 1: 知识库管理状态 ====================
const selectedFile = ref(null)
const useAiSummary = ref(true)
const parsing = ref(false)
const ingesting = ref(false)
const reindexing = ref(false)
const uploadError = ref('')
const uploadSuccess = ref('')
const isDragging = ref(false)
const fileInputRef = ref(null)

// 解析预填后的表单状态
const parsedReady = ref(false)
const parseMeta = ref({
  source_filename: '',
  char_count: 0,
  estimated_chunks: 0,
  ai_summary_used: false,
})
const form = ref({
  title: '',
  case_number: '',
  court: '',
  case_type: '',
  judgment_date: '',
  lawsText: '',
  summary: '',
  content: '',
})

// 知识库列表状态
const docQuery = ref('')
const docTypeFilter = ref('')
const docList = ref([])
const docTotal = ref(0)
const docPage = ref(1)
const docPageSize = 10
const docLoading = ref(false)
const docTotalPages = computed(() => Math.max(1, Math.ceil(docTotal.value / docPageSize)))

// ==================== Tab 2: 用户管理状态 ====================
const userQuery = ref('')
const userStatusFilter = ref('') // '' | 'true' | 'false'
const userList = ref([])
const userTotal = ref(0)
const userPage = ref(1)
const userPageSize = 10
const userLoading = ref(false)
const userMsg = ref('')
const userErr = ref('')
const userTotalPages = computed(() => Math.max(1, Math.ceil(userTotal.value / userPageSize)))

function formatDateTime(iso) {
  if (!iso) return '-'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function validateAndPickFile(file) {
  uploadError.value = ''
  uploadSuccess.value = ''
  if (!file) return
  const lower = (file.name || '').toLowerCase()
  const okExt = ALLOWED_EXTS.some((ext) => lower.endsWith(ext))
  if (!okExt) {
    uploadError.value = '仅支持上传 .pdf、.docx、.txt、.md 格式文档'
    selectedFile.value = null
    return
  }
  if (file.size > MAX_FILE_SIZE) {
    uploadError.value = '文件体积超过 10MB 限制，请压缩或拆分后上传'
    selectedFile.value = null
    return
  }
  selectedFile.value = file
  parsedReady.value = false
}

function onFileChange(e) {
  validateAndPickFile(e.target.files?.[0])
}

function onDropFile(e) {
  isDragging.value = false
  validateAndPickFile(e.dataTransfer?.files?.[0])
}

function resetUploadForm() {
  selectedFile.value = null
  parsedReady.value = false
  uploadError.value = ''
  uploadSuccess.value = ''
  form.value = {
    title: '',
    case_number: '',
    court: '',
    case_type: '',
    judgment_date: '',
    lawsText: '',
    summary: '',
    content: '',
  }
  if (fileInputRef.value) fileInputRef.value.value = ''
}

async function handleParse() {
  if (!selectedFile.value) {
    uploadError.value = '请先选择一个法律文档文件'
    return
  }
  uploadError.value = ''
  uploadSuccess.value = ''
  parsing.value = true
  try {
    const data = await parseKnowledgeFile(selectedFile.value, useAiSummary.value)
    parseMeta.value = {
      source_filename: data.source_filename || selectedFile.value.name,
      char_count: data.char_count || 0,
      estimated_chunks: data.estimated_chunks || 0,
      ai_summary_used: !!data.ai_summary_used,
    }
    form.value = {
      title: data.title || '',
      case_number: data.case_number || '',
      court: data.court || '',
      case_type: data.case_type || '',
      judgment_date: data.judgment_date || '',
      lawsText: Array.isArray(data.laws) ? data.laws.join('\n') : '',
      summary: data.summary || '',
      content: data.content || '',
    }
    parsedReady.value = true
  } catch (e) {
    uploadError.value = e.response?.data?.detail || '文档解析失败，请检查文件格式'
  } finally {
    parsing.value = false
  }
}

async function handleIngest() {
  uploadError.value = ''
  uploadSuccess.value = ''
  if (!form.value.title.trim()) {
    uploadError.value = '请填写文档标题'
    return
  }
  if ((form.value.content || '').trim().length < 20) {
    uploadError.value = '文档正文不能少于 20 字'
    return
  }

  const laws = form.value.lawsText
    .split(/[\n,，、]+/)
    .map((x) => x.trim())
    .filter(Boolean)

  ingesting.value = true
  try {
    const saved = await ingestKnowledge({
      title: form.value.title.trim(),
      content: form.value.content.trim(),
      source_filename: parseMeta.value.source_filename || selectedFile.value?.name || null,
      case_number: form.value.case_number.trim() || null,
      court: form.value.court.trim() || null,
      case_type: form.value.case_type.trim() || null,
      judgment_date: form.value.judgment_date.trim() || null,
      summary: form.value.summary.trim() || null,
      laws,
    })
    resetUploadForm()
    uploadSuccess.value = `入库成功：「${saved.title}」已切分为 ${saved.chunk_count} 个向量分块写入 ChromaDB，并同步热刷新 BM25 索引（当前总分块数：${saved.bm25_total_chunks ?? '-'}）`
    await fetchKnowledgeList(1)
  } catch (e) {
    uploadError.value = e.response?.data?.detail || '写入知识库失败，请重试'
  } finally {
    ingesting.value = false
  }
}

async function fetchKnowledgeList(page = 1) {
  docLoading.value = true
  try {
    const params = {
      limit: docPageSize,
      offset: (page - 1) * docPageSize,
    }
    if (docQuery.value.trim()) params.q = docQuery.value.trim()
    if (docTypeFilter.value) params.case_type = docTypeFilter.value
    const data = await listKnowledge(params)
    docList.value = data.items || []
    docTotal.value = data.total ?? 0
    if (docList.value.length === 0 && docTotal.value > 0 && page > docTotalPages.value) {
      await fetchKnowledgeList(docTotalPages.value)
      return
    }
    docPage.value = page
  } catch (e) {
    uploadError.value = e.response?.data?.detail || '加载知识库列表失败'
  } finally {
    docLoading.value = false
  }
}

async function handleDeleteDoc(item) {
  if (!confirm(`确认从知识库及向量数据库中永久删除「${item.title}」？`)) return
  uploadError.value = ''
  uploadSuccess.value = ''
  try {
    await deleteKnowledge(item.id)
    uploadSuccess.value = `已删除「${item.title}」并清理对应向量分块`
    await fetchKnowledgeList(docPage.value)
  } catch (e) {
    uploadError.value = e.response?.data?.detail || '删除失败'
  }
}

async function handleReindex() {
  if (!confirm('确认按最新分块规则全量重建 Chroma 向量索引与 BM25 索引？')) return
  uploadError.value = ''
  uploadSuccess.value = ''
  reindexing.value = true
  try {
    const res = await reindexKnowledge()
    uploadSuccess.value = `全量重建索引完成：共处理 ${res.indexed_cases} 篇文档，生成 ${res.total_chunks} 个向量分块`
    await fetchKnowledgeList(docPage.value)
  } catch (e) {
    uploadError.value = e.response?.data?.detail || '重建索引失败'
  } finally {
    reindexing.value = false
  }
}

// ==================== 用户管理操作 ====================
async function fetchUserList(page = 1) {
  userLoading.value = true
  userErr.value = ''
  try {
    const params = {
      limit: userPageSize,
      offset: (page - 1) * userPageSize,
    }
    if (userQuery.value.trim()) params.q = userQuery.value.trim()
    if (userStatusFilter.value === 'true') params.is_activate = true
    if (userStatusFilter.value === 'false') params.is_activate = false
    const data = await listUsers(params)
    userList.value = data.users || []
    userTotal.value = data.total ?? 0
    userPage.value = page
  } catch (e) {
    userErr.value = e.response?.data?.detail || '加载用户列表失败'
  } finally {
    userLoading.value = false
  }
}

async function handleToggleUserStatus(u) {
  const nextState = !u.is_activate
  const actionLabel = nextState ? '启用' : '禁用'
  if (!confirm(`确认${actionLabel}用户「${u.username}（${u.nickname}）」？`)) return
  userMsg.value = ''
  userErr.value = ''
  try {
    const res = await updateUserStatus(u.id, nextState)
    u.is_activate = res.is_activate
    userMsg.value = `用户「${u.username}」${res.message}`
  } catch (e) {
    userErr.value = e.response?.data?.detail || `${actionLabel}用户失败`
  }
}

function switchTab(tab) {
  activeTab.value = tab
  if (tab === 'users' && userList.value.length === 0) {
    fetchUserList(1)
  }
}

onMounted(() => {
  fetchKnowledgeList(1)
})
</script>

<template>
  <div class="max-w-6xl mx-auto px-4 py-8 space-y-6">
    <!-- 页头 + 标签切换 -->
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold m-0" :style="{ color: 'var(--text)' }">管理后台</h2>
        <p class="text-xs mt-1 m-0" :style="{ color: 'var(--text-secondary)' }">
          知识库文档解析分块双写入库 · 系统用户状态管控
        </p>
      </div>
      <div
        class="inline-flex p-1 rounded-xl border"
        :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
      >
        <button
          @click="switchTab('knowledge')"
          class="px-4 py-1.5 rounded-lg text-sm font-medium cursor-pointer transition-all"
          :style="activeTab === 'knowledge'
            ? { backgroundColor: 'var(--primary)', color: '#fff' }
            : { backgroundColor: 'transparent', color: 'var(--text-secondary)' }"
        >
          知识库管理
        </button>
        <button
          @click="switchTab('users')"
          class="px-4 py-1.5 rounded-lg text-sm font-medium cursor-pointer transition-all"
          :style="activeTab === 'users'
            ? { backgroundColor: 'var(--primary)', color: '#fff' }
            : { backgroundColor: 'transparent', color: 'var(--text-secondary)' }"
        >
          用户管理
        </button>
      </div>
    </div>

    <!-- ==================== TAB 1：知识库管理 ==================== -->
    <template v-if="activeTab === 'knowledge'">
      <!-- 上半区：两步式文档解析预填与双写入库 -->
      <div
        class="p-6 rounded-2xl border space-y-5"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-sm)' }"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-base font-bold m-0" :style="{ color: 'var(--text)' }">上传法律文档入库</h3>
            <p class="text-xs mt-0.5 m-0" :style="{ color: 'var(--text-secondary)' }">
              支持 PDF / DOCX / TXT / MD（≤10MB）· 先正则与可选 AI 提取元数据，核验后再双写 PostgreSQL 与 ChromaDB
            </p>
          </div>
          <label class="inline-flex items-center gap-2 text-xs cursor-pointer select-none" :style="{ color: 'var(--text-secondary)' }">
            <input type="checkbox" v-model="useAiSummary" class="accent-[#1e3a6e]" />
            <span>同时用 AI 自动归纳裁判要旨/核心摘要</span>
          </label>
        </div>

        <!-- 拖拽/选择文件区 -->
        <div
          @dragover.prevent="isDragging = true"
          @dragleave.prevent="isDragging = false"
          @drop.prevent="onDropFile"
          @click="fileInputRef?.click()"
          class="rounded-xl border-2 border-dashed p-6 text-center cursor-pointer transition-colors"
          :style="{
            borderColor: isDragging ? 'var(--primary)' : 'var(--border)',
            backgroundColor: isDragging ? 'rgba(30,58,110,0.05)' : 'var(--bg-secondary)',
          }"
        >
          <input
            ref="fileInputRef"
            type="file"
            accept=".pdf,.docx,.txt,.md"
            class="hidden"
            @change="onFileChange"
          />
          <div class="text-sm font-medium" :style="{ color: 'var(--text)' }">
            {{ selectedFile ? `已选择：${selectedFile.name}（${(selectedFile.size / 1024).toFixed(1)} KB）` : '点击选择或拖拽法律文档到此处' }}
          </div>
          <div class="text-xs mt-1" :style="{ color: 'var(--text-muted)' }">
            支持 .pdf、.docx、.txt、.md 格式（纯文本解析，扫描图片版 PDF 暂不支持 OCR）
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-3">
          <button
            @click="handleParse"
            :disabled="!selectedFile || parsing"
            class="px-5 py-2 rounded-lg text-white text-sm font-semibold cursor-pointer disabled:opacity-50"
            :style="{ background: 'var(--grad)' }"
          >
            {{ parsing ? '正在解析提取元数据...' : '① 解析提取元数据' }}
          </button>
          <button
            v-if="selectedFile || parsedReady"
            @click="resetUploadForm"
            class="px-4 py-2 rounded-lg border text-sm cursor-pointer"
            :style="{ borderColor: 'var(--border)', color: 'var(--text-secondary)', backgroundColor: 'var(--bg)' }"
          >
            重置
          </button>
        </div>

        <div v-if="uploadError" class="text-xs p-3 rounded-lg" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
          {{ uploadError }}
        </div>
        <div v-if="uploadSuccess" class="text-xs p-3 rounded-lg" style="color: #0e7c5f; background-color: rgba(14, 124, 95, 0.1);">
          {{ uploadSuccess }}
        </div>

        <!-- 第二步：解析预填核验表单 -->
        <div
          v-if="parsedReady"
          class="pt-5 border-t space-y-4"
          :style="{ borderColor: 'var(--border)' }"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="text-sm font-semibold" :style="{ color: 'var(--text)' }">② 核验提取结果并确认入库</div>
            <div class="flex flex-wrap items-center gap-2 text-xs">
              <span class="px-2.5 py-0.5 rounded-full" :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)' }">
                正文 {{ parseMeta.char_count }} 字
              </span>
              <span class="px-2.5 py-0.5 rounded-full" :style="{ backgroundColor: 'rgba(30,58,110,0.08)', color: 'var(--primary)' }">
                预计切分 {{ parseMeta.estimated_chunks }} 个向量分块
              </span>
              <span
                class="px-2.5 py-0.5 rounded-full"
                :style="parseMeta.ai_summary_used
                  ? { backgroundColor: 'rgba(14,124,95,0.12)', color: '#0e7c5f' }
                  : { backgroundColor: 'var(--bg-secondary)', color: 'var(--text-muted)' }"
              >
                {{ parseMeta.ai_summary_used ? '摘要来源：AI 归纳' : '摘要来源：规则提取' }}
              </span>
            </div>
          </div>

          <div class="grid md:grid-cols-2 gap-4">
            <div class="md:col-span-2">
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">文档标题 <span class="text-red-500">*</span></label>
              <input
                v-model="form.title"
                type="text"
                class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
            </div>

            <div>
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">案号</label>
              <input
                v-model="form.case_number"
                type="text"
                placeholder="如：（2023）京0105民初12345号"
                class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
            </div>

            <div>
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">案件类型</label>
              <select
                v-model="form.case_type"
                class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              >
                <option value="">未分类</option>
                <option v-for="t in caseTypeOptions" :key="t" :value="t">{{ t }}</option>
              </select>
            </div>

            <div>
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">审理法院 / 仲裁机构</label>
              <input
                v-model="form.court"
                type="text"
                placeholder="如：北京市朝阳区人民法院"
                class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
            </div>

            <div>
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">裁判日期（YYYY-MM-DD）</label>
              <input
                v-model="form.judgment_date"
                type="text"
                placeholder="如：2023-06-15"
                class="w-full px-3 py-2 rounded-lg border text-sm outline-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />
            </div>

            <div class="md:col-span-2">
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">引用法条（每行一条或用顿号/逗号分隔）</label>
              <textarea
                v-model="form.lawsText"
                rows="2"
                placeholder="如：《中华人民共和国民法典》第七百一十二条"
                class="w-full px-3 py-2 rounded-lg border text-xs outline-none resize-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              ></textarea>
            </div>

            <div class="md:col-span-2">
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">裁判要旨 / 文档摘要</label>
              <textarea
                v-model="form.summary"
                rows="3"
                class="w-full px-3 py-2 rounded-lg border text-sm outline-none resize-none"
                :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
              ></textarea>
            </div>

            <div class="md:col-span-2">
              <label class="block text-xs font-medium mb-1" :style="{ color: 'var(--text)' }">解析正文（将自动切分为 380 字分块进行向量嵌入）</label>
              <textarea
                v-model="form.content"
                rows="5"
                class="w-full px-3 py-2 rounded-lg border text-xs leading-relaxed outline-none"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
              ></textarea>
            </div>
          </div>

          <div class="flex justify-end gap-3">
            <button
              @click="handleIngest"
              :disabled="ingesting"
              class="px-6 py-2.5 rounded-lg text-white text-sm font-semibold cursor-pointer disabled:opacity-50"
              :style="{ background: 'var(--grad)', boxShadow: '0 4px 14px rgba(30,58,110,0.3)' }"
            >
              {{ ingesting ? '正在向量嵌入并入库...' : '② 确认入库并热刷新索引' }}
            </button>
          </div>
        </div>
      </div>

      <!-- 下半区：已入库文档列表 -->
      <div
        class="p-6 rounded-2xl border space-y-4"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-sm)' }"
      >
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <h3 class="text-base font-bold m-0" :style="{ color: 'var(--text)' }">知识库文档列表</h3>
            <span class="text-xs px-2 py-0.5 rounded-full" :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)', fontFamily: 'Consolas, monospace' }">
              共 {{ docTotal }} 篇
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <input
              v-model="docQuery"
              @keydown.enter="fetchKnowledgeList(1)"
              type="text"
              placeholder="搜索标题/案号/文件名"
              class="px-3 py-1.5 rounded-lg border text-xs outline-none w-48"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
            <select
              v-model="docTypeFilter"
              @change="fetchKnowledgeList(1)"
              class="px-2.5 py-1.5 rounded-lg border text-xs outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            >
              <option value="">全部类型</option>
              <option v-for="t in caseTypeOptions" :key="t" :value="t">{{ t }}</option>
            </select>
            <button
              @click="fetchKnowledgeList(1)"
              class="px-3 py-1.5 rounded-lg text-white text-xs font-medium cursor-pointer"
              :style="{ backgroundColor: 'var(--primary)' }"
            >搜索</button>
            <button
              @click="handleReindex"
              :disabled="reindexing"
              class="px-3 py-1.5 rounded-lg border text-xs font-medium cursor-pointer disabled:opacity-50"
              :style="{ borderColor: 'var(--primary)', color: 'var(--primary)', backgroundColor: 'var(--bg)' }"
            >{{ reindexing ? '重建中...' : '全量重建索引' }}</button>
          </div>
        </div>

        <div v-if="docLoading" class="text-center py-10 text-sm" :style="{ color: 'var(--text-secondary)' }">加载中...</div>
        <div v-else-if="docList.length === 0" class="text-center py-10 text-sm" :style="{ color: 'var(--text-secondary)' }">暂无知识库文档</div>
        <div v-else class="space-y-2.5">
          <div
            v-for="item in docList"
            :key="item.id"
            class="p-4 rounded-xl border flex flex-wrap items-start justify-between gap-3"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
          >
            <div class="min-w-0 flex-1 space-y-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-semibold text-sm" :style="{ color: 'var(--text)' }">{{ item.title }}</span>
                <span
                  v-if="item.case_type"
                  class="text-[11px] px-2 py-0.5 rounded"
                  :style="{ backgroundColor: 'rgba(30,58,110,0.08)', color: 'var(--primary)' }"
                >{{ item.case_type }}</span>
                <span
                  class="text-[11px] px-2 py-0.5 rounded"
                  style="background-color: rgba(14,124,95,0.12); color: #0e7c5f; font-family: Consolas, monospace;"
                >{{ item.chunk_count }} 块向量</span>
              </div>
              <div class="flex flex-wrap gap-x-4 gap-y-1 text-xs" :style="{ color: 'var(--text-muted)' }">
                <span v-if="item.case_number" style="font-family: Consolas, monospace;">案号：{{ item.case_number }}</span>
                <span v-if="item.court">{{ item.court }}</span>
                <span v-if="item.judgment_date">{{ item.judgment_date }}</span>
                <span v-if="item.source_filename">源文件：{{ item.source_filename }}</span>
                <span>入库：{{ formatDateTime(item.created_at) }}</span>
              </div>
              <p v-if="item.summary" class="text-xs m-0 line-clamp-2 leading-relaxed" :style="{ color: 'var(--text-secondary)' }">
                {{ item.summary }}
              </p>
            </div>
            <button
              @click="handleDeleteDoc(item)"
              class="px-3 py-1.5 rounded-lg border text-xs cursor-pointer flex-shrink-0 hover:opacity-80"
              style="border-color: rgba(185,28,28,0.3); color: #b91c1c; background-color: var(--bg);"
            >删除</button>
          </div>
        </div>

        <div v-if="!docLoading && docTotal > docPageSize" class="flex items-center justify-center gap-4 pt-2 text-xs">
          <button
            @click="fetchKnowledgeList(docPage - 1)"
            :disabled="docPage <= 1"
            class="px-3 py-1.5 rounded-lg border cursor-pointer disabled:opacity-40"
            :style="{ borderColor: 'var(--border)', color: 'var(--text)', backgroundColor: 'var(--bg)' }"
          >上一页</button>
          <span :style="{ color: 'var(--text-secondary)' }">第 {{ docPage }} / {{ docTotalPages }} 页</span>
          <button
            @click="fetchKnowledgeList(docPage + 1)"
            :disabled="docPage >= docTotalPages"
            class="px-3 py-1.5 rounded-lg border cursor-pointer disabled:opacity-40"
            :style="{ borderColor: 'var(--border)', color: 'var(--text)', backgroundColor: 'var(--bg)' }"
          >下一页</button>
        </div>
      </div>
    </template>

    <!-- ==================== TAB 2：用户管理 ==================== -->
    <template v-else>
      <div
        class="p-6 rounded-2xl border space-y-4"
        :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', boxShadow: 'var(--shadow-sm)' }"
      >
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <h3 class="text-base font-bold m-0" :style="{ color: 'var(--text)' }">系统用户列表</h3>
            <span class="text-xs px-2 py-0.5 rounded-full" :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)', fontFamily: 'Consolas, monospace' }">
              共 {{ userTotal }} 人
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <input
              v-model="userQuery"
              @keydown.enter="fetchUserList(1)"
              type="text"
              placeholder="搜索用户名/昵称/邮箱"
              class="px-3 py-1.5 rounded-lg border text-xs outline-none w-52"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            />
            <select
              v-model="userStatusFilter"
              @change="fetchUserList(1)"
              class="px-2.5 py-1.5 rounded-lg border text-xs outline-none"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text)' }"
            >
              <option value="">全部状态</option>
              <option value="true">正常启用</option>
              <option value="false">已禁用</option>
            </select>
            <button
              @click="fetchUserList(1)"
              class="px-3 py-1.5 rounded-lg text-white text-xs font-medium cursor-pointer"
              :style="{ backgroundColor: 'var(--primary)' }"
            >搜索</button>
          </div>
        </div>

        <div v-if="userErr" class="text-xs p-3 rounded-lg" style="color: #b91c1c; background-color: rgba(185, 28, 28, 0.08);">
          {{ userErr }}
        </div>
        <div v-if="userMsg" class="text-xs p-3 rounded-lg" style="color: #0e7c5f; background-color: rgba(14, 124, 95, 0.1);">
          {{ userMsg }}
        </div>

        <div v-if="userLoading" class="text-center py-10 text-sm" :style="{ color: 'var(--text-secondary)' }">加载中...</div>
        <div v-else-if="userList.length === 0" class="text-center py-10 text-sm" :style="{ color: 'var(--text-secondary)' }">未找到匹配用户</div>
        <div v-else class="overflow-x-auto">
          <table class="w-full text-left border-collapse text-sm">
            <thead>
              <tr class="border-b text-xs" :style="{ borderColor: 'var(--border)', color: 'var(--text-muted)' }">
                <th class="py-2.5 px-3 font-medium">用户名 / 昵称</th>
                <th class="py-2.5 px-3 font-medium">邮箱</th>
                <th class="py-2.5 px-3 font-medium">角色</th>
                <th class="py-2.5 px-3 font-medium">账号状态</th>
                <th class="py-2.5 px-3 font-medium">注册时间</th>
                <th class="py-2.5 px-3 font-medium text-right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="u in userList"
                :key="u.id"
                class="border-b"
                :style="{ borderColor: 'var(--border)' }"
              >
                <td class="py-3 px-3">
                  <div class="font-medium text-sm" :style="{ color: 'var(--text)' }">{{ u.nickname || u.username }}</div>
                  <div class="text-xs" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">@{{ u.username }}</div>
                </td>
                <td class="py-3 px-3 text-xs" :style="{ color: 'var(--text-secondary)' }">{{ u.email }}</td>
                <td class="py-3 px-3">
                  <span
                    class="text-xs px-2 py-0.5 rounded-full font-medium"
                    :style="u.role === 'admin'
                      ? { backgroundColor: 'rgba(30,58,110,0.12)', color: 'var(--primary)' }
                      : { backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)' }"
                  >{{ u.role === 'admin' ? '管理员' : '普通用户' }}</span>
                </td>
                <td class="py-3 px-3">
                  <span
                    class="text-xs px-2 py-0.5 rounded-full font-medium"
                    :style="u.is_activate
                      ? { backgroundColor: 'rgba(14,124,95,0.12)', color: '#0e7c5f' }
                      : { backgroundColor: 'rgba(185,28,28,0.1)', color: '#b91c1c' }"
                  >{{ u.is_activate ? '● 正常' : '● 已禁用' }}</span>
                </td>
                <td class="py-3 px-3 text-xs" :style="{ color: 'var(--text-muted)', fontFamily: 'Consolas, monospace' }">
                  {{ formatDateTime(u.created_at) }}
                </td>
                <td class="py-3 px-3 text-right">
                  <span
                    v-if="u.username === auth.username"
                    class="text-xs"
                    :style="{ color: 'var(--text-muted)' }"
                  >当前账号</span>
                  <button
                    v-else
                    @click="handleToggleUserStatus(u)"
                    class="px-3 py-1 rounded-lg border text-xs font-medium cursor-pointer hover:opacity-80"
                    :style="u.is_activate
                      ? { borderColor: 'rgba(185,28,28,0.35)', color: '#b91c1c', backgroundColor: 'var(--bg)' }
                      : { borderColor: 'rgba(14,124,95,0.35)', color: '#0e7c5f', backgroundColor: 'var(--bg)' }"
                  >
                    {{ u.is_activate ? '禁用账号' : '恢复启用' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="!userLoading && userTotal > userPageSize" class="flex items-center justify-center gap-4 pt-2 text-xs">
          <button
            @click="fetchUserList(userPage - 1)"
            :disabled="userPage <= 1"
            class="px-3 py-1.5 rounded-lg border cursor-pointer disabled:opacity-40"
            :style="{ borderColor: 'var(--border)', color: 'var(--text)', backgroundColor: 'var(--bg)' }"
          >上一页</button>
          <span :style="{ color: 'var(--text-secondary)' }">第 {{ userPage }} / {{ userTotalPages }} 页</span>
          <button
            @click="fetchUserList(userPage + 1)"
            :disabled="userPage >= userTotalPages"
            class="px-3 py-1.5 rounded-lg border cursor-pointer disabled:opacity-40"
            :style="{ borderColor: 'var(--border)', color: 'var(--text)', backgroundColor: 'var(--bg)' }"
          >下一页</button>
        </div>
      </div>
    </template>
  </div>
</template>
