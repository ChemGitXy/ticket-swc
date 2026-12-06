<script setup lang="ts">
import { onMounted, ref } from 'vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { formatShanghaiDateTime, mailKindLabel } from '@/utils/format'
import { Send, RotateCcw, RefreshCw, Search } from 'lucide-vue-next'

interface MailJobItem {
  id: string
  user_id: string | null
  user_name: string | null
  student_id: string | null
  recipient: string
  kind: string
  credential_version: number | null
  state: string
  attempts: number
  max_attempts: number
  last_error: string | null
  sent_at: string | null
  created_at: string
}

interface MailListResponse {
  items: MailJobItem[]
  total: number
  page: number
  page_size: number
  provider: string
  summary: {
    total: number
    draft: number
    queued: number
    sending: number
    sent: number
    retry_wait: number
    failed: number
  }
}

const toast = useToastStore()
const loading = ref(true)
const page = ref(1)
const stateFilter = ref('')
const keyword = ref('')
const data = ref<MailListResponse | null>(null)
const showConfirmModal = ref(false)
const dispatching = ref(false)
const retrying = ref(false)

async function loadJobs() {
  loading.value = true
  try {
    data.value = await apiRequest<MailListResponse>('/admin/mail/jobs', {
      scope: 'admin',
      params: {
        page: page.value,
        page_size: 20,
        state: stateFilter.value || undefined,
        keyword: keyword.value.trim() || undefined,
      },
    })
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '查询邮件任务失败')
  } finally {
    loading.value = false
  }
}

async function handleConfirmSendDrafts() {
  dispatching.value = true
  try {
    const res = await apiRequest<{ queued_count: number }>('/admin/mail/send', {
      method: 'POST',
      scope: 'admin',
      body: { confirm: true },
    })
    showConfirmModal.value = false
    toast.success(`已将 ${res.queued_count} 封待发凭证邮件加入发送队列，后台 Worker 正在按配额异步发送`)
    await loadJobs()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '启动批量发信失败')
  } finally {
    dispatching.value = false
  }
}

async function handleRetrySingle(jobId: string) {
  retrying.value = true
  try {
    const res = await apiRequest<{ retried_count: number }>('/admin/mail/retry', {
      method: 'POST',
      scope: 'admin',
      body: { job_ids: [jobId], retry_all_failed: false },
    })
    toast.success(`已重新入队 ${res.retried_count} 封邮件（保持同一凭证版本）`)
    await loadJobs()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '重试失败')
  } finally {
    retrying.value = false
  }
}

async function handleRetryAllFailed() {
  retrying.value = true
  try {
    const res = await apiRequest<{ retried_count: number }>('/admin/mail/retry', {
      method: 'POST',
      scope: 'admin',
      body: { job_ids: [], retry_all_failed: true },
    })
    toast.success(`已批量重新入队 ${res.retried_count} 封失败邮件`)
    await loadJobs()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '批量重试失败')
  } finally {
    retrying.value = false
  }
}

function applySearch() {
  page.value = 1
  loadJobs()
}

onMounted(loadJobs)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight text-gala-ink">凭证与验证邮件分发管理</h2>
        <p class="mt-1 text-sm text-gala-inkMuted">
          当前发信模式：<strong class="font-mono text-gala-ink">{{ data?.provider === 'smtp' ? '163邮箱 SMTP 正式通道' : '本地邮件测试沙箱（不向真实外网发信）' }}</strong>。
          注意：SMTP 已受理仅代表邮件服务器接收，不代表必然进入收件箱。
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-3.5 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm"
          @click="loadJobs"
        >
          <RefreshCw class="h-3.5 w-3.5" />
          <span>刷新状态</span>
        </button>

        <button
          v-if="data && data.summary.failed + data.summary.retry_wait > 0"
          type="button"
          :disabled="retrying"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-crimson bg-[#FFFDF9] px-3.5 text-xs font-semibold text-gala-crimson hover:bg-gala-crimson/5 disabled:opacity-60"
          @click="handleRetryAllFailed"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          <span>批量重试失败任务 ({{ data.summary.failed + data.summary.retry_wait }})</span>
        </button>

        <button
          type="button"
          :disabled="!data || data.summary.draft === 0"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:cursor-not-allowed disabled:opacity-50"
          @click="showConfirmModal = true"
        >
          <Send class="h-3.5 w-3.5" />
          <span>确认批量发送待发凭证 ({{ data?.summary.draft || 0 }})</span>
        </button>
      </div>
    </div>

    <!-- 状态统计卡片 -->
    <div v-if="data" class="grid grid-cols-2 gap-3 sm:grid-cols-6">
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5">
        <span class="text-xs text-gala-inkMuted">待确认 (DRAFT)</span>
        <p class="mt-1 font-mono text-2xl font-bold">{{ data.summary.draft }}</p>
      </div>
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5">
        <span class="text-xs text-gala-inkMuted">排队中 (QUEUED)</span>
        <p class="mt-1 font-mono text-2xl font-bold text-amber-800">{{ data.summary.queued }}</p>
      </div>
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5">
        <span class="text-xs text-gala-inkMuted">发送中 (SENDING)</span>
        <p class="mt-1 font-mono text-2xl font-bold text-amber-800">{{ data.summary.sending }}</p>
      </div>
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5">
        <span class="text-xs text-gala-inkMuted">已受理 (SENT)</span>
        <p class="mt-1 font-mono text-2xl font-bold text-emerald-700">{{ data.summary.sent }}</p>
      </div>
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5">
        <span class="text-xs text-gala-inkMuted">等待重试</span>
        <p class="mt-1 font-mono text-2xl font-bold text-amber-700">{{ data.summary.retry_wait }}</p>
      </div>
      <div class="rounded-xl border border-gala-border bg-[#FFFDF9] p-3.5">
        <span class="text-xs text-gala-inkMuted">失败 (FAILED)</span>
        <p class="mt-1 font-mono text-2xl font-bold text-red-700">{{ data.summary.failed }}</p>
      </div>
    </div>

    <!-- 筛选与列表 -->
    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4">
      <form class="flex flex-wrap items-center gap-3" @submit.prevent="applySearch">
        <select
          v-model="stateFilter"
          class="min-h-[38px] rounded-lg border border-gala-border bg-white px-3 text-xs"
          @change="applySearch"
        >
          <option value="">全部发送状态</option>
          <option value="DRAFT">待管理员确认</option>
          <option value="QUEUED">排队待发送</option>
          <option value="SENDING">正在发送</option>
          <option value="SENT">SMTP已受理</option>
          <option value="RETRY_WAIT">等待退避重试</option>
          <option value="FAILED">发送失败</option>
        </select>

        <div class="relative flex-1 min-w-[220px]">
          <input
            v-model="keyword"
            type="text"
            placeholder="按姓名、学号或收件邮箱筛选"
            class="min-h-[38px] w-full rounded-lg border border-gala-border bg-white pl-3 pr-9 text-xs"
          />
          <Search class="pointer-events-none absolute right-3 top-2.5 h-4 w-4 text-gala-inkMuted" />
        </div>

        <button
          type="submit"
          class="min-h-[38px] rounded-lg bg-gala-ink px-4 text-xs font-semibold text-white"
        >
          查询
        </button>
      </form>

      <div class="overflow-x-auto">
        <table class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-gala-border bg-gala-paper text-gala-inkMuted">
              <th class="px-3 py-2.5">收件学生</th>
              <th class="px-3 py-2.5">收件邮箱</th>
              <th class="px-3 py-2.5">邮件类型</th>
              <th class="px-3 py-2.5">状态</th>
              <th class="px-3 py-2.5">尝试次数</th>
              <th class="px-3 py-2.5">失败原因（脱敏）</th>
              <th class="px-3 py-2.5">时间</th>
              <th class="px-3 py-2.5">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-if="!loading && (!data || data.items.length === 0)">
              <td colspan="8" class="py-8 text-center text-gala-inkMuted">暂无匹配的邮件任务记录</td>
            </tr>
            <tr v-for="item in data?.items || []" :key="item.id">
              <td class="px-3 py-2.5">
                <span v-if="item.user_name" class="font-medium">{{ item.user_name }}</span>
                <span v-if="item.student_id" class="ml-1 font-mono text-gala-inkMuted">({{ item.student_id }})</span>
                <span v-if="!item.user_name" class="text-gala-inkMuted">新接收验证用户</span>
              </td>
              <td class="px-3 py-2.5 font-mono">{{ item.recipient }}</td>
              <td class="px-3 py-2.5">
                {{ mailKindLabel(item.kind) }}
                <span v-if="item.credential_version" class="font-mono text-[11px] text-gala-inkMuted">
                  v{{ item.credential_version }}
                </span>
              </td>
              <td class="px-3 py-2.5">
                <StatusBadge kind="mail" :value="item.state" />
              </td>
              <td class="px-3 py-2.5 font-mono">{{ item.attempts }} / {{ item.max_attempts }}</td>
              <td class="max-w-xs truncate px-3 py-2.5 text-red-800" :title="item.last_error || ''">
                {{ item.last_error || '—' }}
              </td>
              <td class="px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ formatShanghaiDateTime(item.sent_at || item.created_at) }}
              </td>
              <td class="px-3 py-2.5">
                <button
                  v-if="item.state === 'FAILED' || item.state === 'RETRY_WAIT'"
                  type="button"
                  :disabled="retrying"
                  class="font-semibold text-gala-crimson hover:underline disabled:opacity-50"
                  @click="handleRetrySingle(item.id)"
                >
                  重试发送
                </button>
                <span v-else class="text-gala-inkMuted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 分页 -->
      <div v-if="data && data.total > data.page_size" class="flex items-center justify-between pt-2 text-xs">
        <span class="text-gala-inkMuted">共 {{ data.total }} 条记录，当前第 {{ page }} 页</span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page--; loadJobs()"
          >
            上一页
          </button>
          <button
            type="button"
            :disabled="page * data.page_size >= data.total"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page++; loadJobs()"
          >
            下一页
          </button>
        </div>
      </div>
    </section>

    <!-- 批量发送二次确认弹窗 -->
    <div
      v-if="showConfirmModal"
      class="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="w-full max-w-md rounded-2xl border border-gala-border bg-[#FFFDF9] p-6 shadow-ticket space-y-4">
        <h3 class="text-lg font-bold text-gala-ink">确认批量发送初始登录凭证邮件？</h3>
        <p class="text-xs leading-relaxed text-gala-inkMuted">
          当前共有 <strong class="text-gala-crimson">{{ data?.summary.draft }}</strong> 封初始凭证邮件处于待发送状态。确认后，每位同学将单独收到包含本人姓名、学号、随机凭证与官方网址的邮件，不会群发暴露他人邮箱。
        </p>
        <div class="flex justify-end gap-3 pt-2">
          <button
            type="button"
            class="min-h-[40px] rounded-lg border border-gala-border px-4 text-xs font-semibold text-gala-ink"
            @click="showConfirmModal = false"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="dispatching"
            class="min-h-[40px] rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white disabled:opacity-60"
            @click="handleConfirmSendDrafts"
          >
            {{ dispatching ? '正在入队…' : '确认立即批量入队发送' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
