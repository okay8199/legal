<script setup>
import { ref } from 'vue'
import { useChatStore } from '../../stores/chat'

const chat = useChatStore()
const input = ref('')

function send() {
  const text = input.value.trim()
  if (!text || chat.isStreaming) return
  input.value = ''
  chat.sendMessage(text)
}

function onKeydown(e) {
  // 输入法选词时按的回车不是发送：部分浏览器（如 Safari）此时 e.key 也是 Enter，
  // 不拦的话会把半截拼音直接发出去
  if (e.isComposing || e.keyCode === 229) return
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    send()
  }
}
</script>

<template>
  <div class="border-t px-4 pt-3.5 pb-2" :style="{ borderColor: 'var(--border)', backgroundColor: 'var(--bg)' }">
    <div class="flex items-end gap-3 max-w-3xl mx-auto">
      <textarea
        v-model="input"
        @keydown="onKeydown"
        :placeholder="chat.isStreaming ? 'AI 正在回复...' : '输入您的法律问题...'"
        :disabled="chat.isStreaming"
        rows="1"
        class="flex-1 px-4 py-2.5 rounded-xl border resize-none text-sm outline-none transition-colors"
        :style="{
          backgroundColor: 'var(--bg-secondary)',
          borderColor: 'var(--border)',
          color: 'var(--text)',
          maxHeight: '120px',
        }"
      ></textarea>
      <button
        v-if="chat.isStreaming"
        @click="chat.cancelStream()"
        class="px-4 py-2.5 rounded-xl text-sm font-medium text-white cursor-pointer"
        style="background-color: #ef4444;"
      >
        停止
      </button>
      <button
        v-else
        @click="send()"
        :disabled="!input.trim()"
        class="px-5 py-2.5 rounded-xl text-sm font-medium text-white transition-opacity disabled:opacity-40 cursor-pointer"
        :style="{ backgroundColor: 'var(--primary)' }"
      >
        发送
      </button>
    </div>
    <div class="max-w-3xl mx-auto mt-1.5 text-center text-[11px]" :style="{ color: 'var(--text-muted)' }">
      AI 回答仅供参考，重要决策请咨询执业律师 · Enter 发送，Shift+Enter 换行
    </div>
  </div>
</template>
