import client from './client'

/**
 * 第一步：上传文档并执行多格式解析 + 正则抽取元数据 + 可选 AI 归纳要旨
 */
export async function parseKnowledgeFile(file, useAiSummary = true) {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('use_ai_summary', String(useAiSummary))
  const { data } = await client.post('/admin/knowledge/parse', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
  })
  return data
}

/**
 * 第二步：确认元数据与正文，写入 PostgreSQL + Chroma 向量库并热刷新 BM25
 */
export async function ingestKnowledge(payload) {
  const { data } = await client.post('/admin/knowledge/ingest', payload, {
    timeout: 120000,
  })
  return data
}

export async function listKnowledge(params = {}) {
  const { data } = await client.get('/admin/knowledge', { params })
  return data
}

export async function deleteKnowledge(caseId) {
  const { data } = await client.delete(`/admin/knowledge/${encodeURIComponent(caseId)}`)
  return data
}

export async function reindexKnowledge() {
  const { data } = await client.post('/admin/knowledge/reindex', {}, { timeout: 180000 })
  return data
}

export async function listUsers(params = {}) {
  const { data } = await client.get('/admin/users', { params })
  return data
}

export async function updateUserStatus(userId, isActivate) {
  const { data } = await client.patch(`/admin/users/${encodeURIComponent(userId)}/status`, {
    is_activate: isActivate,
  })
  return data
}
