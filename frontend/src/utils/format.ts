/** 数值安全格式化：兼容 null、空串、字符串数字与 NaN/Infinity。 */
export function fmtNum(value: unknown, digits = 2): string {
  if (value == null || value === '') return '-'
  const n = Number(value)
  if (!Number.isFinite(n)) return '-'
  return n.toFixed(digits)
}

/** 百分比安全格式化（入参为 0~1 比率）。 */
export function fmtRate(rate: unknown, digits = 1): string {
  if (rate == null || rate === '') return '不判定'
  const n = Number(rate)
  if (!Number.isFinite(n)) return '不判定'
  return `${(n * 100).toFixed(digits)}%`
}
