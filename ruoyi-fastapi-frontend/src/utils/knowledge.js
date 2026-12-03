export const KNOWLEDGE_MAX_UPLOAD_BYTES = 10 * 1024 * 1024
export const KNOWLEDGE_FORMATS = ['.txt', '.md', '.pdf', '.docx']

export function validateKnowledgeFile(file, maximum = KNOWLEDGE_MAX_UPLOAD_BYTES, formats = KNOWLEDGE_FORMATS) {
  if (!file) return '请选择一份文档'
  const extension = '.' + String(file.name || '').split('.').pop().toLowerCase()
  if (!formats.includes(extension)) return '请选择 TXT、Markdown、PDF 或 DOCX 文档'
  if (!Number.isFinite(file.size) || file.size <= 0) return '文件为空，请选择有效文档'
  if (file.size > maximum) return `文档大小不能超过 ${Math.floor(maximum / 1024 / 1024)} MiB`
  return ''
}

export function validateKnowledgeMetadata(form) {
  for (const [key, label, maximum] of [['title', '文档标题', 160], ['doc_key', '文档编码', 80], ['revision', '版本号', 40], ['scope', '适用范围', 120]]) {
    if (typeof form[key] !== 'string' || !form[key].trim()) return `请填写${label}`
    if (form[key].trim().length > maximum) return `${label}不能超过${maximum}字`
  }
  return ''
}

export function knowledgeError(error) {
  const detail = error?.response?.data?.detail
  return typeof detail === 'string' ? detail : error?.message || '请求失败，请重试'
}

export function formatKnowledgeTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '时间无效' : new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false
  }).format(date)
}
