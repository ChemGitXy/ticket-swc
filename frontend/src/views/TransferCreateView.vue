<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import MobileFrame from '@/components/MobileFrame.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { TicketDetail } from '@/types/api'
import {
  copyTextSafely,
  formatShanghaiDateTime,
  sanitizeInvisibleText,
  validatePersonName,
  validateStudentId,
} from '@/utils/format'
import { Copy, Check, AlertTriangle, ArrowLeft } from 'lucide-vue-next'

const route = useRoute()
const router = useRouter()
const toast = useToastStore()

const ticketId = computed(() => String(route.params.id || ''))
const detail = ref<TicketDetail | null>(null)
const loading = ref(true)
const submitting = ref(false)
const errorMsg = ref('')

const targetName = ref('')
const targetStudentId = ref('')
const confirmedIdentity = ref(false)

const createdInviteUrl = ref('')
const createdExpiresAt = ref('')
const copied = ref(false)

onMounted(async () => {
  try {
    const res = await apiRequest<TicketDetail>(`/tickets/${ticketId.value}`, {
      scope: 'user',
    })
    detail.value = res
    if (!res.can_transfer) {
      errorMsg.value = '当前电子票处于不可转让状态或已过转票截止时间'
    }
  } catch (err) {
    errorMsg.value = err instanceof HttpApiError ? err.message : '加载票据信息失败'
  } finally {
    loading.value = false
  }
})

async function handleCreateTransfer() {
  errorMsg.value = ''
  const rawName = sanitizeInvisibleText(targetName.value)
  const rawSid = sanitizeInvisibleText(targetStudentId.value)
  if (!rawName || !rawSid) {
    errorMsg.value = '请完整填写接收方真实姓名与学号'
    return
  }
  const nameRes = validatePersonName(rawName, '接收方姓名')
  if (nameRes.error) {
    errorMsg.value = nameRes.error
    return
  }
  const sidRes = validateStudentId(rawSid, '接收方学号')
  if (sidRes.error) {
    errorMsg.value = sidRes.error
    return
  }
  const cleanName = nameRes.value
  const cleanSid = sidRes.value
  if (!confirmedIdentity.value) {
    errorMsg.value = '请先勾选确认已核对接收方姓名与学号无误'
    return
  }

  submitting.value = true
  try {
    const res = await apiRequest<{
      transfer: {
        id: string
        expires_at: string
      }
      invite_url: string
    }>(`/tickets/${ticketId.value}/transfers`, {
      method: 'POST',
      scope: 'user',
      body: {
        target_name: cleanName,
        target_student_id: cleanSid,
      },
    })
    createdInviteUrl.value = res.invite_url
    createdExpiresAt.value = res.transfer.expires_at
    toast.success('一次性接收链接已生成，请复制并私聊发送给接收同学')
  } catch (err) {
    errorMsg.value = err instanceof HttpApiError ? err.message : '发起转票失败，请重试'
  } finally {
    submitting.value = false
  }
}

async function handleCopyLink() {
  if (!createdInviteUrl.value) return
  const ok = await copyTextSafely(createdInviteUrl.value)
  if (ok) {
    copied.value = true
    toast.success('接收链接已复制到剪贴板')
    setTimeout(() => {
      copied.value = false
    }, 2500)
  } else {
    toast.info('请长按下方文本框手动全选复制链接')
  }
}
</script>

<template>
  <MobileFrame title="发起单张转票" :back-to="`/tickets/${ticketId}`">
    <div v-if="loading" class="h-56 animate-pulse rounded-2xl border border-gala-border bg-[#FFFDF9]" />

    <!-- 生成成功展示一次性邀请链接 -->
    <div v-else-if="createdInviteUrl && detail" class="space-y-4">
      <div class="ticket-stub-card p-5 shadow-ticket">
        <span class="inline-flex rounded-md bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-800 border border-emerald-200">
          转票邀请已创建 · 待对方确认
        </span>
        <h2 class="mt-3 text-lg font-bold text-gala-ink">
          票号 NO.{{ detail.ticket_no }} 专属接收链接
        </h2>
        <p class="mt-1.5 text-xs leading-relaxed text-gala-inkMuted">
          请将下方一次性链接单独发送给
          <strong class="text-gala-ink">{{ targetName.trim() }}（{{ targetStudentId.trim() }}）</strong>。
          对方在 {{ formatShanghaiDateTime(createdExpiresAt) }} 前打开并点击接受后，转票正式生效。
        </p>

        <div class="mt-4">
          <label class="block text-xs font-medium text-gala-inkMuted">
            一次性转票接收链接（若一键复制受限可长按全选复制）
          </label>
          <textarea
            readonly
            rows="3"
            :value="createdInviteUrl"
            class="mt-1.5 w-full rounded-lg border border-gala-border bg-gala-paper px-3 py-2.5 font-mono text-xs text-gala-ink focus:outline-none"
            @focus="($event.target as HTMLTextAreaElement).select()"
          />
        </div>

        <button
          type="button"
          class="mt-3 flex min-h-[46px] w-full items-center justify-center gap-2 rounded-lg bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark"
          @click="handleCopyLink"
        >
          <Check v-if="copied" class="h-4 w-4" />
          <Copy v-else class="h-4 w-4" />
          <span>{{ copied ? '已复制接收链接' : '一键复制接收链接' }}</span>
        </button>

        <div class="mt-4 rounded-lg border border-amber-200 bg-[#FFF9EC] p-3 text-xs leading-relaxed text-amber-950">
          安全说明：系统仅保存链接哈希值，完整链接仅在当前页面展示一次。若不慎关闭且未保存链接，只需返回票详情页取消本次转让，即可立即重新生成。
        </div>
      </div>

      <button
        type="button"
        class="flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-xl border border-gala-border bg-[#FFFDF9] text-xs font-semibold text-gala-ink"
        @click="router.push(`/tickets/${ticketId}`)"
      >
        <ArrowLeft class="h-4 w-4" />
        <span>返回电子票详情查看接收状态</span>
      </button>
    </div>

    <!-- 填写接收方资料表单 -->
    <form
      v-else-if="detail"
      class="ticket-stub-card p-5 shadow-ticket space-y-4"
      novalidate
      @submit.prevent="handleCreateTransfer"
    >
      <div class="border-b border-gala-border/70 pb-3.5">
        <span class="text-xs text-gala-inkMuted">即将转让的电子票（每次仅限单张）</span>
        <p class="mt-0.5 font-mono text-2xl font-bold text-gala-crimson tabular-nums">
          NO.{{ detail.ticket_no }}
        </p>
        <p class="mt-1 text-xs text-gala-inkMuted">
          转票成功后票号保持不变，您将立即失去该票的访问权。
        </p>
      </div>

      <div
        v-if="errorMsg"
        role="alert"
        class="rounded-lg border border-red-200 bg-[#FFF5F4] px-3.5 py-2.5 text-xs text-red-800"
      >
        {{ errorMsg }}
      </div>

      <div>
        <label for="target-name" class="block text-xs font-medium text-gala-ink">
          接收同学真实姓名
        </label>
        <input
          id="target-name"
          v-model="targetName"
          type="text"
          placeholder="请输入接收方真实姓名"
          class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 text-sm text-gala-ink focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
        />
      </div>

      <div>
        <label for="target-sid" class="block text-xs font-medium text-gala-ink">
          接收同学学号
        </label>
        <input
          id="target-sid"
          v-model="targetStudentId"
          type="text"
          inputmode="numeric"
          maxlength="8"
          placeholder="请输入接收方 7~8 位数字学号（保留前导0）"
          class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 font-mono text-sm text-gala-ink placeholder:font-sans focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
        />
      </div>

      <div class="flex items-start gap-2 rounded-lg bg-gala-paper p-3 text-xs leading-relaxed text-gala-inkMuted">
        <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-gala-amber" />
        <span>
          接收方打开邀请链接时，系统将严格校验目标姓名与学号；一旦填写有误，对方将无法完成接收。链接有效期为 24 小时且不晚于全局转票截止时间。
        </span>
      </div>

      <label class="flex cursor-pointer items-start gap-2.5 pt-1 text-xs text-gala-ink">
        <input
          v-model="confirmedIdentity"
          type="checkbox"
          class="mt-0.5 h-4 w-4 rounded border-gala-border text-gala-crimson focus:ring-gala-crimson"
        />
        <span>我已与接收同学核实本人真实姓名与学号，确认将票号 NO.{{ detail.ticket_no }} 转让给对方。</span>
      </label>

      <button
        type="submit"
        :disabled="submitting || !detail.can_transfer"
        class="flex min-h-[46px] w-full items-center justify-center rounded-lg bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark disabled:cursor-not-allowed disabled:opacity-60"
      >
        {{ submitting ? '正在生成专属接收链接…' : '生成一次性转票接收链接' }}
      </button>
    </form>
  </MobileFrame>
</template>
