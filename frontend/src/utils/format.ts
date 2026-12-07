const SHANGHAI_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

export function formatShanghaiDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return SHANGHAI_FORMATTER.format(d).replace(/\//g, '-')
}

export function toDatetimeLocalValue(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(d)
  const map: Record<string, string> = {}
  for (const p of parts) {
    map[p.type] = p.value
  }
  const hour = map.hour === '24' ? '00' : map.hour
  return `${map.year}-${map.month}-${map.day}T${hour}:${map.minute}`
}

export function fromDatetimeLocalToIso(localVal: string): string {
  if (!localVal) return ''
  return `${localVal}:00+08:00`
}

export function isWeChatBrowser(): boolean {
  if (typeof navigator === 'undefined') return false
  return /MicroMessenger/i.test(navigator.userAgent)
}

export function ticketStatusLabel(status: string): string {
  const map: Record<string, string> = {
    ACTIVE: '正常可用',
    CHECKED_IN: '已完成检票',
    PENDING_TRANSFER: '待对方接收',
    REVOKED: '已撤销失效',
  }
  return map[status] || status
}

export function transferStateLabel(state: string): string {
  const map: Record<string, string> = {
    PENDING: '待接收确认',
    ACCEPTED: '已完成接收',
    REJECTED: '接收方已拒绝',
    CANCELLED: '已取消转让',
    EXPIRED: '已超时失效',
  }
  return map[state] || state
}

export function mailStateLabel(state: string): string {
  const map: Record<string, string> = {
    DRAFT: '待管理员确认',
    QUEUED: '排队待发送',
    SENDING: '正在发送',
    SENT: 'SMTP已受理',
    RETRY_WAIT: '等待退避重试',
    FAILED: '发送失败',
  }
  return map[state] || state
}

export function mailKindLabel(kind: string): string {
  const map: Record<string, string> = {
    INITIAL_CREDENTIAL: '初始登录凭证',
    INVITE_EMAIL_CODE: '接收邮箱验证码',
    NEW_RECEIVER_CREDENTIAL: '新接收人建号凭证',
    RESET_CREDENTIAL: '重置登录凭证',
  }
  return map[kind] || kind
}

export function triggerBrowserDownload(url: string) {
  const link = document.createElement('a')
  link.href = url
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

export async function copyTextSafely(text: string): Promise<boolean> {
  if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // 回退至隐藏文本域复制方案，兼容部分手机内置浏览器
    }
  }
  if (typeof document === 'undefined') return false
  const ta = document.createElement('textarea')
  ta.value = text
  ta.setAttribute('readonly', 'true')
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  ta.style.left = '-9999px'
  document.body.appendChild(ta)
  ta.select()
  ta.setSelectionRange(0, text.length)
  let ok = false
  try {
    ok = document.execCommand('copy')
  } catch {
    ok = false
  }
  document.body.removeChild(ta)
  return ok
}
