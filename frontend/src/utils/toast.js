/**
 * 统一的轻提示时长。
 *
 * Element Plus 的 ElMessage 默认 3 秒，操作频繁时"绿条"会一直挂着，
 * 挡住下面的内容。这里在应用启动时统一改短：
 * - 成功 / 普通信息：2 秒（用户只需要确认"点到了"）
 * - 警告：2.6 秒（比成功多留一点阅读时间）
 * - 错误：3 秒（错误信息通常更长，需要看清）
 *
 * 单次调用仍然可以覆盖：`ElMessage.success({ message: 'x', duration: 5000 })`
 */
import { ElMessage } from 'element-plus'

const DEFAULT_DURATION = {
  success: 2000,
  info: 2000,
  warning: 2600,
  error: 3000
}

function wrap(kind, original) {
  return (options, ...rest) => {
    if (typeof options === 'string') {
      return original({ message: options, duration: DEFAULT_DURATION[kind] }, ...rest)
    }
    return original({ duration: DEFAULT_DURATION[kind], ...(options || {}) }, ...rest)
  }
}

let installed = false

export function installToastDefaults() {
  if (installed) return
  installed = true
  Object.entries(DEFAULT_DURATION).forEach(([kind, duration]) => {
    const original = ElMessage[kind]
    if (typeof original !== 'function') return
    const wrapped = wrap(kind, original)
    wrapped.duration = duration
    ElMessage[kind] = wrapped
  })
}
