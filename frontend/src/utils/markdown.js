import DOMPurify from 'dompurify'
import { marked } from 'marked'

/**
 * 把 Markdown 渲染成可以安全插入页面的 HTML。
 *
 * marked 本身不做任何过滤：script 标签、带 onerror 的图片、javascript: 链接都会原样输出。
 * 回答内容来自模型和案例库，交给 v-html 之前必须先消毒。
 */
export function renderMarkdown(text) {
  if (!text) return ''
  return DOMPurify.sanitize(marked(String(text), { breaks: true }))
}
