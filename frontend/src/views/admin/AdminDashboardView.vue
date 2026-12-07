<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { AdminEventInfo } from '@/types/api'
import { formatShanghaiDateTime, triggerBrowserDownload } from '@/utils/format'
import { Download, RefreshCw, ArrowRight, TicketPlus } from 'lucide-vue-next'

interface DashboardData {
  imported_users_count: number
  total_users_count: number
  valid_tickets_count: number
  revoked_tickets_count: number
  pending_transfers_count: number
  completed_transfers_count: number
  mail_completion_rate: number
  mail_summary: {
    total: number
    draft: number
    queued: number
    sending: number
    sent: number
    retry_wait: number
    failed: number
  }
  event: AdminEventInfo
}

const toast = useToastStore()
const loading = ref(true)
const stats = ref<DashboardData | null>(null)

const poolIssuedPercent = computed(() => {
  if (!stats.value || stats.value.event.total_capacity <= 0) return 0
  return Math.min(
    100,
    Math.round((stats.value.event.issued_ticket_count / stats.value.event.total_capacity) * 1000) /
      10,
  )
})

async function loadStats() {
  loading.value = true
  try {
    stats.value = await apiRequest<DashboardData>('/admin/dashboard', { scope: 'admin' })
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '加载仪表盘统计失败')
  } finally {
    loading.value = false
  }
}

function downloadExport() {
  triggerBrowserDownload('/api/v1/admin/export/tickets')
}

onMounted(loadStats)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight text-gala-ink">票务运行总览</h2>
        <p class="mt-1 text-sm text-gala-inkMuted">
          实时查看名单导入、电子票归属、单张转票与凭证邮件发送进度。
        </p>
      </div>
      <div class="flex items-center gap-2.5">
        <button
          type="button"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-3.5 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm"
          @click="loadStats"
        >
          <RefreshCw class="h-3.5 w-3.5" />
          <span>刷新数据</span>
        </button>
        <button
          type="button"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white hover:bg-gala-crimsonDark"
          @click="downloadExport"
        >
          <Download class="h-3.5 w-3.5" />
          <span>{{ stats?.event.is_transfer_open ? '导出当前持票临时快照' : '导出最终有效持票名单' }}</span>
        </button>
      </div>
    </div>

    <div v-if="loading" class="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
      <div v-for="i in 5" :key="i" class="h-28 animate-pulse rounded-xl border border-gala-border bg-[#FFFDF9]" />
    </div>

    <template v-else-if="stats">
      <!-- 票池容量与余票发放总览 -->
      <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 class="text-base font-bold text-gala-ink">票池容量与发放进度</h3>
            <p class="mt-0.5 text-xs text-gala-inkMuted">
              当前号段：
              <span class="font-mono font-semibold text-gala-ink">
                {{ String(stats.event.ticket_min).padStart(stats.event.ticket_width, '0') }}
                ~
                {{ String(stats.event.ticket_max).padStart(stats.event.ticket_width, '0') }}
              </span>
              ，已发放占比 <span class="font-mono font-semibold text-gala-crimson">{{ poolIssuedPercent }}%</span>
            </p>
          </div>
          <RouterLink
            to="/admin/tickets"
            class="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-gala-crimson/30 bg-[#FFF5F4] px-3.5 text-xs font-semibold text-gala-crimson hover:bg-gala-crimson hover:text-white transition"
          >
            <TicketPlus class="h-4 w-4" />
            <span>手动分配余票</span>
          </RouterLink>
        </div>

        <div class="mt-4 grid gap-3 sm:grid-cols-3">
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/60 px-4 py-3">
            <span class="text-xs text-gala-inkMuted">设定总票数</span>
            <p class="mt-1 font-mono text-2xl font-bold text-gala-ink tabular-nums">
              {{ stats.event.total_capacity }}
              <span class="text-xs font-sans font-normal text-gala-inkMuted">张</span>
            </p>
          </div>
          <div class="rounded-lg border border-gala-border/70 bg-gala-paper/60 px-4 py-3">
            <span class="text-xs text-gala-inkMuted">已发放票数（含有效与已撤销）</span>
            <p class="mt-1 font-mono text-2xl font-bold text-gala-crimson tabular-nums">
              {{ stats.event.issued_ticket_count }}
              <span class="text-xs font-sans font-normal text-gala-inkMuted">张</span>
            </p>
          </div>
          <div class="rounded-lg border border-emerald-200 bg-emerald-50/70 px-4 py-3">
            <span class="text-xs text-emerald-900">剩余可分配余票</span>
            <p class="mt-1 font-mono text-2xl font-bold text-emerald-800 tabular-nums">
              {{ stats.event.available_ticket_count }}
              <span class="text-xs font-sans font-normal text-emerald-900/80">张</span>
            </p>
          </div>
        </div>

        <div class="mt-3.5">
          <div class="h-2.5 w-full overflow-hidden rounded-full bg-stone-200">
            <div
              class="h-full rounded-full bg-gala-crimson transition-all duration-300"
              :style="{ width: `${poolIssuedPercent}%` }"
            />
          </div>
        </div>
      </section>

      <!-- 核心五项指标 -->
      <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel">
          <span class="text-xs font-medium text-gala-inkMuted">初始导入人数</span>
          <p class="mt-2 font-mono text-3xl font-bold text-gala-ink tabular-nums">
            {{ stats.imported_users_count }}
          </p>
          <p class="mt-1 text-xs text-gala-inkMuted">系统总账号 {{ stats.total_users_count }} 人</p>
        </div>

        <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel">
          <span class="text-xs font-medium text-gala-inkMuted">当前有效票数</span>
          <p class="mt-2 font-mono text-3xl font-bold text-gala-crimson tabular-nums">
            {{ stats.valid_tickets_count }}
          </p>
          <p class="mt-1 text-xs text-gala-inkMuted">已撤销 {{ stats.revoked_tickets_count }} 张</p>
        </div>

        <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel">
          <span class="text-xs font-medium text-gala-inkMuted">待处理转票数</span>
          <p class="mt-2 font-mono text-3xl font-bold text-amber-700 tabular-nums">
            {{ stats.pending_transfers_count }}
          </p>
          <p class="mt-1 text-xs text-gala-inkMuted">等待接收方确认</p>
        </div>

        <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel">
          <span class="text-xs font-medium text-gala-inkMuted">累计成功转票</span>
          <p class="mt-2 font-mono text-3xl font-bold text-emerald-700 tabular-nums">
            {{ stats.completed_transfers_count }}
          </p>
          <p class="mt-1 text-xs text-gala-inkMuted">已完成归属及二维码刷新</p>
        </div>

        <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel">
          <span class="text-xs font-medium text-gala-inkMuted">邮件提交完成率</span>
          <p class="mt-2 font-mono text-3xl font-bold text-gala-ink tabular-nums">
            {{ stats.mail_completion_rate }}%
          </p>
          <p class="mt-1 text-xs text-gala-inkMuted">
            待确认草稿 {{ stats.mail_summary.draft }} 封
          </p>
        </div>
      </div>

      <!-- 活动配置与邮件任务分栏 -->
      <div class="grid gap-5 lg:grid-cols-2">
        <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-3">
          <div class="flex items-center justify-between">
            <h3 class="text-base font-bold text-gala-ink">当前晚会与号段配置</h3>
            <RouterLink
              to="/admin/event"
              class="inline-flex items-center gap-1 text-xs font-semibold text-gala-crimson hover:underline"
            >
              <span>修改配置</span>
              <ArrowRight class="h-3.5 w-3.5" />
            </RouterLink>
          </div>
          <dl class="grid grid-cols-1 gap-2.5 text-sm sm:grid-cols-2">
            <div>
              <dt class="text-xs text-gala-inkMuted">晚会名称</dt>
              <dd class="font-medium text-gala-ink">{{ stats.event.title }}</dd>
            </div>
            <div>
              <dt class="text-xs text-gala-inkMuted">晚会主题</dt>
              <dd class="font-medium text-gala-ink">{{ stats.event.theme }}</dd>
            </div>
            <div>
              <dt class="text-xs text-gala-inkMuted">晚会开始时间</dt>
              <dd class="font-mono text-xs text-gala-ink">
                {{ formatShanghaiDateTime(stats.event.starts_at) }}
              </dd>
            </div>
            <div>
              <dt class="text-xs text-gala-inkMuted">全局转票截止时间</dt>
              <dd class="font-mono text-xs">
                <span>{{ formatShanghaiDateTime(stats.event.transfer_deadline) }}</span>
                <span
                  class="ml-1.5 rounded px-1.5 py-0.5 font-sans text-[11px] font-semibold"
                  :class="
                    stats.event.is_transfer_open
                      ? 'bg-emerald-50 text-emerald-800'
                      : 'bg-red-50 text-red-800'
                  "
                >
                  {{ stats.event.is_transfer_open ? '未截止' : '已截止' }}
                </span>
              </dd>
            </div>
            <div>
              <dt class="text-xs text-gala-inkMuted">票号池范围与显示位数</dt>
              <dd class="font-mono text-xs text-gala-ink">
                {{ String(stats.event.ticket_min).padStart(stats.event.ticket_width, '0') }}
                ~
                {{ String(stats.event.ticket_max).padStart(stats.event.ticket_width, '0') }}
                （共 {{ stats.event.total_capacity }} 张，剩余 {{ stats.event.available_ticket_count }} 张）
              </dd>
            </div>
          </dl>
        </section>

        <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-3">
          <div class="flex items-center justify-between">
            <h3 class="text-base font-bold text-gala-ink">凭证与通知邮件队列状态</h3>
            <RouterLink
              to="/admin/mail"
              class="inline-flex items-center gap-1 text-xs font-semibold text-gala-crimson hover:underline"
            >
              <span>管理发送与重试</span>
              <ArrowRight class="h-3.5 w-3.5" />
            </RouterLink>
          </div>
          <div class="grid grid-cols-3 gap-3 pt-1 text-center">
            <div class="rounded-lg bg-stone-100 p-3">
              <p class="text-xs text-gala-inkMuted">待确认发送</p>
              <p class="mt-1 font-mono text-xl font-bold">{{ stats.mail_summary.draft }}</p>
            </div>
            <div class="rounded-lg bg-amber-50 p-3">
              <p class="text-xs text-amber-900">排队/发送中</p>
              <p class="mt-1 font-mono text-xl font-bold text-amber-900">
                {{ stats.mail_summary.queued + stats.mail_summary.sending + stats.mail_summary.retry_wait }}
              </p>
            </div>
            <div class="rounded-lg bg-emerald-50 p-3">
              <p class="text-xs text-emerald-900">SMTP已受理</p>
              <p class="mt-1 font-mono text-xl font-bold text-emerald-800">
                {{ stats.mail_summary.sent }}
              </p>
            </div>
          </div>
          <p v-if="stats.mail_summary.failed > 0" class="rounded-lg border border-red-200 bg-[#FFF5F4] px-3 py-2 text-xs text-red-900">
            当前有 <strong>{{ stats.mail_summary.failed }}</strong> 封邮件发送失败，请前往「凭证邮件分发」查看原因并重试或修正邮箱重置凭证。
          </p>
          <p v-else class="text-xs text-gala-inkMuted">
            说明：导入名单确认分票后，初始登录凭证处于「待确认发送」状态，需由管理员在邮件页面手动确认后才会批量发出。
          </p>
        </section>
      </div>
    </template>
  </div>
</template>
