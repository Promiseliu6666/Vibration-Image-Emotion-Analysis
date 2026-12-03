export function eventActions(event, userId, permissions) {
  if (!event) return []
  const can = permission => permissions.includes('*:*:*') || permissions.includes(permission)
  if (!can('industrial:process:list')) return []
  if (event.status === 'pending' && can('industrial:event:handle')) return ['claim']
  if (event.status === 'processing' && String(event.assignee_id) === String(userId) && can('industrial:event:handle')) return ['resolve']
  if (event.status === 'review' && String(event.assignee_id) !== String(userId) && can('industrial:event:review')) return ['close', 'return']
  return []
}

export function formatIndustrialTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '时间无效' : new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(date)
}
