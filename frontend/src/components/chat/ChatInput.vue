<script setup>
import { ref, watch, nextTick } from 'vue'
import { useChatStore } from '../../stores/chat'
import { parseAttachment } from '../../api/chat'

const emit = defineEmits(['open-clarify', 'open-calc'])

const chat = useChatStore()
const input = ref('')
const textareaRef = ref(null)
const fileInputRef = ref(null)

// 附件解析状态
const attachment = ref(null) // { filename, text, charCount }
const uploading = ref(false)
const uploadError = ref('')

// 语音输入（Web Speech API）
const recording = ref(false)
let recognition = null

// 监听外部草稿回填（编辑重发 / 划词追问）
watch(
  () => chat.draftInput,
  async (val) => {
    if (!val) return
    input.value = val
    chat.setDraftInput('')
    await nextTick()
    textareaRef.value?.focus()
  }
)

function send() {
  const text = input.value.trim()
  if ((!text && !attachment.value) || chat.isStreaming || uploading.value) return
  const opts = attachment.value
    ? {
        attachmentName: attachment.value.filename,
        attachmentText: attachment.value.text,
        skipClarify: true,
      }
    : {}
  input.value = ''
  attachment.value = null
  uploadError.value = ''
  chat.sendMessage(text, opts)
}

function onKeydown(e) {
  if (e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    send()
  }
}

async function onFileChange(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  uploadError.value = ''
  uploading.value = true
  try {
    const data = await parseAttachment(file)
    attachment.value = {
      filename: data.filename,
      text: data.text,
      charCount: data.char_count,
    }
  } catch (err) {
    uploadError.value = err.response?.data?.detail || '文档解析失败，请确认格式为 PDF/DOCX/TXT'
  } finally {
    uploading.value = false
  }
}

function clearAttachment() {
  attachment.value = null
  uploadError.value = ''
}

function triggerFileSelect() {
  fileInputRef.value?.click()
}

function toggleVoice() {
  const SR = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)
  if (!SR) {
    uploadError.value = '当前浏览器暂不支持语音输入，建议使用 Chrome 或 Edge'
    setTimeout(() => { uploadError.value = '' }, 3000)
    return
  }
  if (recording.value) {
    recognition?.stop()
    recording.value = false
    return
  }
  recognition = new SR()
  recognition.lang = 'zh-CN'
  recognition.interimResults = false
  recognition.onresult = (event) => {
    const transcript = event.results?.[0]?.[0]?.transcript || ''
    if (transcript) {
      input.value = input.value ? `${input.value} ${transcript}` : transcript
    }
  }
  recognition.onerror = () => { recording.value = false }
  recognition.onend = () => { recording.value = false }
  recording.value = true
  recognition.start()
}

defineExpose({ triggerFileSelect })
</script>

<template>
  <div class="border-t px-4 pt-2.5 pb-2" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }">
    <div class="max-w-3xl mx-auto space-y-2">
      <!-- 精简工具栏：大白话/专业法条切换 + 理清案情 + 上传合同 + 计算器 -->
      <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div class="flex items-center gap-2">
          <span class="hidden sm:inline" :style="{ color: 'var(--text-muted)' }">回答风格</span>
          <div
            class="inline-flex p-0.5 rounded-full border"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
          >
            <button
              type="button"
              @click="chat.setAnswerStyle('plain')"
              class="px-2.5 py-0.5 rounded-full font-medium cursor-pointer transition-colors"
              :style="chat.answerStyle === 'plain'
                ? { backgroundColor: 'var(--primary)', color: '#fff' }
                : { color: 'var(--text-secondary)', backgroundColor: 'transparent' }"
            >
              大白话版
            </button>
            <button
              type="button"
              @click="chat.setAnswerStyle('pro')"
              class="px-2.5 py-0.5 rounded-full font-medium cursor-pointer transition-colors"
              :style="chat.answerStyle === 'pro'
                ? { backgroundColor: 'var(--primary)', color: '#fff' }
                : { color: 'var(--text-secondary)', backgroundColor: 'transparent' }"
            >
              专业法条版
            </button>
          </div>
        </div>

        <div class="flex items-center gap-1.5">
          <button
            type="button"
            @click="$emit('open-clarify')"
            class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border cursor-pointer transition-colors"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
            </svg>
            <span>理清案情</span>
          </button>

          <button
            type="button"
            @click="triggerFileSelect"
            :disabled="uploading"
            class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border cursor-pointer transition-colors disabled:opacity-50"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" />
            </svg>
            <span>{{ uploading ? '解析中...' : '上传合同' }}</span>
          </button>
          <input
            ref="fileInputRef"
            type="file"
            accept=".pdf,.docx,.txt,.md"
            class="hidden"
            @change="onFileChange"
          />

          <button
            type="button"
            @click="$emit('open-calc')"
            class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border cursor-pointer transition-colors"
            :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)', color: 'var(--text-secondary)' }"
          >
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 7h6m0 10v-3m-3 3h.01M9 17h.01M9 14h.01M12 14h.01M15 11h.01M12 11h.01M9 11h.01M7 21h10a2 2 0 002-2V5a2 2 0 00-2-2H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
            </svg>
            <span>法律计算器</span>
          </button>
        </div>
      </div>

      <!-- 附件预览或错误提示 -->
      <div
        v-if="attachment"
        class="flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs"
        :style="{ backgroundColor: 'rgba(30,58,110,0.06)', borderColor: 'var(--border)', color: 'var(--text)' }"
      >
        <svg class="w-3.5 h-3.5 flex-shrink-0" :style="{ color: 'var(--primary)' }" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
        </svg>
        <span class="font-medium truncate flex-1">{{ attachment.filename }}</span>
        <span class="text-[11px]" :style="{ color: 'var(--text-muted)' }">已解析（{{ attachment.charCount }} 字）</span>
        <button @click="clearAttachment" class="border-none bg-transparent cursor-pointer" :style="{ color: 'var(--text-muted)' }" title="移除附件">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>

      <div v-if="uploadError" class="text-xs px-1" style="color: var(--err);">{{ uploadError }}</div>

      <!-- 输入行 -->
      <div class="flex items-end gap-2.5">
        <div
          class="flex-1 flex items-end gap-1.5 px-3.5 py-2 rounded-xl border transition-colors"
          :style="{ backgroundColor: 'var(--bg-secondary)', borderColor: 'var(--border)' }"
        >
          <textarea
            ref="textareaRef"
            v-model="input"
            @keydown="onKeydown"
            :placeholder="chat.isStreaming ? 'AI 正在回复...' : (attachment ? '输入您想针对这份文档排查的问题（直接发送则全面排雷）...' : '描述您遇到的法律问题...')"
            :disabled="chat.isStreaming"
            rows="1"
            class="flex-1 bg-transparent resize-none text-sm outline-none leading-relaxed"
            :style="{ color: 'var(--text)', maxHeight: '120px' }"
          ></textarea>
          <button
            type="button"
            @click="toggleVoice"
            :disabled="chat.isStreaming"
            class="p-1.5 rounded-lg border-none bg-transparent cursor-pointer flex-shrink-0 transition-colors"
            :style="{ color: recording ? 'var(--err)' : 'var(--text-muted)' }"
            :title="recording ? '停止语音输入' : '语音输入'"
          >
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
            </svg>
          </button>
        </div>

        <button
          v-if="chat.isStreaming"
          @click="chat.cancelStream()"
          class="px-4 py-2.5 rounded-xl text-sm font-medium text-white cursor-pointer flex-shrink-0"
          style="background-color: #b91c1c;"
        >
          停止
        </button>
        <button
          v-else
          @click="send()"
          :disabled="(!input.trim() && !attachment) || uploading"
          class="px-5 py-2.5 rounded-xl text-sm font-medium text-white transition-opacity disabled:opacity-40 cursor-pointer flex-shrink-0"
          :style="{ backgroundColor: 'var(--primary)' }"
        >
          发送
        </button>
      </div>

      <div class="text-center text-[11px]" :style="{ color: 'var(--text-muted)' }">
        AI 回答仅供参考，重要决策请咨询执业律师 · 选中回答文字可大白话解释 · Enter 发送，Shift+Enter 换行
      </div>
    </div>
  </div>
</template>
