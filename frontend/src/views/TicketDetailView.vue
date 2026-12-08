<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import MobileFrame from '@/components/MobileFrame.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { TicketDetail } from '@/types/api'
import { formatShanghaiDateTime, isWeChatBrowser } from '@/utils/format'
import {
  Download,
  Send,
  ShieldAlert,
  Maximize2,
  X,
  Undo2,
  RefreshCw,
  Clock,
  QrCode,
} from 'lucide-vue-next'

const route = useRoute()
const router = useRouter()
const toast = useToastStore()

const ticketId = computed(() => String(route.params.id || ''))
const detail = ref<TicketDetail | null>(null)
const loading = ref(true)
const errorMsg = ref('')
const imageLoaded = ref(false)
const showFullscreenImage = ref(false)
const showLargeQr = ref(false)
const showCancelConfirm = ref(false)
const cancelling = ref(false)
const inWeChat = isWeChatBrowser()

async function fetchDetail() {
  loading.value = true
  errorMsg.value = ''
  try {
    detail.value = await apiRequest<TicketDetail>(`/tickets/${ticketId.value}`, {
      scope: 'user',
    })
  } catch (err) {
    errorMsg.value = err instanceof HttpApiError ? err.message : '读取票面信息失败'
  } finally {
    loading.value = false
  }
}

function triggerDownload() {
  if (!detail.value?.image_url) return
  if (inWeChat) {
    showFullscreenImage.value = true
    toast.info('请直接长按屏幕中的完整电子票图片保存至手机相册')
    return
  }
  const link = document.createElement('a')
  link.href = `/api/v1/tickets/${detail.value.id}/image?download=true&rev=${detail.value.revision}`
  link.download = `晚会电子票_${detail.value.ticket_no}.png`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  toast.success('已开始下载高清电子票图片，您也可直接长按票面保存')
}

async function confirmCancelTransfer() {
  if (!detail.value?.pending_transfer) return
  cancelling.value = true
  try {
    await apiRequest(`/transfers/${detail.value.pending_transfer.id}/cancel`, {
      method: 'POST',
      scope: 'user',
    })
    showCancelConfirm.value = false
    toast.success('已取消本次转票请求，电子票恢复为正常持有状态')
    await fetchDetail()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '取消失败，请刷新确认最新状态')
    await fetchDetail()
  } finally {
    cancelling.value = false
  }
}

onMounted(fetchDetail)
</script>

<template>
  <MobileFrame title="电子票详情" back-to="/tickets" show-user-nav>
    <div v-if="loading" class="space-y-4">
      <div class="aspect-[2/3] w-full animate-pulse rounded-2xl border border-gala-border bg-[#FFFDF9]" />
    </div>

    <div
      v-else-if="errorMsg"
      class="rounded-xl border border-red-200 bg-[#FFF5F4] p-6 text-center"
    >
      <p class="text-sm font-medium text-red-900">{{ errorMsg }}</p>
      <div class="mt-4 flex justify-center gap-3">
        <button
          type="button"
          class="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg border border-gala-border bg-white px-4 text-xs font-semibold text-gala-ink"
          @click="router.push('/tickets')"
        >
          返回我的票夹
        </button>
        <button
          type="button"
          class="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white"
          @click="fetchDetail"
        >
          <RefreshCw class="h-3.5 w-3.5" />
          <span>重试</span>
        </button>
      </div>
    </div>

    <div v-else-if="detail" class="space-y-4">
      <!-- 顶部票号与当前状态摘要 -->
      <div class="flex items-center justify-between rounded-xl border border-gala-border bg-[#FFFDF9] px-4 py-3">
        <div>
          <span class="text-xs text-gala-inkMuted">抽奖号码 / 唯一票号</span>
          <p class="font-mono text-2xl font-bold text-gala-crimson tabular-nums">
            NO.{{ detail.ticket_no }}
          </p>
        </div>
        <StatusBadge
          kind="ticket"
          :value="detail.status !== 'REVOKED' && detail.checked_in ? 'CHECKED_IN' : detail.status"
        />
      </div>

      <!-- 已完成检票入场提示 -->
      <div
        v-if="detail.checked_in"
        class="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900"
      >
        <p class="font-semibold">
          该电子票已完成检票入场{{ detail.checked_in_at ? `（入场时间：${formatShanghaiDateTime(detail.checked_in_at)}）` : '' }}
        </p>
        <p class="mt-0.5 text-emerald-800">
          已检票的电子票不可重复入场或再次转让，您的票号 NO.{{ detail.ticket_no }} 仍有效参与晚会现场抽奖。
        </p>
      </div>

      <!-- 转票期间二维码暂未开放提示卡 -->
      <div
        v-if="detail.can_render_image && detail.is_qr_available === false"
        class="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-[#FFF8EB] p-3.5 text-xs leading-relaxed text-amber-950"
      >
        <Clock class="mt-0.5 h-4 w-4 shrink-0 text-gala-crimson" />
        <div>
          <p class="font-semibold text-gala-crimson">
            {{
              detail.event.qr_display_mode === 'after_transfer_deadline'
                ? `入场检票二维码将于转票截止（${formatShanghaiDateTime(detail.event.transfer_deadline)}）后自动开放`
                : '入场检票二维码当前暂未开放'
            }}
          </p>
          <p class="mt-0.5 text-amber-900">
            为防止转票前的旧二维码截图外流失效，转票结束前仅展示抽奖票号与票面预览；请于转票截止后重新打开本页保存带二维码的正式电子票。
          </p>
        </div>
      </div>

      <!-- 现场入场大号检票码快捷入口（暖金红纸风格，点开纯白大屏秒扫） -->
      <button
        v-if="detail.can_render_image && detail.is_qr_available !== false && detail.qr_url"
        type="button"
        class="flex min-h-[50px] w-full items-center justify-center gap-2 rounded-xl border border-gala-amber bg-gradient-to-r from-[#FFF9EC] via-[#FFF2D6] to-[#FFF9EC] px-4 text-sm font-semibold text-[#8F1D14] shadow-panel transition hover:border-gala-crimson hover:from-[#FFF3DA] hover:to-[#FFE9BD] active:scale-[0.995]"
        @click="showLargeQr = true"
      >
        <QrCode class="h-5 w-5 text-gala-crimson" />
        <span>出示大号检票码（现场扫码更快）</span>
      </button>

      <!-- 完整合成高清电子票主体区域 -->
      <div v-if="detail.can_render_image && detail.image_url" class="space-y-2.5">
        <div class="relative overflow-hidden rounded-2xl border border-gala-border bg-[#FFFDF9] shadow-ticket">
          <div
            v-if="!imageLoaded"
            class="flex aspect-[2/3] w-full items-center justify-center text-xs text-gala-inkMuted"
          >
            正在生成高清票面与检票二维码…
          </div>
          <img
            :src="detail.image_url"
            :alt="`晚会电子票 NO.${detail.ticket_no}`"
            class="block w-full select-auto"
            @load="imageLoaded = true"
          />
          <button
            type="button"
            class="absolute right-3 top-3 inline-flex min-h-[36px] items-center gap-1 rounded-lg bg-black/65 px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-black/80"
            @click="showFullscreenImage = true"
          >
            <Maximize2 class="h-3.5 w-3.5" />
            <span>大图预览</span>
          </button>
        </div>

        <!-- 微信与手机浏览器长按保存明确指引 -->
        <div class="rounded-xl border border-amber-200 bg-[#FFF9EC] px-3.5 py-2.5 text-xs leading-relaxed text-amber-950">
          <p class="font-semibold">
            {{ inWeChat ? '微信内保存方式：请直接长按上方完整票面图片，选择「保存到手机」存入相册。' : '保存提示：在微信或手机浏览器中可直接长按上方票面图片存入相册，或点击下方保存按钮。' }}
          </p>
        </div>
      </div>

      <!-- 被撤销异常票提示 -->
      <div
        v-else
        class="rounded-xl border border-red-200 bg-[#FFF5F4] p-5 text-xs leading-relaxed text-red-900"
      >
        <p class="text-sm font-semibold">该电子票已被管理员撤销，二维码已停止展示</p>
        <p v-if="detail.revoke_reason" class="mt-1">撤销原因：{{ detail.revoke_reason }}</p>
      </div>

      <!-- 待处理转票状态卡片与取消入口 -->
      <div
        v-if="detail.status === 'PENDING_TRANSFER' && detail.pending_transfer"
        class="rounded-xl border border-amber-300 bg-[#FFF8EB] p-4 space-y-2.5"
      >
        <div class="flex items-center justify-between">
          <span class="text-xs font-semibold text-amber-950">当前存在待对方确认的转票邀请</span>
          <span class="text-[11px] text-amber-800">
            有效期至 {{ formatShanghaiDateTime(detail.pending_transfer.expires_at) }}
          </span>
        </div>
        <p class="text-xs leading-relaxed text-amber-900">
          目标接收人：<strong>{{ detail.pending_transfer.target_name }}</strong>
          （学号：<span class="font-mono">{{ detail.pending_transfer.target_student_id }}</span>）。
          在对方点击确认接受之前，该电子票仍属于您；若需撤回或重发链接，可随时取消本次转让。
        </p>
        <button
          type="button"
          class="inline-flex min-h-[42px] w-full items-center justify-center gap-1.5 rounded-lg border border-amber-400 bg-white px-4 text-xs font-semibold text-amber-950 transition hover:bg-amber-50"
          @click="showCancelConfirm = true"
        >
          <Undo2 class="h-4 w-4" />
          <span>取消本次转让</span>
        </button>
      </div>

      <!-- 隐私与防伪边界说明 -->
      <div class="flex items-start gap-2 rounded-xl border border-gala-border/80 bg-[#FFFDF9] p-3.5 text-xs leading-relaxed text-gala-inkMuted">
        <ShieldAlert class="mt-0.5 h-4 w-4 shrink-0 text-gala-crimson" />
        <div>
          <p class="font-medium text-gala-ink">个人信息与检票安全提示</p>
          <p class="mt-0.5">
            检票二维码编码了您的学号与唯一票号，请勿截图发至朋友圈或公开群聊。转票成功后系统将以新持票人身份重新生成票面，现场以截止后的最终有效持票名单为准。
          </p>
        </div>
      </div>

      <!-- 底部主操作栏 -->
      <div v-if="detail.can_render_image" class="grid grid-cols-2 gap-3 pt-1">
        <button
          type="button"
          class="inline-flex min-h-[46px] items-center justify-center gap-1.5 rounded-xl bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark"
          @click="triggerDownload"
        >
          <Download class="h-4 w-4" />
          <span>{{ inWeChat ? '全屏长按存图' : '保存电子票' }}</span>
        </button>

        <RouterLink
          v-if="detail.can_transfer"
          :to="`/tickets/${detail.id}/transfer`"
          class="inline-flex min-h-[46px] items-center justify-center gap-1.5 rounded-xl border border-gala-crimson bg-[#FFFDF9] px-4 text-sm font-semibold text-gala-crimson transition hover:bg-gala-crimson/5"
        >
          <Send class="h-4 w-4" />
          <span>转让此票</span>
        </RouterLink>
        <button
          v-else
          type="button"
          disabled
          class="inline-flex min-h-[46px] cursor-not-allowed items-center justify-center rounded-xl border border-gala-border bg-stone-100 px-4 text-xs font-medium text-stone-500"
        >
          {{
            detail.checked_in
              ? '已完成检票'
              : detail.status === 'PENDING_TRANSFER'
                ? '待接收确认中'
                : '转票已截止'
          }}
        </button>
      </div>
    </div>

    <!-- 纯白底大号检票码弹层（专供现场扫码枪秒扫） -->
    <div
      v-if="showLargeQr && detail?.qr_url"
      class="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 safe-bottom"
      role="dialog"
      aria-modal="true"
      @click.self="showLargeQr = false"
    >
      <div class="w-full max-w-sm overflow-hidden rounded-2xl bg-white shadow-ticket">
        <div class="flex items-center justify-between border-b border-stone-100 bg-gala-crimson px-5 py-3.5 text-white">
          <div>
            <p class="text-[11px] opacity-90">现场入场专用检票码</p>
            <p class="font-mono text-lg font-bold tracking-wider">NO.{{ detail.ticket_no }}</p>
          </div>
          <button
            type="button"
            class="inline-flex h-9 w-9 items-center justify-center rounded-full bg-white/15 text-white"
            aria-label="关闭大号检票码"
            @click="showLargeQr = false"
          >
            <X class="h-5 w-5" />
          </button>
        </div>

        <div class="flex flex-col items-center bg-white px-6 py-6">
          <img
            :src="detail.qr_url"
            :alt="`检票二维码 NO.${detail.ticket_no}`"
            class="h-72 w-72 max-h-[76vw] max-w-[76vw] object-contain"
            style="image-rendering: pixelated;"
          />
          <p class="mt-3 text-sm font-semibold text-gala-ink">
            {{ detail.owner_name_masked }}（{{ detail.owner_student_id_masked }}）
          </p>
          <p class="mt-1.5 text-center text-xs text-stone-500">
            请调高手机屏幕亮度，将二维码对准检票扫码口
          </p>
        </div>
      </div>
    </div>

    <!-- 全屏大图长按保存弹层 -->
    <div
      v-if="showFullscreenImage && detail?.image_url"
      class="fixed inset-0 z-50 flex flex-col bg-black/90 p-4 safe-bottom"
      role="dialog"
      aria-modal="true"
    >
      <div class="flex items-center justify-between pb-3 text-white">
        <span class="text-xs font-medium">长按下方完整电子票图片即可保存至手机相册</span>
        <button
          type="button"
          class="inline-flex h-10 w-10 items-center justify-center rounded-full bg-white/15 text-white"
          aria-label="关闭大图预览"
          @click="showFullscreenImage = false"
        >
          <X class="h-5 w-5" />
        </button>
      </div>
      <div class="flex flex-1 items-center justify-center overflow-auto">
        <img
          :src="detail.image_url"
          :alt="`晚会电子票 NO.${detail.ticket_no}`"
          class="max-h-full max-w-full rounded-lg object-contain"
        />
      </div>
    </div>

    <!-- 取消转票二次确认弹窗 -->
    <div
      v-if="showCancelConfirm"
      class="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="w-full max-w-sm rounded-2xl border border-gala-border bg-[#FFFDF9] p-5 shadow-ticket">
        <h3 class="text-base font-bold text-gala-ink">确认取消本次票据转让？</h3>
        <p class="mt-2 text-xs leading-relaxed text-gala-inkMuted">
          取消后，您此前发送给对方的接收链接将立即作废，票号 NO.{{ detail?.ticket_no }} 恢复为正常持有状态。
        </p>
        <div class="mt-5 flex gap-3">
          <button
            type="button"
            class="min-h-[42px] flex-1 rounded-lg border border-gala-border bg-white text-xs font-semibold text-gala-ink"
            @click="showCancelConfirm = false"
          >
            暂不取消
          </button>
          <button
            type="button"
            :disabled="cancelling"
            class="min-h-[42px] flex-1 rounded-lg bg-gala-crimson text-xs font-semibold text-white disabled:opacity-60"
            @click="confirmCancelTransfer"
          >
            {{ cancelling ? '正在取消…' : '确认取消转让' }}
          </button>
        </div>
      </div>
    </div>
  </MobileFrame>
</template>
