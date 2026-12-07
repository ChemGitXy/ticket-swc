<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import MobileFrame from '@/components/MobileFrame.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import type { PublicEventInfo, TicketListItem } from '@/types/api'
import { formatShanghaiDateTime } from '@/utils/format'
import {
  Ticket,
  ArrowRight,
  Clock,
  MapPin,
  HelpCircle,
  RefreshCw,
} from 'lucide-vue-next'

const authStore = useAuthStore()
const loading = ref(true)
const errorMsg = ref('')
const tickets = ref<TicketListItem[]>([])
const eventInfo = ref<PublicEventInfo | null>(null)
const showContact = ref(false)

async function loadTickets() {
  loading.value = true
  errorMsg.value = ''
  try {
    const res = await apiRequest<{
      event: PublicEventInfo
      items: TicketListItem[]
      total: number
    }>('/tickets', { scope: 'user' })
    eventInfo.value = res.event
    tickets.value = res.items
  } catch (err) {
    errorMsg.value = err instanceof HttpApiError ? err.message : '加载电子票失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(loadTickets)
</script>

<template>
  <MobileFrame title="我的晚会电子票" show-user-nav>
    <!-- 顶部持票人及活动摘要条 -->
    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel">
      <div class="flex items-start justify-between gap-3">
        <div>
          <p class="text-xs text-gala-inkMuted">
            持票学生：<strong class="font-semibold text-gala-ink">{{ authStore.user?.name }}</strong>
            <span class="ml-1.5 font-mono text-[11px]">({{ authStore.user?.student_id }})</span>
          </p>
          <h1 class="mt-1 text-base font-bold text-gala-ink">
            {{ eventInfo?.title || '东北大学软件学院 2027 年元旦晚会' }}
          </h1>
        </div>
        <span
          class="shrink-0 rounded-md bg-gala-crimson/10 px-2.5 py-1 font-mono text-xs font-bold text-gala-crimson tabular-nums"
        >
          {{ tickets.filter((t) => t.status !== 'REVOKED').length }} 张有效票
        </span>
      </div>

      <div v-if="eventInfo" class="mt-3 space-y-1 border-t border-gala-border/60 pt-2.5 text-xs text-gala-inkMuted">
        <p class="flex items-center gap-1.5">
          <Clock class="h-3.5 w-3.5 shrink-0 text-gala-amber" />
          <span>晚会时间：{{ formatShanghaiDateTime(eventInfo.starts_at) }}</span>
        </p>
        <p class="flex items-center gap-1.5">
          <MapPin class="h-3.5 w-3.5 shrink-0 text-gala-amber" />
          <span>晚会地点：{{ eventInfo.venue }}</span>
        </p>
        <p class="text-[11px]">
          转票截止：{{ formatShanghaiDateTime(eventInfo.transfer_deadline) }}
          <span
            class="ml-1 font-medium"
            :class="eventInfo.is_transfer_open ? 'text-emerald-700' : 'text-gala-crimson'"
          >
            （{{ eventInfo.is_transfer_open ? '转票开放中' : '转票已截止' }}）
          </span>
        </p>
      </div>
    </section>

    <!-- 加载骨架态 -->
    <div v-if="loading" class="mt-4 space-y-3">
      <div
        v-for="i in 2"
        :key="i"
        class="h-32 animate-pulse rounded-xl border border-gala-border bg-[#FFFDF9] p-4"
      />
    </div>

    <!-- 网络或接口异常重试 -->
    <div
      v-else-if="errorMsg"
      class="mt-4 rounded-xl border border-red-200 bg-[#FFF5F4] p-5 text-center"
    >
      <p class="text-sm text-red-900">{{ errorMsg }}</p>
      <button
        type="button"
        class="mt-3 inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white"
        @click="loadTickets"
      >
        <RefreshCw class="h-3.5 w-3.5" />
        <span>重新加载</span>
      </button>
    </div>

    <!-- 零票空状态 -->
    <div
      v-else-if="tickets.length === 0"
      class="mt-5 rounded-xl border border-gala-border bg-[#FFFDF9] px-5 py-10 text-center shadow-panel"
    >
      <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-gala-paperWarm text-gala-crimson">
        <Ticket class="h-6 w-6" />
      </div>
      <h2 class="mt-3 text-base font-semibold text-gala-ink">当前名下暂无电子票</h2>
      <p class="mt-1.5 text-xs leading-relaxed text-gala-inkMuted">
        您可能已将所持电子票转让给其他同学。如需核对历史流转情况，可查看转票记录。
      </p>
      <div class="mt-5 flex justify-center gap-3">
        <RouterLink
          to="/transfers"
          class="inline-flex min-h-[42px] items-center rounded-lg border border-gala-border bg-white px-4 text-xs font-semibold text-gala-ink transition hover:bg-gala-paperWarm"
        >
          查看转票记录
        </RouterLink>
      </div>
    </div>

    <!-- 纵向电子票根列表 -->
    <div v-else class="mt-4 space-y-3.5">
      <RouterLink
        v-for="item in tickets"
        :key="item.id"
        :to="`/tickets/${item.id}`"
        class="ticket-stub-card block overflow-hidden shadow-ticket transition duration-150 hover:border-gala-crimson/50 active:scale-[0.995]"
      >
        <div class="h-1.5 w-full bg-gradient-to-r from-gala-crimson via-gala-amber to-gala-crimson" />
        <div class="p-4">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-medium text-gala-inkMuted">票号 · 现场抽奖号码</span>
            <StatusBadge
              kind="ticket"
              :value="item.status !== 'REVOKED' && item.checked_in ? 'CHECKED_IN' : item.status"
            />
          </div>

          <div class="mt-2 flex items-baseline justify-between">
            <span class="font-mono text-3xl font-bold tracking-wider text-gala-crimson tabular-nums">
              NO.{{ item.ticket_no }}
            </span>
            <span class="inline-flex items-center gap-1 text-xs font-semibold text-gala-ink">
              <span>{{ eventInfo?.is_qr_available === false ? '查看票面与转票' : '查看票面与二维码' }}</span>
              <ArrowRight class="h-4 w-4 text-gala-crimson" />
            </span>
          </div>

          <div
            v-if="item.status === 'PENDING_TRANSFER' && item.pending_transfer"
            class="ticket-perforation mt-3.5 pt-3 text-xs text-amber-900"
          >
            正在转让给 <strong>{{ item.pending_transfer.target_name }}</strong>
            （{{ item.pending_transfer.target_student_id }}），对方确认前该票仍归您所有。
          </div>
          <div
            v-else-if="item.status === 'REVOKED'"
            class="ticket-perforation mt-3.5 pt-3 text-xs text-red-800"
          >
            该票已被撤销失效{{ item.revoke_reason ? `：${item.revoke_reason}` : '' }}
          </div>
          <div
            v-else-if="item.checked_in"
            class="ticket-perforation mt-3.5 pt-3 text-xs font-medium text-emerald-800"
          >
            已完成检票入场{{ item.checked_in_at ? `（${formatShanghaiDateTime(item.checked_in_at)}）` : '' }}，该票号仍可参与晚会现场抽奖。
          </div>
          <div
            v-else
            class="ticket-perforation mt-3.5 pt-3 flex items-center justify-between text-xs text-gala-inkMuted"
          >
            <span>点击打开完整电子票保存相册或发起单张转让</span>
          </div>
        </div>
      </RouterLink>
    </div>

    <!-- 底部联系管理员入口 -->
    <div class="mt-6 rounded-xl border border-gala-border/80 bg-[#FFFDF9] px-4 py-3">
      <button
        type="button"
        class="flex min-h-[36px] w-full items-center justify-between text-xs font-medium text-gala-inkMuted"
        @click="showContact = !showContact"
      >
        <span class="inline-flex items-center gap-1.5">
          <HelpCircle class="h-4 w-4 text-gala-crimson" />
          <span>入场须知与联系管理员</span>
        </span>
        <span>{{ showContact ? '收起' : '展开' }}</span>
      </button>
      <div v-if="showContact && eventInfo" class="mt-2.5 space-y-1.5 border-t border-gala-border/60 pt-2.5 text-xs leading-relaxed text-gala-inkMuted">
        <p>{{ eventInfo.description }}</p>
        <p class="font-medium text-gala-ink">{{ eventInfo.contact_info }}</p>
      </div>
    </div>
  </MobileFrame>
</template>
