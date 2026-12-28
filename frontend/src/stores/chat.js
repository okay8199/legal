import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import {
  getSessions,
  getMessages,
  deleteSession,
  updateSession,
  batchSessions,
  streamSendMessage,
} from '../api/chat'

export const useChatStore = defineStore('chat', () => {
  const sessions = ref([])
  const currentSessionId = ref(null)
  const messages = ref([])
  const isStreaming = ref(false)
  const abortController = ref(null)

  const currentSession = computed(() =>
    sessions.value.find((s) => s.session_id === currentSessionId.value) || null
  )

  async function loadSessions() {
    try {
      sessions.value = await getSessions()
    } catch {
      // 静默处理
    }
  }

  async function loadMessages(sessionId) {
    currentSessionId.value = sessionId
    messages.value = []
    try {
      // 引用来源随历史一起恢复（后端存在每条 AI 消息上；老消息没有则为空）
      messages.value = (await getMessages(sessionId)).map((m) => ({ ...m, sources: m.sources || [] }))
    } catch {
      // 静默处理
    }
  }

  function newSession() {
    currentSessionId.value = null
    messages.value = []
  }

  /**
   * 退出登录 / 切换账号时调用（见 stores/auth.js 的 saveAuth）。
   * 不清的话：下一个账号进咨询页会看到上一个账号的对话，
   * 发消息时还带着旧的会话 ID，被后端按「会话不存在」拒绝，一直提示发送失败。
   */
  function reset() {
    abortController.value?.()
    abortController.value = null
    sessions.value = []
    messages.value = []
    currentSessionId.value = null
    isStreaming.value = false
  }

  async function removeSession(sessionId) {
    try {
      await deleteSession(sessionId)
      sessions.value = sessions.value.filter((s) => s.session_id !== sessionId)
      if (currentSessionId.value === sessionId) {
        newSession()
      }
    } catch {
      // 静默处理
    }
  }

  function _patchLocalSession(updated) {
    if (!updated?.session_id) return
    const idx = sessions.value.findIndex((s) => s.session_id === updated.session_id)
    if (idx !== -1) {
      sessions.value[idx] = { ...sessions.value[idx], ...updated }
    }
  }

  async function renameSession(sessionId, title) {
    const updated = await updateSession(sessionId, { title })
    _patchLocalSession(updated)
    return updated
  }

  async function togglePinSession(sessionId, isPinned) {
    const updated = await updateSession(sessionId, { is_pinned: isPinned })
    _patchLocalSession(updated)
    return updated
  }

  async function toggleArchiveSession(sessionId, isArchived) {
    const updated = await updateSession(sessionId, { is_archived: isArchived })
    _patchLocalSession(updated)
    return updated
  }

  async function batchUpdateSessions(sessionIds, action) {
    if (!sessionIds || sessionIds.length === 0) return
    await batchSessions(sessionIds, action)
    if (action === 'delete' && sessionIds.includes(currentSessionId.value)) {
      newSession()
    }
    await loadSessions()
  }

  async function sendMessage(text) {
    if (isStreaming.value) return

    // 添加用户消息
    const userMsg = { role: 'user', content: text }
    messages.value.push(userMsg)

    // 创建占位的 AI 回复
    const aiMsg = { role: 'assistant', content: '', sources: [] }
    messages.value.push(aiMsg)
    const aiIdx = messages.value.length - 1  // 记录 AI 消息在数组中的索引

    isStreaming.value = true

    try {
      const { abort, stream } = streamSendMessage(text, currentSessionId.value)
      abortController.value = abort

      for await (const chunk of stream) {
        if (chunk.done) break
        // 通过数组索引取响应式对象再写回：流式期间若被重置 / 切换了会话，占位消息已不在列表里
        const target = messages.value[aiIdx]
        if (!target) break
        if (chunk.reset) {
          // 质检重生成：清空上一版答案，接收重生成后的第二版，避免两版拼接
          target.content = ''
          continue
        }
        if (chunk.content !== undefined) {
          target.content += chunk.content
        }
        if (chunk.sources) {
          target.sources = chunk.sources
        }
        if (chunk.session_id) {
          currentSessionId.value = chunk.session_id
        }
      }
    } catch (e) {
      const target = messages.value[aiIdx]
      if (target) {
        if (e.name !== 'AbortError') {
          target.content = '抱歉，消息发送失败，请重试。'
        } else if (!target.content) {
          // 还没收到内容就点了「停止」：界面显示说明文字，而不是一直闪光标
          target.stopped = true
        }
      }
    } finally {
      isStreaming.value = false
      abortController.value = null
      // 流结束后再刷新一次会话列表：会话记录和首轮消息此刻才入库，
      // 侧边栏的「新对话」标题由此换成真实的会话标题；被中断的请求不会留下空会话
      if (currentSessionId.value) {
        await loadSessions()
      }
    }

    return currentSessionId.value
  }

  function cancelStream() {
    // 这里存的是 streamSendMessage 返回的 abort 函数本身（不是 AbortController 实例），直接调用。
    // 原来写成 .abort() 会抛 TypeError，点「停止」没有任何反应
    if (abortController.value) {
      abortController.value()
      abortController.value = null
      isStreaming.value = false
    }
  }

  return {
    sessions,
    currentSessionId,
    messages,
    isStreaming,
    currentSession,
    loadSessions,
    loadMessages,
    newSession,
    reset,
    removeSession,
    renameSession,
    togglePinSession,
    toggleArchiveSession,
    batchUpdateSessions,
    sendMessage,
    cancelStream,
  }
})
