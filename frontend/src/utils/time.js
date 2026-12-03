// 时间显示统一按北京时间，避免"服务器给 UTC、浏览器按本地时区显示"造成 8 小时偏差。
const TZ = 'Asia/Shanghai'

export function fmtTime(iso) {
  if (!iso) return '-'
  return new Date(iso).toLocaleTimeString('zh-CN', {
    timeZone: TZ,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

export function fmtDateTime(iso) {
  if (!iso) return '-'
  const d = new Date(iso)
  return d.toLocaleString('zh-CN', {
    timeZone: TZ,
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

export function fmtDay(iso) {
  if (!iso) return '-'
  return new Date(iso).toLocaleDateString('zh-CN', {
    timeZone: TZ,
    month: '2-digit',
    day: '2-digit',
    weekday: 'short'
  })
}

export function todayISO() {
  return new Date().toLocaleDateString('sv-SE', { timeZone: TZ })
}

// 下周一 ~ 下周日（排课默认区间）
export function nextWeekRange() {
  const now = new Date()
  const local = new Date(now.toLocaleString('en-US', { timeZone: TZ }))
  const dow = local.getDay() === 0 ? 7 : local.getDay()
  const monday = new Date(local)
  monday.setDate(local.getDate() - dow + 1 + 7)
  const sunday = new Date(monday)
  sunday.setDate(monday.getDate() + 6)
  const iso = (d) => d.toLocaleDateString('sv-SE')
  return [iso(monday), iso(sunday)]
}
