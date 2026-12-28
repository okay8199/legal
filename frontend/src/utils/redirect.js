const DISALLOWED_REDIRECT_PATHS = new Set(['/login', '/register'])

/**
 * 提取查询参数中的单值字符串（兼容 Vue Router 同名参数产生数组的情况）
 */
export function extractQueryString(raw) {
  const candidate = Array.isArray(raw) ? raw[0] : raw
  return typeof candidate === 'string' ? candidate.trim() : ''
}

/**
 * 开放重定向（Open Redirect）严格同源校验：
 * 1. 仅接受单斜杠 `/` 开头的站内路径，拒绝 `//` 与 `/\`；
 * 2. 通过 new URL(candidate, origin) 校验解析后的 origin 与当前站点一致；
 * 3. 禁止回跳目标自身指向 `/login` 或 `/register`，防止循环跳转。
 */
export function resolveSafeRedirect(raw, fallback = '/chat') {
  const candidate = extractQueryString(raw)
  if (!candidate) return fallback
  if (!candidate.startsWith('/') || candidate.startsWith('//') || candidate.startsWith('/\\')) {
    return fallback
  }

  try {
    const baseOrigin =
      typeof window !== 'undefined' && window.location?.origin
        ? window.location.origin
        : 'http://localhost'
    const parsed = new URL(candidate, baseOrigin)
    if (parsed.origin !== baseOrigin) return fallback
    if (DISALLOWED_REDIRECT_PATHS.has(parsed.pathname)) return fallback
    return `${parsed.pathname}${parsed.search}${parsed.hash}`
  } catch {
    return fallback
  }
}
