<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import MobileFrame from '@/components/MobileFrame.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import type { InviteResolution, UserSessionInfo } from '@/types/api'
import {
  formatShanghaiDateTime,
  sanitizeInvisibleText,
  validatePersonName,
  validateStudentId,
} from '@/utils/format'
import { CheckCircle2, Mail, ShieldCheck, Ticket, UserCheck } from 'lucide-vue-next'

const SESSION_INVITE_KEY = 'ephemeral_invite_token'

const router = useRouter()
const authStore = useAuthStore()
const toast = useToastStore()

const rawToken = ref('')
const loading = ref(true)
const errorMsg = ref('')
const invite = ref<InviteResolution | null>(null)

// 已有账号登录表单
const loginName = ref('')
const loginSid = ref('')
const loginCred = ref('')
const loggingIn = ref(false)

// 新用户邮箱验证表单
const email = ref('')
const code = ref('')
const codeSent = ref(false)
const sendingCode = ref(false)
const verifyingCode = ref(false)

// 接受/拒绝执行态
const acting = ref(false)
const acceptedResult = ref<{
  ticket_id: string
  ticket_no: string
  created_new_account: boolean
} | null>(null)

function extractAndSanitizeUrlToken(): string {
  let tok = ''
  if (typeof window !== 'undefined') {
    const hash = window.location.hash.replace(/^#/, '').trim()
    if (hash) {
      tok = hash.startsWith('token=') ? decodeURIComponent(hash.slice(6)) : decodeURIComponent(hash)
    } else {
      const searchParams = new URLSearchParams(window.location.search)
      tok = (searchParams.get('token') || '').trim()
    }
    if (tok) {
      try {
        sessionStorage.setItem(SESSION_INVITE_KEY, tok)
      } catch {
        // 忽略隐私无痕限制
      }
      // 立即从浏览器地址栏移除令牌，防止泄露到历史记录或截图
      window.history.replaceState(null, '', '/invite')
    } else {
      try {
        tok = sessionStorage.getItem(SESSION_INVITE_KEY) || ''
      } catch {
        tok = ''
      }
    }
  }
  return tok
}

function clearSessionToken() {
  try {
    sessionStorage.removeItem(SESSION_INVITE_KEY)
  } catch {
    // ignore
  }
}

async function resolveCurrentInvite() {
  if (!rawToken.value) {
    loading.value = false
    errorMsg.value = '未检测到有效的转票邀请令牌，请重新打开转出方分享的完整链接'
    return
  }
  loading.value = true
  errorMsg.value = ''
  try {
    invite.value = await apiRequest<InviteResolution>('/invites/resolve', {
      method: 'POST',
      scope: 'user',
      body: { token: rawToken.value },
      skipAutoRedirectOn401: true,
    })
    if (invite.value.state !== 'PENDING') {
      clearSessionToken()
    }
  } catch (err) {
    errorMsg.value = err instanceof HttpApiError ? err.message : '读取转票邀请失败，请检查网络重试'
  } finally {
    loading.value = false
  }
}

async function handleInlineLogin() {
  const rawName = sanitizeInvisibleText(loginName.value)
  const rawSid = sanitizeInvisibleText(loginSid.value)
  const cleanCred = sanitizeInvisibleText(loginCred.value)
  if (!rawName || !rawSid || !cleanCred) {
    toast.error('请完整填写您的姓名、学号与登录凭证')
    return
  }
  const nameRes = validatePersonName(rawName, '接收人姓名')
  if (nameRes.error) {
    toast.error(nameRes.error)
    return
  }
  const sidRes = validateStudentId(rawSid, '接收人学号')
  if (sidRes.error) {
    toast.error(sidRes.error)
    return
  }
  loggingIn.value = true
  try {
    await authStore.login({
      name: nameRes.value,
      student_id: sidRes.value,
      credential: cleanCred,
    })
    toast.success('登录成功，正在核验目标接收人身份')
    await resolveCurrentInvite()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '登录失败')
  } finally {
    loggingIn.value = false
  }
}

async function handleSendEmailCode() {
  const cleanEmail = email.value.trim()
  if (!cleanEmail || !cleanEmail.includes('@')) {
    toast.error('请输入有效的个人常用邮箱地址')
    return
  }
  sendingCode.value = true
  try {
    await apiRequest('/invites/email-code', {
      method: 'POST',
      scope: 'public',
      body: { token: rawToken.value, email: cleanEmail },
      skipAutoRedirectOn401: true,
    })
    codeSent.value = true
    toast.success('6位验证码已发送至您的邮箱，请在 10 分钟内填写验证')
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '发送验证码失败')
  } finally {
    sendingCode.value = false
  }
}

async function handleVerifyEmailCode() {
  const cleanEmail = email.value.trim()
  const cleanCode = code.value.trim()
  if (!/^\d{6}$/.test(cleanCode)) {
    toast.error('请输入邮件中收到的 6 位数字验证码')
    return
  }
  verifyingCode.value = true
  try {
    await apiRequest('/invites/verify-email', {
      method: 'POST',
      scope: 'public',
      body: { token: rawToken.value, email: cleanEmail, code: cleanCode },
      skipAutoRedirectOn401: true,
    })
    toast.success('邮箱验证通过，请点击下方按钮最终确认接收电子票')
    await resolveCurrentInvite()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '验证码核验失败')
  } finally {
    verifyingCode.value = false
  }
}

async function handleAccept() {
  acting.value = true
  try {
    const res = await apiRequest<{
      transfer_id: string
      state: 'ACCEPTED'
      ticket_id: string
      ticket_no: string
      created_new_account: boolean
      session: UserSessionInfo | null
    }>('/invites/accept', {
      method: 'POST',
      scope: 'user',
      body: { token: rawToken.value },
      skipAutoRedirectOn401: true,
    })
    if (res.session) {
      authStore.applySession(res.session)
    }
    clearSessionToken()
    acceptedResult.value = {
      ticket_id: res.ticket_id,
      ticket_no: res.ticket_no,
      created_new_account: res.created_new_account,
    }
    toast.success(`已成功接收票号 NO.${res.ticket_no} 的晚会电子票`)
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '接收失败，请刷新确认最新状态')
    await resolveCurrentInvite()
  } finally {
    acting.value = false
  }
}

async function handleReject() {
  acting.value = true
  try {
    await apiRequest('/invites/reject', {
      method: 'POST',
      scope: 'user',
      body: { token: rawToken.value },
      skipAutoRedirectOn401: true,
    })
    clearSessionToken()
    toast.info('您已拒绝本次转票邀请，票据仍保留在原持票人名下')
    await resolveCurrentInvite()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '操作失败，请重试')
    await resolveCurrentInvite()
  } finally {
    acting.value = false
  }
}

onMounted(async () => {
  rawToken.value = extractAndSanitizeUrlToken()
  await authStore.fetchMe()
  await resolveCurrentInvite()
})
</script>

<template>
  <MobileFrame title="接收晚会转票邀请">
    <div v-if="loading" class="h-64 animate-pulse rounded-2xl border border-gala-border bg-[#FFFDF9]" />

    <!-- 成功接收完成态 -->
    <div
      v-else-if="acceptedResult"
      class="ticket-stub-card p-6 text-center shadow-ticket space-y-4"
    >
      <div class="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-800">
        <CheckCircle2 class="h-8 w-8" />
      </div>
      <h2 class="text-xl font-bold text-gala-ink">转票接收成功</h2>
      <p class="font-mono text-2xl font-bold text-gala-crimson tabular-nums">
        票号 NO.{{ acceptedResult.ticket_no }}
      </p>
      <p class="text-xs leading-relaxed text-gala-inkMuted">
        系统已为您生成绑定您本人姓名与学号的全新检票二维码。
        <template v-if="acceptedResult.created_new_account">
          您的长期登录凭证也已同步发送至您的验证邮箱，请留意查收保存。
        </template>
      </p>
      <button
        type="button"
        class="flex min-h-[46px] w-full items-center justify-center rounded-lg bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark"
        @click="router.push(`/tickets/${acceptedResult.ticket_id}`)"
      >
        立即查看并保存电子票
      </button>
    </div>

    <!-- 链接无效或读取错误 -->
    <div
      v-else-if="errorMsg"
      class="rounded-xl border border-red-200 bg-[#FFF5F4] p-6 text-center space-y-4"
    >
      <p class="text-sm font-medium text-red-900">{{ errorMsg }}</p>
      <button
        type="button"
        class="inline-flex min-h-[42px] items-center rounded-lg border border-gala-border bg-white px-4 text-xs font-semibold text-gala-ink"
        @click="router.push('/login')"
      >
        前往登录首页
      </button>
    </div>

    <!-- 邀请详情与分流确认面板 -->
    <div v-else-if="invite" class="space-y-4">
      <!-- 邀请票卡摘要 -->
      <section class="ticket-stub-card overflow-hidden shadow-ticket">
        <div class="h-1.5 w-full bg-gradient-to-r from-gala-crimson via-gala-amber to-gala-crimson" />
        <div class="p-5">
          <div class="flex items-center justify-between">
            <span class="inline-flex items-center gap-1 text-xs font-semibold text-gala-crimson">
              <Ticket class="h-3.5 w-3.5" />
              <span>{{ invite.event.title }}</span>
            </span>
            <StatusBadge kind="transfer" :value="invite.state" />
          </div>

          <div class="mt-3">
            <span class="text-xs text-gala-inkMuted">待接收票号 / 抽奖号码</span>
            <p class="font-mono text-3xl font-bold text-gala-crimson tabular-nums">
              NO.{{ invite.ticket_no }}
            </p>
          </div>

          <div class="ticket-perforation mt-4 space-y-1.5 pt-3.5 text-xs text-gala-inkMuted">
            <p>转出同学：<strong class="text-gala-ink">{{ invite.sender_name_masked }}</strong></p>
            <p>
              指定接收人：<strong class="text-gala-ink">{{ invite.target_name_masked }}</strong>
              <span class="ml-1 font-mono">（{{ invite.target_student_id_masked }}）</span>
            </p>
            <p>邀请截止：{{ formatShanghaiDateTime(invite.expires_at) }}</p>
          </div>
        </div>
      </section>

      <!-- 已非待处理状态说明 -->
      <div
        v-if="invite.state !== 'PENDING'"
        class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 text-center space-y-3"
      >
        <p class="text-sm font-semibold text-gala-ink">
          该一次性转票链接当前状态为「{{ invite.state === 'ACCEPTED' ? '已被接收使用' : invite.state === 'CANCELLED' ? '已被转出方取消' : invite.state === 'REJECTED' ? '已被拒绝' : '已超时过期' }}」
        </p>
        <p v-if="invite.reason" class="text-xs text-gala-inkMuted">{{ invite.reason }}</p>
        <button
          type="button"
          class="inline-flex min-h-[42px] items-center rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white"
          @click="router.push(authStore.isAuthenticated ? '/tickets' : '/login')"
        >
          {{ authStore.isAuthenticated ? '前往我的电子票' : '前往学生登录页' }}
        </button>
      </div>

      <!-- 异常：转出方填写的目标姓名与已有账号姓名冲突 -->
      <div
        v-else-if="invite.target_account_name_conflict"
        class="rounded-xl border border-red-200 bg-[#FFF5F4] p-4 text-xs leading-relaxed text-red-900"
      >
        系统检测到目标学号已存在注册账号，但转出方填写的接收人姓名与系统登记不一致。请联系转出同学取消本次转让后核准姓名重新发起。
      </div>

      <!-- 分支一：目标接收学号在系统中已有账号 -->
      <template v-else-if="invite.recipient_has_account">
        <div
          v-if="invite.viewer_match_state === 'MATCHED_USER'"
          class="rounded-xl border border-emerald-200 bg-[#F4FBF6] p-4 space-y-3"
        >
          <div class="flex items-center gap-2 text-sm font-semibold text-emerald-950">
            <UserCheck class="h-4 w-4 text-emerald-700" />
            <span>已匹配目标接收人身份：{{ invite.current_user?.name }}（{{ invite.current_user?.student_id }}）</span>
          </div>
          <p class="text-xs leading-relaxed text-emerald-900">
            点击「确认接受电子票」后，票号 NO.{{ invite.ticket_no }} 将立即归入您的名下，您原本已持有的电子票不受影响。
          </p>
          <div class="grid grid-cols-2 gap-3 pt-1">
            <button
              type="button"
              :disabled="acting"
              class="min-h-[46px] rounded-lg border border-stone-300 bg-white text-xs font-semibold text-gala-ink disabled:opacity-60"
              @click="handleReject"
            >
              拒绝接收
            </button>
            <button
              type="button"
              :disabled="acting"
              class="min-h-[46px] rounded-lg bg-gala-crimson text-sm font-semibold text-white disabled:opacity-60"
              @click="handleAccept"
            >
              {{ acting ? '正在处理…' : '确认接受电子票' }}
            </button>
          </div>
        </div>

        <form
          v-else
          class="ticket-stub-card p-5 space-y-3.5 shadow-panel"
          novalidate
          @submit.prevent="handleInlineLogin"
        >
          <div
            v-if="invite.viewer_match_state === 'MISMATCHED_USER'"
            class="rounded-lg border border-amber-200 bg-[#FFF9EC] p-3 text-xs leading-relaxed text-amber-950"
          >
            当前浏览器已登录账号为 <strong>{{ invite.current_user?.name }}（{{ invite.current_user?.student_id }}）</strong>，并非本次邀请指定的接收人。请使用目标接收人账号登录。
          </div>
          <h3 class="text-sm font-bold text-gala-ink">目标学号已有票务账号，请先登录确认</h3>
          <p class="text-xs text-gala-inkMuted">
            验证目标学生本人身份后即可选择接受或拒绝该张电子票。
          </p>

          <div>
            <label class="block text-xs font-medium text-gala-ink">接收人姓名</label>
            <input
              v-model="loginName"
              type="text"
              placeholder="请输入您的真实姓名"
              class="mt-1 block min-h-[42px] w-full rounded-lg border border-gala-border bg-white px-3 text-sm"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">接收人学号</label>
            <input
              v-model="loginSid"
              type="text"
              inputmode="numeric"
              maxlength="8"
              placeholder="请输入您的 7~8 位数字学号"
              class="mt-1 block min-h-[42px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm placeholder:font-sans"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">登录凭证</label>
            <input
              v-model="loginCred"
              type="password"
              placeholder="请输入邮件中的登录凭证"
              class="mt-1 block min-h-[42px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-sm placeholder:font-sans"
            />
          </div>

          <button
            type="submit"
            :disabled="loggingIn"
            class="flex min-h-[44px] w-full items-center justify-center rounded-lg bg-gala-crimson text-sm font-semibold text-white disabled:opacity-60"
          >
            {{ loggingIn ? '正在登录核验…' : '登录并核验接收资格' }}
          </button>
        </form>
      </template>

      <!-- 分支二：新接收同学尚未建立系统账号，走邮箱验证建号 -->
      <template v-else>
        <div
          v-if="invite.viewer_match_state === 'VERIFIED_NEW_EMAIL'"
          class="rounded-xl border border-emerald-200 bg-[#F4FBF6] p-5 space-y-3.5"
        >
          <div class="flex items-center gap-2 text-sm font-semibold text-emerald-950">
            <ShieldCheck class="h-5 w-5 text-emerald-700" />
            <span>邮箱已验证：{{ invite.verified_email_masked }}</span>
          </div>
          <p class="text-xs leading-relaxed text-emerald-900">
            请核对您本人是否为指定接收人（{{ invite.target_name_masked }} / {{ invite.target_student_id_masked }}）。点击「确认接受并建立账号」后，系统将自动创建您的学生票务账号并通过该邮箱发放长期登录凭证。
          </p>
          <div class="grid grid-cols-2 gap-3 pt-1">
            <button
              type="button"
              :disabled="acting"
              class="min-h-[46px] rounded-lg border border-stone-300 bg-white text-xs font-semibold text-gala-ink disabled:opacity-60"
              @click="handleReject"
            >
              拒绝接收
            </button>
            <button
              type="button"
              :disabled="acting"
              class="min-h-[46px] rounded-lg bg-gala-crimson text-sm font-semibold text-white disabled:opacity-60"
              @click="handleAccept"
            >
              {{ acting ? '正在建立账号…' : '确认接受并建立账号' }}
            </button>
          </div>
        </div>

        <div v-else class="ticket-stub-card p-5 space-y-3.5 shadow-panel">
          <div class="flex items-center gap-2 text-sm font-bold text-gala-ink">
            <Mail class="h-4 w-4 text-gala-crimson" />
            <span>新接收同学邮箱验证</span>
          </div>
          <p class="text-xs leading-relaxed text-gala-inkMuted">
            您尚未在本次晚会票务系统中建立账号。请验证本人常用邮箱，接收成功后长期登录凭证将发往该邮箱。
          </p>

          <div>
            <label for="invite-email" class="block text-xs font-medium text-gala-ink">
              本人接收凭证邮箱
            </label>
            <div class="mt-1.5 flex gap-2">
              <input
                id="invite-email"
                v-model="email"
                type="email"
                placeholder="name@stu.neu.edu.cn 或常用邮箱"
                class="min-h-[42px] flex-1 rounded-lg border border-gala-border bg-white px-3 text-sm"
              />
              <button
                type="button"
                :disabled="sendingCode"
                class="min-h-[42px] shrink-0 rounded-lg border border-gala-crimson bg-[#FFFDF9] px-3 text-xs font-semibold text-gala-crimson hover:bg-gala-crimson/5 disabled:opacity-60"
                @click="handleSendEmailCode"
              >
                {{ sendingCode ? '发送中…' : codeSent ? '重新发送' : '获取验证码' }}
              </button>
            </div>
          </div>

          <div>
            <label for="invite-code" class="block text-xs font-medium text-gala-ink">
              6 位邮箱验证码
            </label>
            <input
              id="invite-code"
              v-model="code"
              type="text"
              inputmode="numeric"
              maxlength="6"
              placeholder="请输入6位数字验证码"
              class="mt-1.5 block min-h-[42px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-base tracking-widest"
            />
          </div>

          <button
            type="button"
            :disabled="verifyingCode"
            class="flex min-h-[44px] w-full items-center justify-center rounded-lg bg-gala-crimson text-sm font-semibold text-white disabled:opacity-60"
            @click="handleVerifyEmailCode"
          >
            {{ verifyingCode ? '正在核验验证码…' : '验证邮箱并进入下一步' }}
          </button>
        </div>
      </template>
    </div>
  </MobileFrame>
</template>
