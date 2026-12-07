<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { formatShanghaiDateTime, triggerBrowserDownload } from '@/utils/format'
import { CheckCheck, Download, RotateCcw, Search } from 'lucide-vue-next'

interface PoolSummary {
  total_capacity: number
  issued_ticket_count: number
  available_ticket_count: number
  valid_tickets_count: number
  revoked_tickets_count: number
  checked_in_tickets_count?: number
}

interface CheckinTicketItem {
  id: string
  ticket_no: string
  status: string
  checked_in: boolean
  checked_in_at: string | null
  checked_in_by: string | null
  checkin_source: 'STATION' | 'ADMIN' | null
  owner: { id: string; name: string; student_id: string; email: string }
}

const toast = useToastStore()
const loading = ref(true)
const page = ref(1)
const pageSize = 10
const filterMode = ref<'all' | 'unchecked' | 'checked' | 'STATION' | 'ADMIN'>('all')
const keyword = ref('')
const items = ref<CheckinTicketItem[]>([])
const total = ref(0)
const poolSummary = ref<PoolSummary | null>(null)

const selectedIds = ref<string[]>([])
const batchSubmitting = ref(false)

const undoTarget = ref<CheckinTicketItem | null>(null)
const undoReason = ref('')
const undoConfirmCheck = ref(false)
const undoing = ref(false)

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const selectableInPage = computed(() => items.value.filter((t) => !t.checked_in))
const allPageSelected = computed(
  () =>
    selectableInPage.value.length > 0 &&
    selectableInPage.value.every((t) => selectedIds.value.includes(t.id)),
)

async function loadTickets() {
  loading.value = true
  try {
    let checkedInParam: boolean | undefined
    let sourceParam: string | undefined
    if (filterMode.value === 'unchecked') {
      checkedInParam = false
    } else if (filterMode.value === 'checked') {
      checkedInParam = true
    } else if (filterMode.value === 'STATION' || filterMode.value === 'ADMIN') {
      checkedInParam = true
      sourceParam = filterMode.value
    }

    const res = await apiRequest<{
      items: CheckinTicketItem[]
      total: number
      pool_summary?: PoolSummary
    }>('/admin/tickets', {
      scope: 'admin',
      params: {
        page: page.value,
        page_size: pageSize,
        valid_only: true,
        checked_in: checkedInParam,
        checkin_source: sourceParam,
        keyword: keyword.value.trim() || undefined,
      },
    })
    items.value = res.items
    total.value = res.total
    if (res.pool_summary) {
      poolSummary.value = res.pool_summary
    }
    // 清理不在当前页或已检票的勾选项
    const validSelectable = new Set(res.items.filter((t) => !t.checked_in).map((t) => t.id))
    selectedIds.value = selectedIds.value.filter((id) => validSelectable.has(id))
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '加载检票名单失败')
  } finally {
    loading.value = false
  }
}

function toggleSelectAll() {
  if (allPageSelected.value) {
    selectedIds.value = []
  } else {
    selectedIds.value = selectableInPage.value.map((t) => t.id)
  }
}

function toggleOne(id: string) {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
  } else {
    selectedIds.value = [...selectedIds.value, id]
  }
}

async function runBatchCheckin(ids: string[]) {
  if (ids.length === 0) {
    toast.error('请先勾选需要检票的记录')
    return
  }
  batchSubmitting.value = true
  try {
    const res = await apiRequest<{
      checked_in_count: number
      skipped_count: number
      pool_summary?: PoolSummary
    }>('/admin/tickets/batch-checkin', {
      method: 'POST',
      scope: 'admin',
      body: { ticket_ids: ids },
    })
    if (res.pool_summary) {
      poolSummary.value = res.pool_summary
    }
    selectedIds.value = []
    toast.success(`已完成 ${res.checked_in_count} 张电子票的管理员检票`)
    await loadTickets()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '一键检票失败')
  } finally {
    batchSubmitting.value = false
  }
}

function openUndoModal(item: CheckinTicketItem) {
  undoTarget.value = item
  undoReason.value = ''
  undoConfirmCheck.value = false
}

async function confirmUndoCheckin() {
  if (!undoTarget.value) return
  if (undoReason.value.trim().length < 2 || !undoConfirmCheck.value) {
    toast.error('请填写撤销检票原因并勾选确认框')
    return
  }
  undoing.value = true
  try {
    await apiRequest(`/admin/tickets/${undoTarget.value.id}/undo-checkin`, {
      method: 'POST',
      scope: 'admin',
      body: {
        reason: undoReason.value.trim(),
        confirm: true,
      },
    })
    toast.success(`已撤销票号 NO.${undoTarget.value.ticket_no} 的检票状态`)
    undoTarget.value = null
    await loadTickets()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '撤销检票失败')
  } finally {
    undoing.value = false
  }
}

function applySearch() {
  page.value = 1
  selectedIds.value = []
  loadTickets()
}

function downloadCheckedInExport() {
  triggerBrowserDownload('/api/v1/admin/export/tickets?checked_in_only=true')
}

onMounted(loadTickets)
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight text-gala-ink">检票名单管理</h2>
        <p class="mt-1 text-sm text-gala-inkMuted">
          查看当前有效持票人的票号、姓名与学号，支持按条件分页筛选、单选或多选一键检票，并区分检票台检票与管理员检票。
        </p>
      </div>
      <button
        type="button"
        class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white hover:bg-gala-crimsonDark"
        @click="downloadCheckedInExport"
      >
        <Download class="h-4 w-4" />
        <span>导出已到场名单 (.xlsx)</span>
      </button>
    </div>

    <!-- 检票统计条 -->
    <div
      v-if="poolSummary"
      class="grid gap-3 rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel sm:grid-cols-3"
    >
      <div>
        <span class="text-xs text-gala-inkMuted">当前有效持票数</span>
        <p class="mt-1 font-mono text-xl font-bold text-gala-ink tabular-nums">
          {{ poolSummary.valid_tickets_count }}
          <span class="font-sans text-xs font-normal text-gala-inkMuted">张</span>
        </p>
      </div>
      <div>
        <span class="text-xs text-emerald-900">已完成检票（已到场）</span>
        <p class="mt-1 font-mono text-xl font-bold text-emerald-700 tabular-nums">
          {{ poolSummary.checked_in_tickets_count ?? 0 }}
          <span class="font-sans text-xs font-normal text-emerald-900/75">张</span>
        </p>
      </div>
      <div>
        <span class="text-xs text-gala-inkMuted">尚未检票</span>
        <p class="mt-1 font-mono text-xl font-bold text-gala-crimson tabular-nums">
          {{ Math.max(0, poolSummary.valid_tickets_count - (poolSummary.checked_in_tickets_count ?? 0)) }}
          <span class="font-sans text-xs font-normal text-gala-inkMuted">张</span>
        </p>
      </div>
    </div>

    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <form class="flex flex-1 flex-wrap items-center gap-3" @submit.prevent="applySearch">
          <select
            v-model="filterMode"
            class="min-h-[38px] rounded-lg border border-gala-border bg-white px-3 text-xs"
            @change="applySearch"
          >
            <option value="all">全部检票状态</option>
            <option value="unchecked">未检票</option>
            <option value="checked">全部已检票</option>
            <option value="STATION">检票台检票</option>
            <option value="ADMIN">管理员检票</option>
          </select>

          <div class="relative flex-1 min-w-[220px]">
            <input
              v-model="keyword"
              type="text"
              placeholder="按票号、姓名或学号查询"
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

        <button
          type="button"
          :disabled="selectedIds.length === 0 || batchSubmitting"
          class="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg bg-emerald-700 px-4 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
          @click="runBatchCheckin(selectedIds)"
        >
          <CheckCheck class="h-4 w-4" />
          <span>
            {{
              batchSubmitting
                ? '正在检票…'
                : selectedIds.length > 0
                  ? `一键检票（已选 ${selectedIds.length} 张）`
                  : '一键检票'
            }}
          </span>
        </button>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-gala-border bg-gala-paper text-gala-inkMuted">
              <th class="w-10 whitespace-nowrap px-3 py-2.5">
                <input
                  type="checkbox"
                  :checked="allPageSelected"
                  :disabled="selectableInPage.length === 0"
                  aria-label="全选当前页未检票记录"
                  class="h-4 w-4 rounded text-gala-crimson"
                  @change="toggleSelectAll"
                />
              </th>
              <th class="whitespace-nowrap px-3 py-2.5">票号</th>
              <th class="whitespace-nowrap px-3 py-2.5">姓名</th>
              <th class="whitespace-nowrap px-3 py-2.5">学号</th>
              <th class="whitespace-nowrap px-3 py-2.5">检票状态</th>
              <th class="whitespace-nowrap px-3 py-2.5">检票时间 / 操作人</th>
              <th class="whitespace-nowrap px-3 py-2.5">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-if="!loading && items.length === 0">
              <td colspan="7" class="py-8 text-center text-gala-inkMuted">暂无匹配的持票记录</td>
            </tr>
            <tr v-for="t in items" :key="t.id">
              <td class="px-3 py-2.5">
                <input
                  type="checkbox"
                  :checked="selectedIds.includes(t.id)"
                  :disabled="t.checked_in"
                  :aria-label="`选择票号 ${t.ticket_no}`"
                  class="h-4 w-4 rounded text-gala-crimson disabled:opacity-30"
                  @change="toggleOne(t.id)"
                />
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-sm font-bold text-gala-crimson">
                NO.{{ t.ticket_no }}
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 font-semibold text-gala-ink">
                {{ t.owner.name }}
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ t.owner.student_id }}
              </td>
              <td class="whitespace-nowrap px-3 py-2.5">
                <span
                  v-if="t.checked_in && t.checkin_source === 'ADMIN'"
                  class="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-900"
                >
                  管理员检票
                </span>
                <span
                  v-else-if="t.checked_in"
                  class="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800"
                >
                  检票台检票
                </span>
                <span
                  v-else
                  class="inline-flex items-center rounded-full border border-stone-200 bg-stone-100 px-2.5 py-0.5 text-xs text-stone-600"
                >
                  未检票
                </span>
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-gala-inkMuted">
                <template v-if="t.checked_in">
                  {{ formatShanghaiDateTime(t.checked_in_at) }}
                  <span v-if="t.checked_in_by" class="ml-1.5 font-sans text-gala-ink">
                    ({{ t.checked_in_by }})
                  </span>
                </template>
                <span v-else>—</span>
              </td>
              <td class="whitespace-nowrap px-3 py-2.5">
                <button
                  v-if="!t.checked_in"
                  type="button"
                  :disabled="batchSubmitting"
                  class="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:underline disabled:opacity-50"
                  @click="runBatchCheckin([t.id])"
                >
                  <CheckCheck class="h-3.5 w-3.5" />
                  <span>一键检票</span>
                </button>
                <button
                  v-else
                  type="button"
                  class="inline-flex items-center gap-1 font-semibold text-amber-800 hover:underline"
                  @click="openUndoModal(t)"
                >
                  <RotateCcw class="h-3.5 w-3.5" />
                  <span>撤销检票</span>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="total > 0" class="flex flex-wrap items-center justify-between gap-2 pt-2 text-xs">
        <span class="text-gala-inkMuted">
          共 {{ total }} 张有效票，每页 {{ pageSize }} 条，当前第 {{ page }} / {{ totalPages }} 页
        </span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1 || loading"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page--; loadTickets()"
          >
            上一页
          </button>
          <button
            type="button"
            :disabled="page >= totalPages || loading"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page++; loadTickets()"
          >
            下一页
          </button>
        </div>
      </div>
    </section>

    <!-- 撤销检票弹窗 -->
    <div
      v-if="undoTarget"
      class="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="w-full max-w-md rounded-2xl border border-gala-border bg-[#FFFDF9] p-6 shadow-ticket space-y-4">
        <h3 class="text-lg font-bold text-amber-900">
          确认撤销票号 NO.{{ undoTarget.ticket_no }} 的检票状态？
        </h3>
        <p class="text-xs leading-relaxed text-gala-inkMuted">
          撤销后该票将恢复为未检票状态，学生可重新扫码入场，本次操作会记入安全审计日志。
        </p>
        <div>
          <label class="block text-xs font-medium text-gala-ink">撤销原因（必填）</label>
          <input
            v-model="undoReason"
            type="text"
            placeholder="例如：检票测试误扫或误操作"
            class="mt-1.5 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-xs"
          />
        </div>
        <label class="flex items-start gap-2 text-xs text-gala-ink">
          <input v-model="undoConfirmCheck" type="checkbox" class="mt-0.5 h-4 w-4 rounded text-amber-700" />
          <span>确认重置持票人 {{ undoTarget.owner.name }} 票号 NO.{{ undoTarget.ticket_no }} 为未检票。</span>
        </label>
        <div class="flex justify-end gap-3 pt-2">
          <button
            type="button"
            class="min-h-[40px] rounded-lg border border-gala-border px-4 text-xs font-semibold"
            @click="undoTarget = null"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="undoing"
            class="min-h-[40px] rounded-lg bg-amber-700 px-5 text-xs font-semibold text-white disabled:opacity-60"
            @click="confirmUndoCheckin"
          >
            {{ undoing ? '正在处理…' : '确认撤销检票' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
