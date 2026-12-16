<script setup>
import { computed, ref } from 'vue'
import { renderMarkdown } from '../../utils/markdown'

const props = defineProps({
  message: { type: Object, required: true },
  // 是否是正在接收内容的那条 AI 消息：只有它才显示闪烁光标
  streaming: { type: Boolean, default: false },
})

const isUser = computed(() => props.message.role === 'user')
const isAssistant = computed(() => props.message.role === 'assistant')

const renderedContent = computed(() => renderMarkdown(props.message.content))

// 有气泡但没有内容、且已经不在接收中：说明被中断或没有生成任何内容
const emptyHint = computed(() => (props.message.stopped ? '已停止生成，这段没有产生内容' : '没有生成内容'))

// AI 回答底部操作：目前只有「复制」能真正落地（重新生成 / 点赞点踩需要后端接口，暂未做）
const copied = ref(false)
async function copyContent() {
  try {
    await navigator.clipboard.writeText(props.message.content || '')
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch { /* 剪贴板不可用时静默 */ }
}
</script>

<template>
  <div class="flex gap-3 px-4 py-5" :class="{ 'flex-row-reverse': isUser }">
    <!-- 头像：方形（呼应品牌 logo），用户为金色 -->
    <div
      class="w-8 h-8 rounded-lg flex-shrink-0 flex items-center justify-center text-xs font-semibold text-white"
      :style="{ backgroundColor: isUser ? 'var(--accent)' : 'var(--primary)' }"
    >
      {{ isUser ? '我' : 'AI' }}
    </div>

    <!-- 内容区 -->
    <div class="max-w-[82%] min-w-0">
      <!-- 用户消息 -->
      <div
        v-if="isUser"
        class="px-4 py-2.5 rounded-2xl text-sm leading-relaxed"
        :style="{ backgroundColor: 'var(--primary)', color: '#fff', borderTopRightRadius: '4px' }"
      >
        {{ message.content }}
      </div>

      <!-- AI 消息 -->
      <div v-if="isAssistant" class="space-y-2">
        <!-- 已有内容 -->
        <div
          v-if="message.content"
          class="px-4 py-2.5 rounded-2xl text-sm leading-relaxed markdown-body"
          :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text)', borderTopLeftRadius: '4px' }"
        >
          <div v-html="renderedContent"></div>
        </div>
        <!-- 正在接收内容 -->
        <div
          v-else-if="streaming"
          class="px-4 py-2.5 rounded-2xl"
          :style="{ backgroundColor: 'var(--bg-secondary)', borderTopLeftRadius: '4px' }"
        >
          <span class="inline-block w-2 h-4 rounded" :style="{ backgroundColor: 'var(--text-secondary)' }" style="animation: blink 1s infinite;"></span>
        </div>
        <!-- 被中断 / 没有生成内容：给出文字说明，不能一直闪光标 -->
        <div
          v-else
          class="px-4 py-2.5 rounded-2xl text-xs"
          :style="{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text-secondary)' }"
        >
          {{ emptyHint }}
        </div>

        <!-- 操作行：复制（其余操作需后端支持，见组件注释） -->
        <div v-if="isAssistant && message.content && !streaming" class="flex gap-1 pl-1">
          <button
            @click="copyContent"
            class="inline-flex items-center gap-1 border-none bg-transparent text-xs cursor-pointer px-1.5 py-1 rounded-md transition-colors"
            :style="{ color: 'var(--text-muted)' }"
            @mouseenter="$event.currentTarget.style.color = 'var(--primary)'"
            @mouseleave="$event.currentTarget.style.color = 'var(--text-muted)'"
          >
            <svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 8h10v12H8zM6 16H4V4h10v2" />
            </svg>
            {{ copied ? '已复制' : '复制' }}
          </button>
        </div>

        <!-- 引用来源：编号卡（金号 + 标题 + 摘要），默认折叠 -->
        <div v-if="message.sources && message.sources.length > 0" class="px-1">
          <details class="text-xs" :style="{ color: 'var(--text-secondary)' }">
            <summary class="cursor-pointer font-medium">引用来源 ({{ message.sources.length }})</summary>
            <div class="mt-2 space-y-1.5">
              <div
                v-for="(src, i) in message.sources"
                :key="i"
                class="flex gap-2 p-2 rounded-lg transition-colors"
                :style="{ backgroundColor: 'var(--bg)', border: '1px solid var(--border)' }"
              >
                <span
                  class="flex-shrink-0 min-w-[18px] h-[18px] rounded flex items-center justify-center text-[11px] font-semibold"
                  :style="{ backgroundColor: 'rgba(201,168,76,0.18)', color: 'var(--accent)' }"
                >{{ i + 1 }}</span>
                <div class="min-w-0">
                  <div class="font-medium" :style="{ color: 'var(--text)' }">{{ src.title || `来源 ${i + 1}` }}</div>
                  <div v-if="src.content" class="mt-0.5 line-clamp-3">{{ src.content }}</div>
                </div>
              </div>
            </div>
          </details>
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
