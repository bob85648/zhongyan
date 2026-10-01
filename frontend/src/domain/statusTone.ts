/** Color supplements the visible status text; it never replaces it. */
export function statusTone(status: string): 'success' | 'warning' | 'danger' | 'info' | 'primary' {
  if (['COMPLETED', 'PUBLISHED', '成功', '完成'].includes(status)) return 'success'
  if (['FAILED', 'REJECTED', '失败'].includes(status)) return 'danger'
  if (['PAUSED', 'INTERRUPTED', '部分成功'].includes(status)) return 'warning'
  if (['RUNNING', 'PUBLISHING'].includes(status)) return 'primary'
  return 'info'
}
