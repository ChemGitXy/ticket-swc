<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import {
  formatShanghaiDateTime,
  sanitizeInvisibleText,
  triggerBrowserDownload,
  validatePersonName,
  validateStudentId,
} from '@/utils/format'
import { Download, Ban, Search, TicketPlus, CheckCircle2 } from 'lucide-vue-next'

interface PoolSummary {
  ticket_min: number
  ticket_max: number
  ticket_width: number
  total_capacity: number
  issued_ticket_count: number
  available_ticket_count: number
  valid_tickets_count: number
  revoked_tickets_count: number
}

interface ManualIssueResult {
  user: { id: string; name: string; student_id: string; email: string }
  created_new_user: boolean
  mail_queued: boolean
  count: number
  ticket_nos: string[]
  pool_summary: PoolSummary
}

interface AdminTicketItem {
  id: string
  ticket_no: string
  status: string
  checked_in?: boolean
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
const poolSummary = ref<PoolSummary | null>(null)

const revokeTarget = ref<AdminTicketItem | null>(null)
const revokeReason = ref('')
const revokeConfirmCheck = ref(false)
const revoking = ref(false)

const showManualModal = ref(false)
const manualName = ref('')
const manualStudentId = ref('')
const manualEmail = ref('')
const manualCount = ref(1)
const manualReason = ref('管理员手动分配余票')
const manualSendMail = ref(true)
const issuing = ref(false)
const lastIssuedResult = ref<ManualIssueResult | null>(null)

const maxManualCount = computed(() => {
  const avail = poolSummary.value?.available_ticket_count ?? 50
  return Math.max(1, Math.min(50, avail))
})

async function loadTickets() {
  loading.value = true
  try {
    const res = await apiRequest<{
      items: AdminTicketItem[]
      total: number
      pool_summary?: PoolSummary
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
    if (res.pool_summary) {
      poolSummary.value = res.pool_summary
    }
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '查询票据列表失败')
  } finally {
    loading.value = false
  }
}

function openManualIssueModal() {
  manualName.value = ''
  manualStudentId.value = ''
  manualEmail.value = ''
  manualCount.value = 1
  manualReason.value = '管理员手动分配余票'
  manualSendMail.value = true
  showManualModal.value = true
}

async function submitManualIssue() {
  const rawName = sanitizeInvisibleText(manualName.value)
  const rawSid = sanitizeInvisibleText(manualStudentId.value)
  const cleanEmail = sanitizeInvisibleText(manualEmail.value)
  const cleanReason = manualReason.value.trim()

  if (!rawName || !rawSid || !cleanEmail) {
    toast.error('请完整填写姓名、学号与邮箱')
    return
  }
  const nameRes = validatePersonName(rawName, '姓名')
  if (nameRes.error) {
    toast.error(nameRes.error)
    return
  }
  const sidRes = validateStudentId(rawSid, '学号')
  if (sidRes.error) {
    toast.error(sidRes.error)
    return
  }
  const cleanName = nameRes.value
  const cleanSid = sidRes.value
  if (manualCount.value < 1 || manualCount.value > maxManualCount.value) {
    toast.error(`单次分配票数需在 1 至 ${maxManualCount.value} 张之间`)
    return
  }
  if (cleanReason.length < 2) {
    toast.error('请填写至少 2 个字的分配原因')
    return
  }

  issuing.value = true
  try {
    const res = await apiRequest<ManualIssueResult>('/admin/tickets/manual-issue', {
      method: 'POST',
      scope: 'admin',
      body: {
        name: cleanName,
        student_id: cleanSid,
        email: cleanEmail,
        count: Number(manualCount.value),
        send_mail: manualSendMail.value,
        reason: cleanReason,
      },
    })
    lastIssuedResult.value = res
    poolSummary.value = res.pool_summary
    showManualModal.value = false
    toast.success(`已成功为 ${res.user.name} 分配 ${res.count} 张余票`)
    page.value = 1
    await loadTickets()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '手动分配余票失败')
  } finally {
    issuing.value = false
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
      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          :disabled="poolSummary !== null && poolSummary.available_ticket_count <= 0"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-crimson bg-[#FFF5F4] px-4 text-xs font-semibold text-gala-crimson hover:bg-gala-crimson hover:text-white disabled:opacity-50 transition"
          @click="openManualIssueModal"
        >
          <TicketPlus class="h-4 w-4" />
          <span>手动分配余票</span>
        </button>
        <button
          type="button"
          class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white hover:bg-gala-crimsonDark"
          @click="downloadExport"
        >
          <Download class="h-4 w-4" />
          <span>导出有效持票名单 (.xlsx)</span>
        </button>
      </div>
    </div>

    <!-- 票池容量与余票实时统计 -->
    <div
      v-if="poolSummary"
      class="grid gap-3 rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel sm:grid-cols-4"
    >
      <div>
        <span class="text-xs text-gala-inkMuted">当前号段范围</span>
        <p class="mt-1 font-mono text-sm font-bold text-gala-ink">
          {{ String(poolSummary.ticket_min).padStart(poolSummary.ticket_width, '0') }}
          ~
          {{ String(poolSummary.ticket_max).padStart(poolSummary.ticket_width, '0') }}
        </p>
      </div>
      <div>
        <span class="text-xs text-gala-inkMuted">设定总票数</span>
        <p class="mt-1 font-mono text-xl font-bold text-gala-ink tabular-nums">
          {{ poolSummary.total_capacity }} <span class="text-xs font-sans font-normal text-gala-inkMuted">张</span>
        </p>
      </div>
      <div>
        <span class="text-xs text-gala-inkMuted">已发放票数</span>
        <p class="mt-1 font-mono text-xl font-bold text-gala-crimson tabular-nums">
          {{ poolSummary.issued_ticket_count }}
          <span class="text-xs font-sans font-normal text-gala-inkMuted">
            （有效 {{ poolSummary.valid_tickets_count }} / 撤销 {{ poolSummary.revoked_tickets_count }}）
          </span>
        </p>
      </div>
      <div>
        <span class="text-xs text-emerald-900">剩余可分配余票</span>
        <p class="mt-1 font-mono text-xl font-bold text-emerald-700 tabular-nums">
          {{ poolSummary.available_ticket_count }} <span class="text-xs font-sans font-normal text-emerald-900/75">张</span>
        </p>
      </div>
    </div>

    <!-- 最近一次手动分配结果提示条 -->
    <div
      v-if="lastIssuedResult"
      class="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/80 p-4 text-xs text-emerald-950"
    >
      <div class="space-y-1">
        <p class="flex items-center gap-1.5 font-semibold">
          <CheckCircle2 class="h-4 w-4 text-emerald-700" />
          <span>
            已为 {{ lastIssuedResult.user.name }}（{{ lastIssuedResult.user.student_id }}）手动分配
            {{ lastIssuedResult.count }} 张余票
          </span>
        </p>
        <p class="font-mono text-emerald-900">
          分配票号：{{ lastIssuedResult.ticket_nos.map((no) => `NO.${no}`).join('、') }}
        </p>
        <p class="text-emerald-800/90">
          <template v-if="lastIssuedResult.created_new_user">
            已自动创建学生账号（{{ lastIssuedResult.user.email }}），{{
              lastIssuedResult.mail_queued
                ? '登录凭证邮件已加入发送队列。'
                : '登录凭证邮件已保存为草稿，请前往「凭证邮件分发」手动发送。'
            }}
          </template>
          <template v-else>
            该学号已有账号，新分配的票号已直接追加到其账户下，原登录凭证保持不变。
          </template>
        </p>
      </div>
      <button
        type="button"
        class="text-xs font-semibold text-emerald-800 hover:underline"
        @click="lastIssuedResult = null"
      >
        关闭提示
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
                <StatusBadge
                  kind="ticket"
                  :value="t.status !== 'REVOKED' && t.checked_in ? 'CHECKED_IN' : t.status"
                />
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

    <!-- 手动分配余票弹窗 -->
    <div
      v-if="showManualModal"
      class="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <form
        class="w-full max-w-md rounded-2xl border border-gala-border bg-[#FFFDF9] p-6 shadow-ticket space-y-4"
        @submit.prevent="submitManualIssue"
      >
        <div>
          <h3 class="text-lg font-bold text-gala-ink">手动分配余票</h3>
          <p class="mt-1 text-xs leading-relaxed text-gala-inkMuted">
            从当前剩余票池（剩余
            <strong class="font-mono text-emerald-700">{{ poolSummary?.available_ticket_count ?? 0 }}</strong>
            张）中随机抽取不重复票号，发放给指定学生。支持给已有账号追加多张余票。
          </p>
        </div>

        <div class="grid gap-3 sm:grid-cols-2">
          <div>
            <label class="block text-xs font-medium text-gala-ink">姓名</label>
            <input
              v-model="manualName"
              type="text"
              required
              maxlength="64"
              placeholder="例如：张三"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-xs"
            />
          </div>
          <div>
            <label class="block text-xs font-medium text-gala-ink">学号</label>
            <input
              v-model="manualStudentId"
              type="text"
              inputmode="numeric"
              required
              maxlength="8"
              placeholder="7~8 位数字，如 20230001"
              class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-xs"
            />
          </div>
        </div>

        <div>
          <label class="block text-xs font-medium text-gala-ink">邮箱</label>
          <input
            v-model="manualEmail"
            type="email"
            required
            placeholder="例如：student@example.com（已有账号保持原邮箱与密码不变）"
            class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-xs"
          />
        </div>

        <div>
          <label class="block text-xs font-medium text-gala-ink">
            分配数量（1 ~ {{ maxManualCount }} 张）
          </label>
          <div class="mt-1 flex items-center gap-2">
            <input
              v-model.number="manualCount"
              type="number"
              min="1"
              :max="maxManualCount"
              required
              class="block min-h-[40px] w-28 rounded-lg border border-gala-border bg-white px-3 font-mono text-sm font-bold text-gala-crimson"
            />
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="preset in [1, 2, 5, 10].filter((n) => n <= maxManualCount)"
                :key="preset"
                type="button"
                class="rounded-md border px-2.5 py-1 text-xs font-medium transition"
                :class="
                  manualCount === preset
                    ? 'border-gala-crimson bg-gala-crimson text-white'
                    : 'border-gala-border bg-white text-gala-ink hover:bg-gala-paperWarm'
                "
                @click="manualCount = preset"
              >
                {{ preset }} 张
              </button>
            </div>
          </div>
        </div>

        <div>
          <label class="block text-xs font-medium text-gala-ink">分配原因（记入审计日志）</label>
          <input
            v-model="manualReason"
            type="text"
            required
            maxlength="255"
            placeholder="例如：余票补发、演职人员/特邀观众增票"
            class="mt-1 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-xs"
          />
        </div>

        <label class="flex items-start gap-2 text-xs text-gala-ink">
          <input
            v-model="manualSendMail"
            type="checkbox"
            class="mt-0.5 h-4 w-4 rounded text-gala-crimson"
          />
          <span>若为首次创建的新账号，立即发送登录凭证邮件（取消勾选则仅保存为待发草稿）</span>
        </label>

        <div class="flex justify-end gap-3 pt-2">
          <button
            type="button"
            class="min-h-[40px] rounded-lg border border-gala-border px-4 text-xs font-semibold"
            @click="showManualModal = false"
          >
            取消
          </button>
          <button
            type="submit"
            :disabled="issuing"
            class="min-h-[40px] rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white hover:bg-gala-crimsonDark disabled:opacity-60"
          >
            {{ issuing ? '正在随机分配…' : `确认分配 ${manualCount} 张余票` }}
          </button>
        </div>
      </form>
    </div>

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
