<script setup lang="ts">
import { onMounted, ref } from 'vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { formatShanghaiDateTime, triggerBrowserDownload } from '@/utils/format'
import { Download, Ban, Search } from 'lucide-vue-next'

interface AdminTicketItem {
  id: string
  ticket_no: string
  status: string
  revision: number
  is_transferred: boolean
  owner: { id: string; name: string; student_id: string; email: string }
  initial_owner: { id: string; name: string; student_id: string }
  revoke_reason: string | null
  revoked_at: string | null
  updated_at: string
}

const toast = useToastStore()
const loading = ref(true)
const page = ref(1)
const statusFilter = ref('')
const transferredOnly = ref(false)
const keyword = ref('')
const items = ref<AdminTicketItem[]>([])
const total = ref(0)
const pageSize = 20

const revokeTarget = ref<AdminTicketItem | null>(null)
const revokeReason = ref('')
const revokeConfirmCheck = ref(false)
const revoking = ref(false)

async function loadTickets() {
  loading.value = true
  try {
    const res = await apiRequest<{
      items: AdminTicketItem[]
      total: number
    }>('/admin/tickets', {
      scope: 'admin',
      params: {
        page: page.value,
        page_size: pageSize,
        status: statusFilter.value || undefined,
        transferred_only: transferredOnly.value || undefined,
        keyword: keyword.value.trim() || undefined,
      },
    })
    items.value = res.items
    total.value = res.total
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '查询票据列表失败')
  } finally {
    loading.value = false
  }
}

function openRevokeModal(item: AdminTicketItem) {
  revokeTarget.value = item
  revokeReason.value = ''
  revokeConfirmCheck.value = false
}

async function confirmRevoke() {
  if (!revokeTarget.value) return
  if (revokeReason.value.trim().length < 2 || !revokeConfirmCheck.value) {
    toast.error('请填写撤销原因并勾选二次确认框')
    return
  }
  revoking.value = true
  try {
    await apiRequest(`/admin/tickets/${revokeTarget.value.id}/revoke`, {
      method: 'POST',
      scope: 'admin',
      body: {
        reason: revokeReason.value.trim(),
        confirm: true,
      },
    })
    toast.success(`已撤销异常票 NO.${revokeTarget.value.ticket_no}`)
    revokeTarget.value = null
    await loadTickets()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '撤销失败')
  } finally {
    revoking.value = false
  }
}

function applySearch() {
  page.value = 1
  loadTickets()
}

function downloadExport() {
  triggerBrowserDownload('/api/v1/admin/export/tickets')
}

onMounted(loadTickets)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight text-gala-ink">电子票归属管理与有效名单导出</h2>
        <p class="mt-1 text-sm text-gala-inkMuted">
          按票号或学号追踪初始发放人与当前实际持票人；导出 Excel 仅包含有效持票人的姓名、学号与票号。
        </p>
      </div>
      <button
        type="button"
        class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white hover:bg-gala-crimsonDark"
        @click="downloadExport"
      >
        <Download class="h-4 w-4" />
        <span>导出有效持票名单 (.xlsx)</span>
      </button>
    </div>

    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4">
      <form class="flex flex-wrap items-center gap-3" @submit.prevent="applySearch">
        <select
          v-model="statusFilter"
          class="min-h-[38px] rounded-lg border border-gala-border bg-white px-3 text-xs"
          @change="applySearch"
        >
          <option value="">全部票据状态</option>
          <option value="ACTIVE">正常可用</option>
          <option value="PENDING_TRANSFER">待对方接收</option>
          <option value="REVOKED">已撤销失效</option>
        </select>

        <label class="inline-flex items-center gap-1.5 text-xs text-gala-ink">
          <input
            v-model="transferredOnly"
            type="checkbox"
            class="h-4 w-4 rounded text-gala-crimson"
            @change="applySearch"
          />
          <span>仅看已发生过转票的票据</span>
        </label>

        <div class="relative flex-1 min-w-[220px]">
          <input
            v-model="keyword"
            type="text"
            placeholder="搜索票号、当前持票人或初始持票人姓名/学号"
            class="min-h-[38px] w-full rounded-lg border border-gala-border bg-white pl-3 pr-9 text-xs"
          />
          <Search class="pointer-events-none absolute right-3 top-2.5 h-4 w-4 text-gala-inkMuted" />
        </div>

        <button
          type="submit"
          class="min-h-[38px] rounded-lg bg-gala-ink px-4 text-xs font-semibold text-white"
        >
          筛选
        </button>
      </form>

      <div class="overflow-x-auto">
        <table class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-gala-border bg-gala-paper text-gala-inkMuted">
              <th class="px-3 py-2.5">票号</th>
              <th class="px-3 py-2.5">状态</th>
              <th class="px-3 py-2.5">当前持票人</th>
              <th class="px-3 py-2.5">初始领票人</th>
              <th class="px-3 py-2.5">票面版本</th>
              <th class="px-3 py-2.5">最近变更时间</th>
              <th class="px-3 py-2.5">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-if="!loading && items.length === 0">
              <td colspan="7" class="py-8 text-center text-gala-inkMuted">暂无匹配的电子票记录</td>
            </tr>
            <tr v-for="t in items" :key="t.id">
              <td class="px-3 py-2.5 font-mono text-sm font-bold text-gala-crimson">
                NO.{{ t.ticket_no }}
              </td>
              <td class="px-3 py-2.5">
                <StatusBadge kind="ticket" :value="t.status" />
              </td>
              <td class="px-3 py-2.5">
                <span class="font-semibold">{{ t.owner.name }}</span>
                <span class="ml-1 font-mono text-gala-inkMuted">({{ t.owner.student_id }})</span>
                <span
                  v-if="t.is_transferred"
                  class="ml-1.5 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-900"
                >
                  已受让
                </span>
              </td>
              <td class="px-3 py-2.5 text-gala-inkMuted">
                {{ t.initial_owner.name }} ({{ t.initial_owner.student_id }})
              </td>
              <td class="px-3 py-2.5 font-mono">rev {{ t.revision }}</td>
              <td class="px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ formatShanghaiDateTime(t.updated_at) }}
              </td>
              <td class="px-3 py-2.5">
                <button
                  v-if="t.status !== 'REVOKED'"
                  type="button"
                  class="inline-flex items-center gap-1 font-semibold text-red-700 hover:underline"
                  @click="openRevokeModal(t)"
                >
                  <Ban class="h-3.5 w-3.5" />
                  <span>撤销票据</span>
                </button>
                <span v-else class="text-gala-inkMuted" :title="t.revoke_reason || ''">
                  已撤销：{{ t.revoke_reason }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="total > pageSize" class="flex items-center justify-between pt-2 text-xs">
        <span class="text-gala-inkMuted">共 {{ total }} 张票据，当前第 {{ page }} 页</span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page--; loadTickets()"
          >
            上一页
          </button>
          <button
            type="button"
            :disabled="page * pageSize >= total"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page++; loadTickets()"
          >
            下一页
          </button>
        </div>
      </div>
    </section>

    <!-- 撤销异常票弹窗 -->
    <div
      v-if="revokeTarget"
      class="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="w-full max-w-md rounded-2xl border border-gala-border bg-[#FFFDF9] p-6 shadow-ticket space-y-4">
        <h3 class="text-lg font-bold text-red-800">
          确认撤销票号 NO.{{ revokeTarget.ticket_no }}？
        </h3>
        <p class="text-xs leading-relaxed text-gala-inkMuted">
          撤销后该票立即失效，同时自动取消关联未决转让，不会将该票号重新分配给他人，且最终导出有效名单将不包含此票。
        </p>
        <div>
          <label class="block text-xs font-medium text-gala-ink">撤销原因（必填，记入审计日志）</label>
          <input
            v-model="revokeReason"
            type="text"
            placeholder="例如：核实违规抢票或学生申请退回作废"
            class="mt-1.5 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-xs"
          />
        </div>
        <label class="flex items-start gap-2 text-xs text-gala-ink">
          <input v-model="revokeConfirmCheck" type="checkbox" class="mt-0.5 h-4 w-4 rounded text-red-700" />
          <span>我已知晓撤销不可恢复，确认作废持票人 {{ revokeTarget.owner.name }} 的票号 NO.{{ revokeTarget.ticket_no }}。</span>
        </label>
        <div class="flex justify-end gap-3 pt-2">
          <button
            type="button"
            class="min-h-[40px] rounded-lg border border-gala-border px-4 text-xs font-semibold"
            @click="revokeTarget = null"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="revoking"
            class="min-h-[40px] rounded-lg bg-red-700 px-5 text-xs font-semibold text-white disabled:opacity-60"
            @click="confirmRevoke"
          >
            {{ revoking ? '正在撤销…' : '确认撤销此票' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
