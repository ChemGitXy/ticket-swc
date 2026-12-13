<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import jsQR from 'jsqr'
import {
  formatShanghaiDateTime,
  normalizeManualTicketNo,
  sanitizeInvisibleText,
  validateStudentId,
} from '@/utils/format'
import {
  ScanLine,
  Camera,
  CameraOff,
  SwitchCamera,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  LogOut,
  Keyboard,
  RefreshCw,
  Volume2,
  VolumeX,
} from 'lucide-vue-next'

interface CheckinStats {
  valid_tickets_count: number
  checked_in_count: number
  unchecked_count: number
}

interface RecentLog {
  ticket_no: string
  name: string
  student_id: string
  checked_in_at: string | null
  checked_in_by: string
}

interface CheckinMeData {
  authenticated: boolean
  role?: 'STAFF' | 'ADMIN'
  operator_name?: string
  csrf_token?: string
  event_title: string
  checkin_enabled: boolean
  passcode_configured?: boolean
  stats?: CheckinStats
  recent_logs?: RecentLog[]
}

interface VerifyResponse {
  result: string
  message: string
  ticket: {
    ticket_id: string
    ticket_no: string
    name: string
    student_id: string
    checked_in_at: string | null
    checked_in_by: string
  } | null
  stats: CheckinStats
}

const loading = ref(true)
const authenticated = ref(false)
const role = ref<'STAFF' | 'ADMIN' | ''>('')
const operatorName = ref('')
const csrfToken = ref('')
const eventTitle = ref('东北大学软件学院 2027 年元旦晚会')
const checkinEnabled = ref(false)
const passcodeConfigured = ref(false)
const stats = ref<CheckinStats>({
  valid_tickets_count: 0,
  checked_in_count: 0,
  unchecked_count: 0,
})
const recentLogs = ref<RecentLog[]>([])

// 登录表单
const loginPasscode = ref('')
const loginOperator = ref('')
const loggingIn = ref(false)
const loginError = ref('')

// 扫码与手动核验状态
const scanMode = ref<'camera' | 'gun'>('camera')
const scanInputRef = ref<HTMLInputElement | null>(null)
const manualFormRef = ref<HTMLFormElement | null>(null)
const scanValue = ref('')
const manualStudentId = ref('')
const manualTicketNo = ref('')
const busy = ref(false)
const showBlurHint = ref(false)
const soundEnabled = ref(true)

// 摄像头连续扫码状态
const videoRef = ref<HTMLVideoElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)
const cameraActive = ref(false)
const cameraStarting = ref(false)
const cameraFacing = ref<'environment' | 'user'>('environment')
const cameraError = ref('')
let mediaStream: MediaStream | null = null
let scanRafId: number | null = null
let lastFrameTs = 0
let lastScannedPayload = ''
let lastScannedAt = 0

type NativeBarcodeDetector = {
  detect: (source: ImageBitmapSource) => Promise<Array<{ rawValue?: string }>>
}
let nativeDetector: NativeBarcodeDetector | null = null
if (typeof window !== 'undefined' && 'BarcodeDetector' in window) {
  try {
    const DetectorCtor = (window as unknown as {
      BarcodeDetector: new (opts: { formats: string[] }) => NativeBarcodeDetector
    }).BarcodeDetector
    nativeDetector = new DetectorCtor({ formats: ['qr_code'] })
  } catch {
    nativeDetector = null
  }
}

function stopCamera() {
  if (scanRafId !== null) {
    cancelAnimationFrame(scanRafId)
    scanRafId = null
  }
  if (mediaStream) {
    for (const track of mediaStream.getTracks()) {
      track.stop()
    }
    mediaStream = null
  }
  if (videoRef.value) {
    videoRef.value.srcObject = null
  }
  cameraActive.value = false
}

async function startCamera(facing: 'environment' | 'user' = cameraFacing.value) {
  cameraError.value = ''
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    cameraError.value = '当前浏览器不支持调用摄像头，请使用 HTTPS 地址并在系统浏览器或微信中打开。'
    return
  }

  stopCamera()
  cameraStarting.value = true
  cameraFacing.value = facing
  try {
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: facing },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      })
    } catch {
      // 单摄像头设备回退默认视频流
      stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
    }

    mediaStream = stream
    cameraActive.value = true
    await nextTick()
    if (videoRef.value) {
      videoRef.value.srcObject = stream
      await videoRef.value.play().catch(() => {})
    }
    lastFrameTs = 0
    scanRafId = requestAnimationFrame(scanCameraLoop)
  } catch (err) {
    stopCamera()
    const name = err instanceof Error ? err.name : ''
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      cameraError.value = '摄像头权限被拒绝，请在浏览器地址栏或手机设置中允许本网站访问摄像头后重试。'
    } else if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      cameraError.value = '未检测到可用摄像头设备。'
    } else {
      cameraError.value = '开启摄像头失败，请确认未被其他应用占用后重试。'
    }
  } finally {
    cameraStarting.value = false
  }
}

async function toggleCameraFacing() {
  const nextFacing = cameraFacing.value === 'environment' ? 'user' : 'environment'
  cameraFacing.value = nextFacing
  if (cameraActive.value) {
    await startCamera(nextFacing)
  }
}

function switchScanMode(mode: 'camera' | 'gun') {
  scanMode.value = mode
  if (mode === 'gun') {
    stopCamera()
    focusScanInput()
  } else {
    showBlurHint.value = false
  }
}

async function scanCameraLoop(ts: number) {
  if (!cameraActive.value) return
  if (ts - lastFrameTs >= 110 && !busy.value) {
    lastFrameTs = ts
    const video = videoRef.value
    const canvas = canvasRef.value
    if (video && canvas && video.readyState >= 2 && video.videoWidth > 0 && video.videoHeight > 0) {
      let decoded = ''
      if (nativeDetector) {
        try {
          const results = await nativeDetector.detect(video)
          if (results.length > 0 && results[0]?.rawValue) {
            decoded = results[0].rawValue.trim()
          }
        } catch {
          nativeDetector = null
        }
      }
      if (!decoded) {
        // 降采样到最长边 720px 提升手机端连续扫描帧率
        const scale = Math.min(1, 720 / Math.max(video.videoWidth, video.videoHeight))
        const w = Math.max(1, Math.round(video.videoWidth * scale))
        const h = Math.max(1, Math.round(video.videoHeight * scale))
        if (canvas.width !== w || canvas.height !== h) {
          canvas.width = w
          canvas.height = h
        }
        const ctx = canvas.getContext('2d', { willReadFrequently: true })
        if (ctx) {
          ctx.drawImage(video, 0, 0, w, h)
          const imgData = ctx.getImageData(0, 0, w, h)
          const qrRes = jsQR(imgData.data, w, h, { inversionAttempts: 'dontInvert' })
          if (qrRes?.data) {
            decoded = qrRes.data.trim()
          }
        }
      }

      if (decoded) {
        const nowMs = Date.now()
        // 同一二维码 3 秒内防重复连扫；换另一位同学的码立刻触发
        if (decoded !== lastScannedPayload || nowMs - lastScannedAt > 3000) {
          lastScannedPayload = decoded
          lastScannedAt = nowMs
          submitVerify({ payload: decoded })
        }
      }
    }
  }
  if (cameraActive.value) {
    scanRafId = requestAnimationFrame(scanCameraLoop)
  }
}

// 无弹窗红/绿/黄大横幅
const banner = ref<{
  type: 'ok' | 'err' | 'warn'
  title: string
  detail: string
} | null>(null)
let bannerTimer: ReturnType<typeof setTimeout> | null = null

function playBeep(kind: 'ok' | 'err') {
  if (!soundEnabled.value || typeof window === 'undefined') return
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    const ctx = new AudioCtx()
    const playTone = (freq: number, startOffset: number, duration: number) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = kind === 'ok' ? 'sine' : 'square'
      osc.frequency.value = freq
      gain.gain.value = 0.08
      osc.connect(gain)
      gain.connect(ctx.destination)
      const now = ctx.currentTime + startOffset
      osc.start(now)
      osc.stop(now + duration)
    }
    if (kind === 'ok') {
      playTone(880, 0, 0.12)
    } else {
      playTone(320, 0, 0.12)
      playTone(260, 0.16, 0.18)
    }
    setTimeout(() => {
      ctx.close().catch(() => {})
    }, 500)
  } catch {
    // ignore audio errors
  }
}

function showBanner(type: 'ok' | 'err' | 'warn', title: string, detail: string, autoHideMs: number) {
  if (bannerTimer) clearTimeout(bannerTimer)
  banner.value = { type, title, detail }
  if (type === 'ok') playBeep('ok')
  if (type === 'err') playBeep('err')
  bannerTimer = setTimeout(() => {
    banner.value = null
  }, autoHideMs)
}

function focusScanInput() {
  if (scanMode.value !== 'gun') return
  nextTick(() => {
    scanInputRef.value?.focus()
  })
}

function generateRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `chk-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`
}

async function rawFetch<T>(
  path: string,
  options: { method?: string; body?: unknown; withCsrf?: boolean; timeoutMs?: number } = {},
): Promise<{ status: number; data: T | null; errorMessage?: string; code?: string }> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), options.timeoutMs ?? 10000)
  try {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (options.body !== undefined) headers['Content-Type'] = 'application/json'
    if (options.withCsrf && csrfToken.value) {
      headers['X-CSRF-Token'] = csrfToken.value
    }
    const resp = await fetch(`/api/v1${path}`, {
      method: options.method || 'GET',
      credentials: 'include',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    })
    clearTimeout(timer)
    const json = await resp.json().catch(() => null)
    if (!resp.ok) {
      return {
        status: resp.status,
        data: null,
        errorMessage: json?.message || `请求失败 (HTTP ${resp.status})`,
        code: json?.code,
      }
    }
    return { status: resp.status, data: (json?.data ?? null) as T | null }
  } catch {
    clearTimeout(timer)
    return { status: 0, data: null, errorMessage: '网络连接异常或请求超时' }
  }
}

async function loadMe() {
  loading.value = true
  const res = await rawFetch<CheckinMeData>('/checkin/me')
  if (res.data) {
    eventTitle.value = res.data.event_title
    checkinEnabled.value = res.data.checkin_enabled
    passcodeConfigured.value = Boolean(res.data.passcode_configured)
    authenticated.value = res.data.authenticated
    if (res.data.authenticated) {
      role.value = res.data.role || 'STAFF'
      operatorName.value = res.data.operator_name || ''
      csrfToken.value = res.data.csrf_token || ''
      if (res.data.stats) stats.value = res.data.stats
      if (res.data.recent_logs) recentLogs.value = res.data.recent_logs
      focusScanInput()
    }
  }
  loading.value = false
}

async function handleLogin() {
  loginError.value = ''
  if (!loginOperator.value.trim() || !loginPasscode.value.trim()) {
    loginError.value = '请填写入口/检票员名称和现场检票口令'
    return
  }
  loggingIn.value = true
  const res = await rawFetch<CheckinMeData>('/checkin/login', {
    method: 'POST',
    body: {
      operator_name: loginOperator.value.trim(),
      passcode: loginPasscode.value.trim(),
    },
  })
  loggingIn.value = false
  if (!res.data) {
    loginError.value = res.errorMessage || '登录失败，请检查检票口令'
    return
  }
  authenticated.value = true
  role.value = res.data.role || 'STAFF'
  operatorName.value = res.data.operator_name || ''
  csrfToken.value = res.data.csrf_token || ''
  checkinEnabled.value = res.data.checkin_enabled
  if (res.data.stats) stats.value = res.data.stats
  if (res.data.recent_logs) recentLogs.value = res.data.recent_logs
  loginPasscode.value = ''
  focusScanInput()
}

async function handleLogout() {
  stopCamera()
  await rawFetch('/checkin/logout', { method: 'POST', withCsrf: true })
  authenticated.value = false
  role.value = ''
  operatorName.value = ''
  csrfToken.value = ''
  banner.value = null
  await loadMe()
}

async function submitVerify(body: { payload?: string; student_id?: string; ticket_no?: string }) {
  if (busy.value) {
    showBanner('warn', '请稍候重扫', '正在处理上一张票，请等结果横幅出现后再扫下一张。', 4000)
    focusScanInput()
    return
  }
  busy.value = true
  const res = await rawFetch<VerifyResponse>('/checkin/verify', {
    method: 'POST',
    withCsrf: true,
    body: {
      ...body,
      request_id: generateRequestId(),
    },
  })
  busy.value = false
  scanValue.value = ''
  manualStudentId.value = ''
  manualTicketNo.value = ''

  if (res.status === 0) {
    showBanner(
      'err',
      '核验失败：网络异常',
      '结果未确认，请对刚出示的票重新扫码；若上次已成功会提示“已签到”而不会二次入场。',
      10000,
    )
    focusScanInput()
    return
  }

  if (res.status === 401 || res.code === 'CHECKIN_NOT_LOGGED_IN') {
    authenticated.value = false
    loginError.value = '检票会话已失效（可能管理员已重置口令），请重新登录'
    return
  }

  if (!res.data) {
    showBanner('err', '核验失败', res.errorMessage || '服务端返回异常，请重扫或联系负责人', 10000)
    focusScanInput()
    return
  }

  stats.value = res.data.stats
  const tk = res.data.ticket
  // 若后端未返回票据对象，尝试从扫码或手动输入中提取票号以便失败横幅突出展示
  let fallbackTno = (body.ticket_no || '').trim()
  if (!fallbackTno && body.payload) {
    const parts = body.payload.replace(/，/g, ',').split(',')
    if (parts.length >= 2) {
      fallbackTno = parts[parts.length - 1].trim()
    }
  }
  const displayNo = tk?.ticket_no ? `NO.${tk.ticket_no}` : fallbackTno ? `NO.${fallbackTno}` : ''

  switch (res.data.result) {
    case 'success':
      showBanner(
        'ok',
        `核验成功：${displayNo || '准予入场'}`,
        tk
          ? `${tk.name} ｜ ${tk.student_id} ｜ ${formatShanghaiDateTime(tk.checked_in_at)}`
          : res.data.message,
        8000,
      )
      if (tk) {
        recentLogs.value = [
          {
            ticket_no: tk.ticket_no,
            name: tk.name,
            student_id: tk.student_id,
            checked_in_at: tk.checked_in_at,
            checked_in_by: tk.checked_in_by,
          },
          ...recentLogs.value.slice(0, 14),
        ]
      }
      break
    case 'already_checked_in':
      showBanner(
        'err',
        `重复入场：${displayNo || '已签到'}`,
        tk
          ? `${tk.name} ｜ ${tk.student_id} ｜ 首次检票 ${formatShanghaiDateTime(tk.checked_in_at)}（${tk.checked_in_by || '未知入口'}）`
          : res.data.message,
        10000,
      )
      break
    case 'already_processed':
      showBanner(
        'warn',
        `请求已处理：${displayNo || '请勿重复提交'}`,
        tk
          ? `${tk.name} ｜ ${tk.student_id} ｜ ${formatShanghaiDateTime(tk.checked_in_at)}（${tk.checked_in_by || '未知入口'}）`
          : res.data.message,
        8000,
      )
      break
    case 'checkin_disabled':
      checkinEnabled.value = false
      showBanner('err', '现场检票已关闭', res.data.message, 10000)
      break
    default:
      showBanner(
        'err',
        displayNo ? `核验失败：${displayNo}` : '核验失败',
        tk
          ? `${res.data.message} ｜ ${tk.name} ｜ ${tk.student_id}`
          : res.data.message,
        10000,
      )
      break
  }
  focusScanInput()
}

function handleScanSubmit() {
  const raw = scanValue.value.trim()
  scanValue.value = ''
  if (!raw) return
  submitVerify({ payload: raw })
}

function handleManualSubmit() {
  const rawSid = sanitizeInvisibleText(manualStudentId.value)
  const rawTno = sanitizeInvisibleText(manualTicketNo.value)
  if (!rawSid || !rawTno) {
    showBanner('warn', '请输入完整信息', '手动核验需同时填写学号和票号。', 5000)
    return
  }
  const sidRes = validateStudentId(rawSid, '学号')
  if (sidRes.error) {
    showBanner('warn', '学号格式有误', sidRes.error, 5000)
    return
  }
  const tnoRes = normalizeManualTicketNo(rawTno)
  if (tnoRes.error) {
    showBanner('warn', '票号格式有误', tnoRes.error, 5000)
    return
  }
  submitVerify({ student_id: sidRes.value, ticket_no: tnoRes.value })
}

function handleScanBlur() {
  if (scanMode.value !== 'gun') {
    showBlurHint.value = false
    return
  }
  setTimeout(() => {
    const active = document.activeElement
    const inManual = Boolean(manualFormRef.value && active && manualFormRef.value.contains(active))
    showBlurHint.value = authenticated.value && scanMode.value === 'gun' && !inManual
  }, 0)
}

function handleWindowFocus() {
  if (authenticated.value && scanMode.value === 'gun') {
    focusScanInput()
  }
}

onMounted(() => {
  loadMe()
  window.addEventListener('focus', handleWindowFocus)
})

onBeforeUnmount(() => {
  stopCamera()
  if (bannerTimer) clearTimeout(bannerTimer)
  window.removeEventListener('focus', handleWindowFocus)
})
</script>

<template>
  <!-- 未登录：与管理端登录页一致的居中纸质卡片风格 -->
  <div
    v-if="!loading && !authenticated"
    class="flex min-h-dvh items-center justify-center bg-gala-paper px-4 py-12 text-gala-ink"
  >
    <div class="w-full max-w-md overflow-hidden rounded-2xl border border-gala-border bg-[#FFFDF9] shadow-ticket">
      <div class="h-1.5 w-full bg-gradient-to-r from-gala-crimson via-gala-amber to-gala-crimson" />
      <div class="p-8">
        <div class="flex items-center gap-3">
          <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gala-crimson text-white">
            <ScanLine class="h-5 w-5" />
          </div>
          <div>
            <p class="text-xs font-medium text-gala-inkMuted">{{ eventTitle }}</p>
            <h1 class="text-lg font-bold text-gala-ink">现场在线检票台</h1>
          </div>
        </div>

        <p class="mt-3 text-xs leading-relaxed text-gala-inkMuted">
          请输入管理员配置的现场检票口令与入口名称即可开始扫码检票，无需使用管理员总密码。
        </p>

        <div
          v-if="!checkinEnabled"
          class="mt-4 rounded-lg border border-amber-300 bg-[#FFF8EB] px-3.5 py-2.5 text-xs leading-relaxed text-amber-950"
        >
          管理员尚未开启现场在线检票，请先在管理后台「晚会基础配置」中开启并设置口令。
        </div>

        <div
          v-if="loginError"
          role="alert"
          class="mt-4 rounded-lg border border-red-200 bg-[#FFF5F4] px-3.5 py-2.5 text-xs text-red-800"
        >
          {{ loginError }}
        </div>

        <form class="mt-5 space-y-4" @submit.prevent="handleLogin">
          <div>
            <label class="block text-xs font-medium text-gala-ink">入口 / 检票员名称</label>
            <input
              v-model="loginOperator"
              type="text"
              required
              maxlength="32"
              placeholder="例如：1号门-小李"
              class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 text-sm focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">现场检票口令</label>
            <input
              v-model="loginPasscode"
              type="password"
              required
              maxlength="64"
              placeholder="请输入管理员提供的检票口令"
              class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 font-mono text-sm focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
            />
          </div>

          <button
            type="submit"
            :disabled="loggingIn || !checkinEnabled"
            class="flex min-h-[46px] w-full items-center justify-center rounded-lg bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark disabled:opacity-50"
          >
            {{ loggingIn ? '正在验证口令…' : '进入现场检票台' }}
          </button>
        </form>
      </div>
    </div>
  </div>

  <!-- 加载中或已登录：与票务管理后台一致的暖纸红金风格 -->
  <div v-else class="min-h-dvh bg-[#F6F1E9] text-gala-ink">
    <div class="h-1.5 w-full bg-gradient-to-r from-gala-crimson via-gala-amber to-gala-crimson" />
    <header class="border-b border-gala-border bg-[#FFFDF9] shadow-panel">
      <div class="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
        <div class="flex items-center gap-3">
          <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gala-crimson text-white">
            <ScanLine class="h-5 w-5" />
          </div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h1 class="text-base font-bold tracking-tight text-gala-ink sm:text-lg">
                现场在线检票台
              </h1>
              <span
                class="rounded-full border px-2.5 py-0.5 text-[11px] font-semibold"
                :class="
                  checkinEnabled
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-red-200 bg-red-50 text-red-800'
                "
              >
                {{ checkinEnabled ? '检票开放中' : '检票已关闭' }}
              </span>
            </div>
            <p class="mt-0.5 text-xs text-gala-inkMuted">
              {{ eventTitle }} ｜ 当前检票员：<strong class="text-gala-ink">{{ operatorName }}</strong>
            </p>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-3 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm"
            @click="soundEnabled = !soundEnabled"
          >
            <Volume2 v-if="soundEnabled" class="h-3.5 w-3.5 text-gala-crimson" />
            <VolumeX v-else class="h-3.5 w-3.5 text-gala-inkMuted" />
            <span>{{ soundEnabled ? '提示音已开' : '提示音已关' }}</span>
          </button>
          <button
            type="button"
            class="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-3 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm"
            @click="loadMe"
          >
            <RefreshCw class="h-3.5 w-3.5" />
            <span>刷新数据</span>
          </button>
          <RouterLink
            v-if="role === 'ADMIN'"
            to="/admin/dashboard"
            class="inline-flex min-h-[38px] items-center rounded-lg bg-gala-crimson px-3.5 text-xs font-semibold text-white hover:bg-gala-crimsonDark"
          >
            返回管理后台
          </RouterLink>
          <button
            v-if="role === 'STAFF'"
            type="button"
            class="inline-flex min-h-[38px] items-center gap-1 rounded-lg border border-gala-crimson/40 bg-[#FFF5F4] px-3 text-xs font-semibold text-gala-crimson hover:bg-gala-crimson hover:text-white transition"
            @click="handleLogout"
          >
            <LogOut class="h-3.5 w-3.5" />
            <span>退出检票</span>
          </button>
        </div>
      </div>
    </header>

    <main class="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <div v-if="loading" class="h-64 animate-pulse rounded-xl border border-gala-border bg-[#FFFDF9]" />

      <div v-else class="space-y-5">
        <!-- 醒目无弹窗核验结果横幅（置顶便于扫码时余光即见） -->
        <div
          v-if="banner"
          class="flex items-start gap-3.5 rounded-xl border-2 p-4 shadow-ticket transition sm:p-5"
          :class="{
            'border-emerald-500 bg-emerald-600 text-white': banner.type === 'ok',
            'border-gala-crimson bg-gala-crimson text-white': banner.type === 'err',
            'border-amber-500 bg-[#FFF8EB] text-amber-950': banner.type === 'warn',
          }"
          role="status"
          aria-live="assertive"
        >
          <CheckCircle2 v-if="banner.type === 'ok'" class="mt-0.5 h-7 w-7 shrink-0 sm:h-8 sm:w-8" />
          <XCircle v-else-if="banner.type === 'err'" class="mt-0.5 h-7 w-7 shrink-0 sm:h-8 sm:w-8" />
          <AlertTriangle v-else class="mt-0.5 h-7 w-7 shrink-0 text-amber-700 sm:h-8 sm:w-8" />
          <div class="space-y-1">
            <p class="text-lg font-bold tracking-tight sm:text-2xl">{{ banner.title }}</p>
            <p class="text-xs opacity-95 sm:text-sm">{{ banner.detail }}</p>
          </div>
        </div>

        <!-- 扫码枪失焦提醒 -->
        <button
          v-if="showBlurHint"
          type="button"
          class="flex w-full items-center justify-center gap-2 rounded-xl border-2 border-dashed border-amber-400 bg-[#FFF8EB] py-3 text-xs font-bold text-amber-950 sm:text-sm"
          @click="focusScanInput"
        >
          <AlertTriangle class="h-4 w-4 text-gala-crimson" />
          <span>扫码框已失去焦点，请点击此处或扫码框恢复连续扫码</span>
        </button>

        <!-- 置顶主扫码区 + 右侧最近流水 -->
        <div class="grid gap-5 lg:grid-cols-5">
          <section class="lg:col-span-3 rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel space-y-4 sm:p-6">
            <!-- 扫码模式切换 -->
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="inline-flex rounded-lg border border-gala-border bg-gala-paper p-1">
                <button
                  type="button"
                  class="inline-flex min-h-[34px] items-center gap-1.5 rounded-md px-3 text-xs font-semibold transition"
                  :class="
                    scanMode === 'camera'
                      ? 'bg-gala-crimson text-white shadow-sm'
                      : 'text-gala-inkMuted hover:text-gala-ink'
                  "
                  @click="switchScanMode('camera')"
                >
                  <Camera class="h-3.5 w-3.5" />
                  <span>摄像头连续扫码</span>
                </button>
                <button
                  type="button"
                  class="inline-flex min-h-[34px] items-center gap-1.5 rounded-md px-3 text-xs font-semibold transition"
                  :class="
                    scanMode === 'gun'
                      ? 'bg-gala-crimson text-white shadow-sm'
                      : 'text-gala-inkMuted hover:text-gala-ink'
                  "
                  @click="switchScanMode('gun')"
                >
                  <ScanLine class="h-3.5 w-3.5" />
                  <span>外接扫码枪</span>
                </button>
              </div>

              <div v-if="scanMode === 'camera'" class="flex items-center gap-2">
                <button
                  type="button"
                  :disabled="cameraStarting"
                  class="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-gala-border bg-white px-3 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm disabled:opacity-50"
                  @click="toggleCameraFacing"
                >
                  <SwitchCamera class="h-3.5 w-3.5 text-gala-crimson" />
                  <span>{{ cameraFacing === 'environment' ? '切前置' : '切后置' }}</span>
                </button>
                <button
                  v-if="!cameraActive"
                  type="button"
                  :disabled="cameraStarting"
                  class="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-gala-crimson px-3.5 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-50"
                  @click="startCamera()"
                >
                  <Camera class="h-3.5 w-3.5" />
                  <span>{{ cameraStarting ? '正在启动…' : '开启摄像头' }}</span>
                </button>
                <button
                  v-else
                  type="button"
                  class="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-gala-crimson/40 bg-[#FFF5F4] px-3 text-xs font-semibold text-gala-crimson hover:bg-gala-crimson hover:text-white transition"
                  @click="stopCamera"
                >
                  <CameraOff class="h-3.5 w-3.5" />
                  <span>关闭摄像头</span>
                </button>
              </div>

              <span v-else class="rounded bg-gala-paperWarm px-2 py-0.5 text-[11px] font-medium text-gala-inkMuted">
                请保持电脑输入法为英文
              </span>
            </div>

            <!-- 模式一：手机/电脑摄像头大视野连续扫码取景器 -->
            <div v-if="scanMode === 'camera'" class="space-y-3">
              <div
                v-if="cameraError"
                class="rounded-lg border border-red-200 bg-[#FFF5F4] px-3.5 py-2.5 text-xs text-red-800"
              >
                {{ cameraError }}
              </div>

              <div class="relative h-[52vh] min-h-[340px] max-h-[520px] w-full overflow-hidden rounded-xl border border-gala-border bg-stone-900">
                <video
                  v-show="cameraActive"
                  ref="videoRef"
                  playsinline
                  muted
                  autoplay
                  class="h-full w-full object-cover"
                />
                <canvas ref="canvasRef" class="hidden" />

                <!-- 未开启摄像头占位提示 -->
                <div
                  v-if="!cameraActive"
                  class="flex h-full flex-col items-center justify-center gap-3 p-6 text-center text-stone-300"
                >
                  <div class="flex h-14 w-14 items-center justify-center rounded-2xl bg-white/10 text-white">
                    <Camera class="h-7 w-7" />
                  </div>
                  <div class="space-y-1">
                    <p class="text-sm font-semibold text-white">点击开启摄像头，自动连续扫描入场</p>
                    <p class="text-xs text-stone-400">
                      支持一键切换前后置摄像头，同一二维码 3 秒内自动防连扫，扫完一位无需点按钮直接扫下一位。
                    </p>
                  </div>
                  <button
                    type="button"
                    :disabled="cameraStarting"
                    class="mt-1 inline-flex min-h-[44px] items-center gap-1.5 rounded-lg bg-gala-crimson px-5 text-sm font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-50"
                    @click="startCamera()"
                  >
                    <Camera class="h-4 w-4" />
                    <span>{{ cameraStarting ? '正在请求摄像头权限…' : '立即开启摄像头扫码' }}</span>
                  </button>
                </div>

                <!-- 放大后的扫码取景框叠加层 -->
                <div v-else class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                  <div class="relative h-64 w-64 max-h-[82%] max-w-[82%] rounded-2xl border-2 border-white/85 shadow-[0_0_0_9999px_rgba(0,0,0,0.22)] sm:h-72 sm:w-72">
                    <span class="absolute -left-0.5 -top-0.5 h-7 w-7 rounded-tl-xl border-l-4 border-t-4 border-gala-amber" />
                    <span class="absolute -right-0.5 -top-0.5 h-7 w-7 rounded-tr-xl border-r-4 border-t-4 border-gala-amber" />
                    <span class="absolute -bottom-0.5 -left-0.5 h-7 w-7 rounded-bl-xl border-b-4 border-l-4 border-gala-amber" />
                    <span class="absolute -bottom-0.5 -right-0.5 h-7 w-7 rounded-br-xl border-b-4 border-r-4 border-gala-amber" />
                  </div>
                  <span class="mt-3 rounded-full bg-black/60 px-3 py-1 text-[11px] font-medium text-white">
                    {{ cameraFacing === 'environment' ? '后置摄像头' : '前置摄像头' }} · 全视野连续识别中
                  </span>
                </div>
              </div>
            </div>

            <!-- 模式二：外接扫码枪键盘输入区 -->
            <div v-else class="space-y-3">
              <form @submit.prevent="handleScanSubmit">
                <input
                  ref="scanInputRef"
                  v-model="scanValue"
                  type="text"
                  autocomplete="off"
                  placeholder="光标停在此处，扫码枪扫学生电子票二维码即自动提交核验…"
                  class="block min-h-[52px] w-full rounded-xl border-2 border-gala-crimson/70 bg-white px-4 font-mono text-sm focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15 sm:text-base"
                  @focus="showBlurHint = false"
                  @blur="handleScanBlur"
                />
              </form>
              <p class="text-xs text-gala-inkMuted">
                无需点击弹窗或确认按钮：扫完一位自动弹出绿/红结果横幅，立刻可以继续扫下一位。
              </p>
            </div>

            <!-- 手动学号+票号兜底 -->
            <form
              ref="manualFormRef"
              class="border-t border-gala-border/70 pt-4 space-y-3"
              @submit.prevent="handleManualSubmit"
            >
              <h3 class="flex items-center gap-1.5 text-xs font-bold text-gala-inkMuted">
                <Keyboard class="h-4 w-4 text-gala-crimson" />
                <span>无码/屏幕损坏兜底：手动输入学号与票号核验</span>
              </h3>
              <div class="grid gap-2.5 sm:grid-cols-3">
                <input
                  v-model="manualStudentId"
                  type="text"
                  inputmode="numeric"
                  maxlength="8"
                  placeholder="7~8位数字学号（保留前导0）"
                  class="min-h-[40px] rounded-lg border border-gala-border bg-white px-3 font-mono text-xs focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
                />
                <input
                  v-model="manualTicketNo"
                  type="text"
                  inputmode="numeric"
                  maxlength="12"
                  placeholder="票号（如 86 或 0086，自动补零）"
                  class="min-h-[40px] rounded-lg border border-gala-border bg-white px-3 font-mono text-xs focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
                />
                <button
                  type="submit"
                  :disabled="busy"
                  class="min-h-[40px] rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-50"
                >
                  手动核验放行
                </button>
              </div>
            </form>
          </section>

          <!-- 右侧：最近入场流水 -->
          <section class="lg:col-span-2 rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-3">
            <h2 class="text-sm font-bold text-gala-ink">最近检票入场流水</h2>
            <div v-if="recentLogs.length === 0" class="py-10 text-center text-xs text-gala-inkMuted">
              暂无入场记录
            </div>
            <ul v-else class="divide-y divide-gala-border/60 text-xs">
              <li
                v-for="item in recentLogs"
                :key="`${item.ticket_no}-${item.checked_in_at}`"
                class="flex items-center justify-between gap-2 py-2.5"
              >
                <div>
                  <span class="font-mono font-bold text-gala-crimson">NO.{{ item.ticket_no }}</span>
                  <span class="ml-2 font-semibold text-gala-ink">{{ item.name }}</span>
                  <span class="ml-1 font-mono text-gala-inkMuted">({{ item.student_id }})</span>
                </div>
                <div class="text-right text-[11px] text-gala-inkMuted">
                  <p>{{ item.checked_in_by }}</p>
                  <p class="font-mono">{{ formatShanghaiDateTime(item.checked_in_at) }}</p>
                </div>
              </li>
            </ul>
          </section>
        </div>

        <!-- 实时到场统计条（移至扫码区下方，不遮挡手机首屏视野） -->
        <div class="grid grid-cols-3 gap-3">
          <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5 shadow-panel sm:p-4">
            <span class="text-[11px] font-medium text-gala-inkMuted sm:text-xs">有效总票数</span>
            <p class="mt-1 font-mono text-xl font-bold text-gala-ink tabular-nums sm:text-3xl">
              {{ stats.valid_tickets_count }}
              <span class="font-sans text-[11px] font-normal text-gala-inkMuted">张</span>
            </p>
          </div>
          <div class="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 shadow-panel sm:p-4">
            <span class="text-[11px] font-medium text-emerald-900 sm:text-xs">已完成检票</span>
            <p class="mt-1 font-mono text-xl font-bold text-emerald-800 tabular-nums sm:text-3xl">
              {{ stats.checked_in_count }}
              <span class="font-sans text-[11px] font-normal text-emerald-900/75">张</span>
            </p>
          </div>
          <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5 shadow-panel sm:p-4">
            <span class="text-[11px] font-medium text-gala-inkMuted sm:text-xs">待入场票数</span>
            <p class="mt-1 font-mono text-xl font-bold text-gala-crimson tabular-nums sm:text-3xl">
              {{ stats.unchecked_count }}
              <span class="font-sans text-[11px] font-normal text-gala-inkMuted">张</span>
            </p>
          </div>
        </div>
      </div>
    </main>
  </div>
</template>
