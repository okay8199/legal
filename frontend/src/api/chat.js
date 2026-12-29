import client, { handleUnauthorized } from './client'

export async function getSessions() {
  const { data } = await client.get('/chat/sessions')
  return data.sessions
}

export async function getMessages(sessionId, limit = 50) {
  const { data } = await client.get(`/chat/sessions/${sessionId}/messages`, { params: { limit } })
  return data.messages
}

export async function deleteSession(sessionId) {
  const { data } = await client.delete(`/chat/sessions/${encodeURIComponent(sessionId)}`)
  return data
}

export async function updateSession(sessionId, payload) {
  const { data } = await client.patch(`/chat/sessions/${encodeURIComponent(sessionId)}`, payload)
  return data
}

export async function batchSessions(sessionIds, action) {
  const { data } = await client.post('/chat/sessions/batch', {
    session_ids: sessionIds,
    action,
  })
  return data
}

export async function parseAttachment(file) {
  const form = new FormData()
  form.append('file', file)
  const { data } = await client.post('/chat/parse-attachment', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

/**
 * 流式发送消息
 * 返回一个对象 { abort, stream }
 * stream 是一个 AsyncGenerator，yield { content } / { step } / { clarify } / { sources } / { followups } / { done: true }
 */
export function streamSendMessage(message, sessionId, options = {}) {
  const controller = new AbortController()

  async function* generate() {
    const payloadBody = {
      message,
      session_id: sessionId || null,
      style: options.style || 'plain',
      skip_clarify: Boolean(options.skipClarify),
      regenerate: Boolean(options.regenerate),
    }
    if (options.attachmentName && options.attachmentText) {
      payloadBody.attachment_name = options.attachmentName
      payloadBody.attachment_text = options.attachmentText
    }
    const response = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${localStorage.getItem('token')}`,
      },
      body: JSON.stringify(payloadBody),
      signal: controller.signal,
    })

    if (!response.ok) {
      // 流式接口走裸 fetch，不经过 axios 拦截器，401 与账号禁用 403 要在这里自己处理
      if (response.status === 401) {
        handleUnauthorized('expired')
      } else if (response.status === 403 && response.headers.get('X-Auth-Error') === 'ACCOUNT_DISABLED') {
        handleUnauthorized('disabled')
      }
      throw new Error(`HTTP ${response.status}`)
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || '' // 保留未完成的行

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed || !trimmed.startsWith('data: ')) continue
        const payload = trimmed.slice(6)
        if (payload === '[DONE]') {
          yield { done: true }
          return
        }
        try {
          const parsed = JSON.parse(payload)
          yield parsed
        } catch {
          // 忽略无法解析的数据
        }
      }
    }
  }

  return { abort: () => controller.abort(), stream: generate() }
}