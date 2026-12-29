<script setup>
import { computed, ref, reactive, onBeforeUnmount } from 'vue'
import { renderMarkdown } from '../../utils/markdown'

const props = defineProps({
  message: { type: Object, required: true },
  index: { type: Number, required: true },
  isLast: { type: Boolean, default: false },
  streaming: { type: Boolean, default: false },
})

const emit = defineEmits([
  'regenerate',
  'edit-resend',
  'followup',
  'select-source',
  'submit-clarify',
  'skip-clarify',
  'open-calc',
  'open-doc',
])

const isUser = computed(() => props.message.role === 'user')
const isAssistant = computed(() => props.message.role === 'assistant')
const renderedContent = computed(() => renderMarkdown(props.message.content))
const emptyHint = computed(() => (props.message.stopped ? '已停止生成，这段没有产生内容' : '没有生成内容'))

const hasRunningStep = computed(() =>
  Array.isArray(props.message.steps) && props.message.steps.some((s) => s.status === 'running')
)

// 按回答内容判断是否需要展示法律计算器快捷入口，并匹配对应 Tab
const suggestedCalc = computed(() => {
  const text = props.message.content || ''
  if (!text) return null
  if (/经济补偿|补偿金|赔偿金|拖欠工资|辞退|裁员|N\+1|2N|解除劳动合同/.test(text)) {
    return { tab: 'n1', label: '算一下补偿金' }
  }
  if (/逾期利息|借款|欠条|借条|本金|LPR|民间借贷/.test(text)) {
    return { tab: 'interest', label: '算一下逾期利息' }
  }
  if (/诉讼费|案件受理费|起诉|立案|标的额/.test(text)) {
    return { tab: 'fee', label: '算一下诉讼费' }
  }
  return null
})

// 复制
const copied = ref(false)
async function copyContent() {
  try {
    await navigator.clipboard.writeText(props.message.content || '')
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch { /* 剪贴板不可用时静默 */ }
}

// 浏览器原生语音朗读（TTS）
const speaking = ref(false)
function toggleSpeak() {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
  if (speaking.value) {
    window.speechSynthesis.cancel()
    speaking.value = false
    return
  }
  window.speechSynthesis.cancel()
  const plain = (props.message.content || '').replace(/[#*`>\-\[\]]/g, '').trim()
  if (!plain) return
  const utter = new SpeechSynthesisUtterance(plain)
  utter.lang = 'zh-CN'
  utter.onend = () => { speaking.value = false }
  utter.onerror = () => { speaking.value = false }
  speaking.value = true
  window.speechSynthesis.speak(utter)
}

onBeforeUnmount(() => {
  if (speaking.value && typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
})

// 导出单条回答（Markdown）
function exportAnswer() {
  const text = props.message.content || ''
  if (!text) return
  const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = '法律咨询建议.md'
  a.click()
  URL.revokeObjectURL(url)
}

// 动态反问补全卡片交互状态
const clarifyAnswers = reactive({})
const clarifyExtra = ref('')

function isOptionSelected(qId, opt) {
  const cur = clarifyAnswers[qId]
  return Array.isArray(cur) ? cur.includes(opt) : cur === opt
}

function toggleClarifyOption(q, opt) {
  if (props.message.clarify?.submitted) return
  if (q.type === 'multi') {
    const arr = Array.isArray(clarifyAnswers[q.id]) ? [...clarifyAnswers[q.id]] : []
    const idx = arr.indexOf(opt)
    if (idx >= 0) arr.splice(idx, 1)
    else arr.push(opt)
    clarifyAnswers[q.id] = arr
  } else {
    clarifyAnswers[q.id] = opt
  }
}

function submitClarify() {
  const card = props.message.clarify
  if (!card || card.submitted) return
  card.submitted = true
  const parts = (card.questions || []).map((q) => {
    const val = clarifyAnswers[q.id]
    const ansText = Array.isArray(val) ? (val.join('、') || '暂不确定') : (val || '暂不确定')
    return `${q.label.replace(/^\d+\.\s*/, '')}：${ansText}`
  })
  if (clarifyExtra.value.trim()) {
    parts.push(`其他补充：${clarifyExtra.value.trim()}`)
  }
  const summaryText = parts.join('；')
  card.summaryText = summaryText
  emit('submit-clarify', `我已补充【${card.topic || '案情'}】信息：${summaryText}。请结合这些情况给我精准的法律分析和具体维权步骤。`)
}

function skipClarify() {
  const card = props.message.clarify
  if (!card || card.submitted) return
  card.submitted = true
  card.summaryText = '已跳过补充，按现有信息直接分析'
  emit('skip-clarify')
}
</script>

<template>
  <div class="flex gap-3 px-4 py-5 group/msg" :class="{ 'flex-row-reverse': isUser }">
    <!-- 头像 -->
    <div
      class="w-8 h-8 rounded-lg flex-shrink-0 flex items-center justify-center text-xs font-semibold text-white"
      :style="{ backgroundColor: isUser ? 'var(--accent)' : 'var(--primary)' }"
    >
      {{ isUser ? '我' : 'AI' }}
    </div>

    <!-- 内容区 -->
    <div class="max-w-[84%] min-w-0">
      <!-- 用户消息 -->
      <div v-if="isUser" class="space-y-1">
        <div
          class="px-4 py-2.5 rounded-2xl text-sm leading-relaxed whitespace-pre-wrap"
          :style="{ backgroundColor: 'var(--primary)', color: '#fff', borderTopRightRadius: '4px' }"
        >
          {{ message.content }}
        </div>
        <div class="flex justify-end opacity-0 group-hover/msg:opacity-100 transition-opacity pr-1">
          <button
            @click="$emit('edit-resend', message.content)"
            class="inline-flex items-center gap-1 border-none bg-transparent text-[11px] cursor-pointer"
            :style="{ color: 'var(--text-muted)' }"
          >
            <svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
            </svg>
            编辑重发
          </button>
        </div>
      </div>

      <!-- AI 消息 -->
      <div v-if="isAssistant" class="space-y-2.5">
        <!-- 思考与查案进度条（可折叠） -->
        <details
          v-if="message.steps && message.steps.length > 0"
          :open="streaming || hasRunningStep"
          class="rounded-xl border px-3 py-2 text-xs"
          :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
        >
          <summary class="cursor-pointer font-medium flex items-center gap-2 select-none list-none">
            <svg
              v-if="streaming || hasRunningStep"
              class="w-3.5 h-3.5 animate-spin flex-shrink-0"
              :style="{ color: 'var(--primary)' }"
              fill="none"
              viewBox="0 0 24 24"
            >
              <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="3"></circle>
              <path class="opacity-80" fill="currentColor" d="M4 12a8 8 0 018-8v3a5 5 0 00-5 5H4z"></path>
            </svg>
            <svg
              v-else
              class="w-3.5 h-3.5 flex-shrink-0"
              :style="{ color: 'var(--primary)' }"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
            </svg>
            <span :style="{ color: 'var(--text)' }">
              {{ streaming || hasRunningStep ? '正在检索判例与分析法条...' : `已完成法律推理与质检（${message.steps.length} 步）` }}
            </span>
          </summary>
          <div class="mt-2 pt-2 border-t space-y-1.5" :style="{ borderColor: 'var(--border)' }">
            <div
              v-for="(st, si) in message.steps"
              :key="st.key || si"
              class="flex items-center gap-2 text-[11px]"
            >
              <span
                class="w-1.5 h-1.5 rounded-full flex-shrink-0"
                :style="{ backgroundColor: st.status === 'running' ? 'var(--primary)' : 'var(--text-muted)' }"
              ></span>
              <span>{{ st.label }}</span>
            </div>
          </div>
        </details>

        <!-- 已有内容 -->
        <div
          v-if="message.content"
          class="ai-selectable px-4 py-3 rounded-2xl text-sm leading-relaxed markdown-body"
          :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text)', borderTopLeftRadius: '4px' }"
        >
          <div v-html="renderedContent"></div>

          <!-- AI 动态反问补全卡片（混合方案核心） -->
          <div
            v-if="message.clarify && message.clarify.questions && message.clarify.questions.length"
            class="mt-3 p-3.5 rounded-xl border text-xs space-y-3"
            :style="{ backgroundColor: 'var(--bg)', borderColor: message.clarify.submitted ? 'var(--border)' : 'var(--primary)' }"
          >
            <template v-if="message.clarify.submitted">
              <div class="flex items-center gap-1.5 font-medium" :style="{ color: 'var(--primary)' }">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" />
                </svg>
                <span>已补充案情要素（{{ message.clarify.topic || '案情确认' }}）</span>
              </div>
              <div v-if="message.clarify.summaryText" class="text-[11px] leading-relaxed" :style="{ color: 'var(--text-secondary)' }">
                {{ message.clarify.summaryText }}
              </div>
            </template>

            <template v-else>
              <div class="flex items-center justify-between gap-2">
                <span class="font-semibold" :style="{ color: 'var(--text)' }">
                  补充案情要素 · {{ message.clarify.topic || '精准分析' }}
                </span>
                <span class="text-[11px]" :style="{ color: 'var(--text-muted)' }">点选后获取针对性方案</span>
              </div>

              <div v-for="q in message.clarify.questions" :key="q.id" class="space-y-1.5">
                <div class="font-medium" :style="{ color: 'var(--text)' }">{{ q.label }}</div>
                <div class="flex flex-wrap gap-1.5">
                  <button
                    v-for="opt in q.options"
                    :key="opt"
                    type="button"
                    @click="toggleClarifyOption(q, opt)"
                    class="px-2.5 py-1 rounded-full border text-xs cursor-pointer transition-colors"
                    :style="isOptionSelected(q.id, opt)
                      ? { backgroundColor: 'var(--primary)', borderColor: 'var(--primary)', color: '#fff' }
                      : { backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
                  >
                    {{ opt }}
                  </button>
                </div>
              </div>

              <input
                v-model="clarifyExtra"
                type="text"
                placeholder="还有其他细节想补充？（选填，如金额、发生时间等）"
                class="w-full px-3 py-1.5 rounded-lg border text-xs outline-none"
                :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text)' }"
              />

              <div class="flex items-center justify-between pt-1">
                <button
                  type="button"
                  @click="skipClarify"
                  class="text-[11px] underline border-none bg-transparent cursor-pointer"
                  :style="{ color: 'var(--text-muted)' }"
                >
                  跳过，直接回答
                </button>
                <button
                  type="button"
                  @click="submitClarify"
                  class="px-3.5 py-1.5 rounded-lg text-xs font-medium text-white cursor-pointer"
                  :style="{ backgroundColor: 'var(--primary)' }"
                >
                  提交补充信息
                </button>
              </div>
            </template>
          </div>
        </div>

        <!-- 正在接收内容 -->
        <div
          v-else-if="streaming"
          class="px-4 py-2.5 rounded-2xl"
          :style="{ backgroundColor: 'var(--bg-secondary)', borderTopLeftRadius: '4px' }"
        >
          <span class="inline-block w-2 h-4 rounded" :style="{ backgroundColor: 'var(--text-secondary)' }" style="animation: blink 1s infinite;"></span>
        </div>

        <!-- 被中断 / 没有生成内容 -->
        <div
          v-else
          class="px-4 py-2.5 rounded-2xl text-xs"
          :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)' }"
        >
          {{ emptyHint }}
        </div>

        <!-- 站内联动快捷入口（仅在正常完整回答后展示） -->
        <div
          v-if="isAssistant && message.content && !streaming && !message.clarify"
          class="flex flex-wrap gap-2 pl-1"
        >
          <button
            @click="$emit('open-doc', message.content)"
            class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs cursor-pointer transition-colors"
            :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)', color: 'var(--primary)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
            <span>基于本案起草文书</span>
          </button>
          <button
            v-if="suggestedCalc"
            @click="$emit('open-calc', suggestedCalc.tab)"
            class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs cursor-pointer transition-colors"
            :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)', color: 'var(--text-secondary)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 7h6m0 10v-3m-3 3h.01M9 17h.01M9 14h.01M12 14h.01M15 11h.01M12 11h.01M9 11h.01M7 21h10a2 2 0 002-2V5a2 2 0 00-2-2H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
            </svg>
            <span>{{ suggestedCalc.label }}</span>
          </button>
        </div>

        <!-- 简洁操作行：复制 / 重新生成 / 朗读 / 导出（不含点赞与点踩） -->
        <div v-if="isAssistant && message.content && !streaming" class="flex flex-wrap gap-1 pl-1">
          <button
            @click="copyContent"
            class="inline-flex items-center gap-1 border-none bg-transparent text-xs cursor-pointer px-2 py-1 rounded-md transition-colors"
            :style="{ color: 'var(--text-muted)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
            </svg>
            <span>{{ copied ? '已复制' : '复制' }}</span>
          </button>

          <button
            @click="$emit('regenerate', index)"
            class="inline-flex items-center gap-1 border-none bg-transparent text-xs cursor-pointer px-2 py-1 rounded-md transition-colors"
            :style="{ color: 'var(--text-muted)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
            <span>重新生成</span>
          </button>

          <button
            @click="toggleSpeak"
            class="inline-flex items-center gap-1 border-none bg-transparent text-xs cursor-pointer px-2 py-1 rounded-md transition-colors"
            :style="{ color: speaking ? 'var(--primary)' : 'var(--text-muted)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
            </svg>
            <span>{{ speaking ? '停止朗读' : '朗读' }}</span>
          </button>

          <button
            @click="exportAnswer"
            class="inline-flex items-center gap-1 border-none bg-transparent text-xs cursor-pointer px-2 py-1 rounded-md transition-colors"
            :style="{ color: 'var(--text-muted)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
            </svg>
            <span>导出</span>
          </button>
        </div>

        <!-- 引用来源溯源：直接展示紧凑卡片（不再隐藏在折叠里），点击右侧抽屉看详情 -->
        <div v-if="message.sources && message.sources.length > 0" class="px-1 space-y-1.5">
          <div class="flex items-center gap-1.5 text-[11px] font-medium" :style="{ color: 'var(--text-muted)' }">
            <svg class="w-3.5 h-3.5" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" />
            </svg>
            <span>参考判例溯源（{{ message.sources.length }} 篇 · 点击查看详情）</span>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
            <div
              v-for="(src, i) in message.sources"
              :key="i"
              @click="$emit('select-source', src)"
              class="flex items-start gap-2 p-2.5 rounded-lg transition-colors cursor-pointer text-xs"
              :style="{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }"
              @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
              @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
            >
              <span
                class="flex-shrink-0 min-w-[18px] h-[18px] rounded flex items-center justify-center text-[11px] font-semibold mt-0.5"
                :style="{ backgroundColor: 'rgba(47,93,158,0.14)', color: 'var(--primary)' }"
              >{{ i + 1 }}</span>
              <div class="min-w-0 flex-1">
                <div class="font-medium truncate" :style="{ color: 'var(--text)' }">{{ src.title || `来源 ${i + 1}` }}</div>
                <div v-if="src.court || src.case_number" class="text-[11px] mt-0.5 truncate" :style="{ color: 'var(--text-muted)' }">
                  {{ [src.court, src.case_number].filter(Boolean).join(' · ') }}
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- 智能追问推荐（仅展示在最新一条 AI 回答末尾） -->
        <div
          v-if="isLast && !streaming && message.followups && message.followups.length > 0"
          class="pt-1.5 pl-1 space-y-1.5"
        >
          <div class="text-[11px] font-medium" :style="{ color: 'var(--text-muted)' }">下一步您可以这样问</div>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="fq in message.followups"
              :key="fq"
              @click="$emit('followup', fq)"
              class="px-3 py-1.5 rounded-full border text-xs cursor-pointer transition-colors"
              :style="{ backgroundColor: 'var(--bg)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
              @mouseenter="$event.currentTarget.style.borderColor = 'var(--primary)'"
              @mouseleave="$event.currentTarget.style.borderColor = 'var(--border)'"
            >
              {{ fq }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style>
@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
</style>
