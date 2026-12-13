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

const INVISIBLE_CHAR_RE = /[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]/g
const CONTROL_CHAR_RE = /[\x00-\x1f\x7f]/
const MIDDLE_DOT_VARIANTS_RE = /[•・∙⋅]/g
const DIGIT_RE = /[0-9０-９]/
const STUDENT_ID_RE = /^[0-9]{7,8}$/
const CJK_NAME_RE =
  /^[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+(?:·[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+)*$/
const EN_NAME_RE = /^[A-Za-z]+(?:[ ·-][A-Za-z]+)*$/

export function sanitizeInvisibleText(raw: string | null | undefined): string {
  if (!raw) return ''
  return raw
    .replace(INVISIBLE_CHAR_RE, '')
    .replace(/[\u3000\u00a0]/g, ' ')
    .trim()
}

export function validatePersonName(
  raw: string,
  label = '姓名',
): { value: string; error: string | null } {
  const cleaned = sanitizeInvisibleText(raw)
    .replace(MIDDLE_DOT_VARIANTS_RE, '·')
    .replace(/ +/g, ' ')
  if (!cleaned) return { value: '', error: `${label}不能为空` }
  if (cleaned.includes(',') || cleaned.includes('，')) {
    return { value: cleaned, error: `${label}不能包含逗号分隔符` }
  }
  if (CONTROL_CHAR_RE.test(cleaned)) {
    return { value: cleaned, error: `${label}包含非法控制字符` }
  }
  if (DIGIT_RE.test(cleaned)) {
    return { value: cleaned, error: `${label}不能包含数字` }
  }
  if (cleaned.length < 2) {
    return { value: cleaned, error: `${label}长度至少为 2 个字符` }
  }
  if (cleaned.length > 32) {
    return { value: cleaned, error: `${label}长度不能超过 32 个字符` }
  }
  if (!CJK_NAME_RE.test(cleaned) && !EN_NAME_RE.test(cleaned)) {
    return {
      value: cleaned,
      error: `${label}格式不正确（仅限中英文姓名，不能含数字、空格或特殊符号）`,
    }
  }
  return { value: cleaned, error: null }
}

export function validateStudentId(
  raw: string,
  label = '学号',
): { value: string; error: string | null } {
  const cleaned = sanitizeInvisibleText(raw)
  if (!cleaned) return { value: '', error: `${label}不能为空` }
  if (cleaned.includes(',') || cleaned.includes('，')) {
    return { value: cleaned, error: `${label}不能包含逗号分隔符` }
  }
  if (CONTROL_CHAR_RE.test(cleaned) || !STUDENT_ID_RE.test(cleaned)) {
    return { value: cleaned, error: `${label}必须为 7 至 8 位纯数字` }
  }
  return { value: cleaned, error: null }
}

export function normalizeManualTicketNo(raw: string): { value: string; error: string | null } {
  const cleaned = sanitizeInvisibleText(raw).replace(/^(?:no\.?|#)\s*/i, '').trim()
  if (!cleaned) return { value: '', error: '票号不能为空' }
  if (!/^[0-9]{1,12}$/.test(cleaned) || Number(cleaned) <= 0) {
    return { value: cleaned, error: '票号必须为纯数字（如 86 或 0086，系统会自动补齐前导零）' }
  }
  return { value: cleaned, error: null }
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
