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
  // 回答风格：plain（大白话版）| pro（专业法条版）
  const answerStyle = ref(localStorage.getItem('chat_answer_style') || 'plain')
  // 待发送的草稿文本（用于「编辑重发」或「针对选中句追问」回填输入框）
  const draftInput = ref('')

  function setAnswerStyle(style) {
    answerStyle.value = style === 'pro' ? 'pro' : 'plain'
    localStorage.setItem('chat_answer_style', answerStyle.value)
  }

  function setDraftInput(text) {
    draftInput.value = text || ''
  }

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

  function _upsertStep(target, step) {
    if (!step || !step.label) return
    if (!Array.isArray(target.steps)) target.steps = []
    const idx = step.key ? target.steps.findIndex((s) => s.key === step.key) : -1
    if (idx !== -1) {
      target.steps[idx] = { ...target.steps[idx], ...step }
    } else {
      target.steps.push(step)
    }
  }

  async function sendMessage(text, options = {}) {
    if (isStreaming.value) return
    const cleanText = (text || '').trim()
    const hasAttachment = Boolean(options.attachmentText && options.attachmentName)
    if (!cleanText && !hasAttachment) return

    const displayUserText = hasAttachment
      ? `${cleanText || '请帮我排查这份文档中的潜在风险与霸王条款'}（已附文档：${options.attachmentName}）`
      : cleanText

    // 添加用户消息
    const userMsg = { role: 'user', content: displayUserText }
    messages.value.push(userMsg)

    // 创建占位的 AI 回复
    const aiMsg = {
      role: 'assistant',
      content: '',
      sources: [],
      steps: [],
      clarify: null,
      followups: [],
    }
    messages.value.push(aiMsg)
    const aiIdx = messages.value.length - 1  // 记录 AI 消息在数组中的索引

    isStreaming.value = true

    try {
      const { abort, stream } = streamSendMessage(cleanText, currentSessionId.value, {
        style: options.style || answerStyle.value,
        skipClarify: Boolean(options.skipClarify),
        attachmentName: options.attachmentName,
        attachmentText: options.attachmentText,
      })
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
        if (chunk.step) {
          _upsertStep(target, chunk.step)
        }
        if (chunk.clarify) {
          target.clarify = { ...chunk.clarify, submitted: false }
        }
        if (chunk.content !== undefined) {
          target.content += chunk.content
        }
        if (chunk.sources) {
          target.sources = chunk.sources
        }
        if (chunk.followups) {
          target.followups = chunk.followups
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
      const target = messages.value[aiIdx]
      if (target && Array.isArray(target.steps)) {
        target.steps = target.steps.map((s) => ({ ...s, status: 'done' }))
      }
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

  async function regenerateFromMessage(aiIndex) {
    if (isStreaming.value) return
    const targetMsg = messages.value[aiIndex]
    if (!targetMsg || targetMsg.role !== 'assistant') return

    // 找到该 AI 消息之前最近的一条用户提问
    let userText = ''
    for (let i = aiIndex - 1; i >= 0; i--) {
      if (messages.value[i]?.role === 'user' && messages.value[i].content) {
        userText = messages.value[i].content
        break
      }
    }
    if (!userText) return

    // 原地重新生成，不重复追加用户提问气泡
    targetMsg.content = ''
    targetMsg.sources = []
    targetMsg.steps = []
    targetMsg.clarify = null
    targetMsg.followups = []
    targetMsg.stopped = false

    isStreaming.value = true
    try {
      const { abort, stream } = streamSendMessage(userText, currentSessionId.value, {
        style: answerStyle.value,
        skipClarify: true,
        regenerate: true,
      })
      abortController.value = abort

      for await (const chunk of stream) {
        if (chunk.done) break
        const target = messages.value[aiIndex]
        if (!target) break
        if (chunk.reset) {
          target.content = ''
          continue
        }
        if (chunk.step) _upsertStep(target, chunk.step)
        if (chunk.content !== undefined) target.content += chunk.content
        if (chunk.sources) target.sources = chunk.sources
        if (chunk.followups) target.followups = chunk.followups
        if (chunk.session_id) currentSessionId.value = chunk.session_id
      }
    } catch (e) {
      const target = messages.value[aiIndex]
      if (target) {
        if (e.name !== 'AbortError') {
          target.content = '抱歉，重新生成失败，请重试。'
        } else if (!target.content) {
          target.stopped = true
        }
      }
    } finally {
      const target = messages.value[aiIndex]
      if (target && Array.isArray(target.steps)) {
        target.steps = target.steps.map((s) => ({ ...s, status: 'done' }))
      }
      isStreaming.value = false
      abortController.value = null
      if (currentSessionId.value) {
        await loadSessions()
      }
    }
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
    answerStyle,
    draftInput,
    setAnswerStyle,
    setDraftInput,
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
    regenerateFromMessage,
    cancelStream,
  }
})
