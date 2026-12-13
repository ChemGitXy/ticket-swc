<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { AdminEventInfo } from '@/types/api'
import { formatShanghaiDateTime, triggerBrowserDownload } from '@/utils/format'
import { Download, UploadCloud, CheckCircle2, AlertCircle, FileSpreadsheet } from 'lucide-vue-next'

interface ImportRowPreview {
  row_number: number
  name: string
  student_id: string
  email: string
  is_valid: boolean
  validation_error: string | null
}

interface BatchDetail {
  id: string
  filename: string
  state: 'VALIDATED' | 'VALIDATION_FAILED' | 'COMMITTED'
  can_commit: boolean
  row_count: number
  valid_count: number
  error_count: number
  error_summary: {
    global_errors?: string[]
    available_capacity_at_upload?: number
  }
  committed_at: string | null
  created_at: string
  rows_total: number
  rows: ImportRowPreview[]
}

interface BatchSummary {
  id: string
  filename: string
  state: string
  row_count: number
  valid_count: number
  error_count: number
  committed_at: string | null
  created_at: string
}

const toast = useToastStore()
const uploading = ref(false)
const committing = ref(false)
const onlyErrors = ref(false)
const currentBatch = ref<BatchDetail | null>(null)
const historyBatches = ref<BatchSummary[]>([])
const eventPool = ref<AdminEventInfo | null>(null)

async function loadEventPool() {
  try {
    eventPool.value = await apiRequest<AdminEventInfo>('/admin/event', {
      scope: 'admin',
    })
  } catch {
    // ignore
  }
}

async function loadHistory() {
  try {
    const res = await apiRequest<{ items: BatchSummary[] }>('/admin/imports', {
      scope: 'admin',
    })
    historyBatches.value = res.items
  } catch {
    // ignore
  }
}

async function inspectBatch(batchId: string) {
  try {
    currentBatch.value = await apiRequest<BatchDetail>(`/admin/imports/${batchId}`, {
      scope: 'admin',
      params: { only_errors: onlyErrors.value, page_size: 200 },
    })
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '读取导入批次详情失败')
  }
}

async function handleFileSelect(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return

  uploading.value = true
  try {
    const fd = new FormData()
    fd.append('file', file)
    const detail = await apiRequest<BatchDetail>('/admin/imports', {
      method: 'POST',
      scope: 'admin',
      body: fd,
    })
    currentBatch.value = detail
    await loadHistory()
    if (detail.can_commit) {
      toast.success(`名单校验全部通过（共 ${detail.valid_count} 人），核对无误后请点击确认发票`)
    } else {
      toast.error(`检测到 ${detail.error_count} 行数据异常或容量超限，请按行号修正后重新上传`)
    }
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '上传解析失败')
  } finally {
    uploading.value = false
    input.value = ''
  }
}

async function handleCommit() {
  if (!currentBatch.value) return
  committing.value = true
  try {
    const res = await apiRequest<{
      issued_count: number
      draft_mail_jobs_count?: number
      already_committed: boolean
    }>(`/admin/imports/${currentBatch.value.id}/commit`, {
      method: 'POST',
      scope: 'admin',
    })
    toast.success(
      res.already_committed
        ? '该批次已确认过，未重复创建票据'
        : (res.draft_mail_jobs_count ?? 0) > 0
          ? `成功随机分配 ${res.issued_count} 张电子票（新增 ${res.draft_mail_jobs_count} 封待发凭证邮件），请前往凭证邮件分发确认发信`
          : `成功随机分配 ${res.issued_count} 张电子票（均为已有账号，沿用原登录凭证无需重复发信）`
    )
    await inspectBatch(currentBatch.value.id)
    await Promise.all([loadHistory(), loadEventPool()])
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '确认发票失败')
  } finally {
    committing.value = false
  }
}

async function toggleOnlyErrors() {
  if (currentBatch.value) {
    await inspectBatch(currentBatch.value.id)
  }
}

function downloadTemplate() {
  triggerBrowserDownload('/api/v1/admin/imports/template')
}

onMounted(() => {
  loadHistory()
  loadEventPool()
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight text-gala-ink">抢票名单导入与随机发票</h2>
        <p class="mt-1 text-sm text-gala-inkMuted">
          上传标准 .xlsx 名单（姓名、学号、邮箱），全批校验无误后按指定号段无放回随机分配唯一票号。
        </p>
      </div>
      <button
        type="button"
        class="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-gala-border bg-[#FFFDF9] px-4 text-xs font-semibold text-gala-ink hover:bg-gala-paperWarm"
        @click="downloadTemplate"
      >
        <Download class="h-4 w-4 text-gala-crimson" />
        <span>下载标准 Excel 导入模板</span>
      </button>
    </div>

    <!-- 票池容量概览条 -->
    <div
      v-if="eventPool"
      class="grid gap-3 rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel sm:grid-cols-4"
    >
      <div>
        <span class="text-xs text-gala-inkMuted">当前设定号段</span>
        <p class="mt-1 font-mono text-sm font-bold text-gala-ink">
          {{ String(eventPool.ticket_min).padStart(eventPool.ticket_width, '0') }}
          ~
          {{ String(eventPool.ticket_max).padStart(eventPool.ticket_width, '0') }}
        </p>
      </div>
      <div>
        <span class="text-xs text-gala-inkMuted">设定总票数</span>
        <p class="mt-1 font-mono text-xl font-bold text-gala-ink tabular-nums">
          {{ eventPool.total_capacity }} <span class="text-xs font-sans font-normal text-gala-inkMuted">张</span>
        </p>
      </div>
      <div>
        <span class="text-xs text-gala-inkMuted">已发放票数</span>
        <p class="mt-1 font-mono text-xl font-bold text-gala-crimson tabular-nums">
          {{ eventPool.issued_ticket_count }} <span class="text-xs font-sans font-normal text-gala-inkMuted">张</span>
        </p>
      </div>
      <div>
        <span class="text-xs text-emerald-900">剩余可分配余票</span>
        <p class="mt-1 font-mono text-xl font-bold text-emerald-700 tabular-nums">
          {{ eventPool.available_ticket_count }} <span class="text-xs font-sans font-normal text-emerald-900/75">张</span>
        </p>
      </div>
    </div>

    <!-- 上传面板 -->
    <div class="rounded-xl border-2 border-dashed border-gala-border bg-[#FFFDF9] p-8 text-center">
      <UploadCloud class="mx-auto h-10 w-10 text-gala-crimson" />
      <p class="mt-2 text-sm font-semibold text-gala-ink">
        选择填写好的抢票结果 Excel 文件（.xlsx）
      </p>
      <p class="mt-1 text-xs text-gala-inkMuted">
        学号请使用文本格式以保留前导零；支持分多批导入为同一学号叠加发票（已有账号沿用原登录凭证），全批校验通过后方可确认出票。
      </p>
      <label class="mt-4 inline-flex min-h-[42px] cursor-pointer items-center gap-2 rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white transition hover:bg-gala-crimsonDark">
        <FileSpreadsheet class="h-4 w-4" />
        <span>{{ uploading ? '正在解析与校验表格…' : '上传并校验 Excel 名单' }}</span>
        <input
          type="file"
          accept=".xlsx"
          :disabled="uploading"
          class="hidden"
          @change="handleFileSelect"
        />
      </label>
    </div>

    <!-- 当前批次校验预览与确认出票面板 -->
    <section
      v-if="currentBatch"
      class="rounded-xl border border-gala-border bg-[#FFFDF9] p-6 shadow-panel space-y-4"
    >
      <div class="flex flex-wrap items-center justify-between gap-4 border-b border-gala-border/70 pb-4">
        <div>
          <div class="flex items-center gap-2">
            <h3 class="text-base font-bold text-gala-ink">{{ currentBatch.filename }}</h3>
            <span
              class="rounded-full px-2.5 py-0.5 text-xs font-semibold"
              :class="{
                'bg-emerald-50 text-emerald-800': currentBatch.state === 'COMMITTED',
                'bg-amber-50 text-amber-900': currentBatch.state === 'VALIDATED',
                'bg-red-50 text-red-800': currentBatch.state === 'VALIDATION_FAILED',
              }"
            >
              {{
                currentBatch.state === 'COMMITTED'
                  ? '已完成发票'
                  : currentBatch.state === 'VALIDATED'
                    ? '校验通过 · 待确认发票'
                    : '校验未通过'
              }}
            </span>
          </div>
          <p class="mt-1 text-xs text-gala-inkMuted">
            总数据行：{{ currentBatch.row_count }} 行 ｜ 合法行：
            <strong class="text-emerald-700">{{ currentBatch.valid_count }}</strong> ｜ 异常行：
            <strong class="text-red-700">{{ currentBatch.error_count }}</strong>
          </p>
        </div>

        <div class="flex items-center gap-3">
          <label class="inline-flex items-center gap-1.5 text-xs text-gala-ink">
            <input
              v-model="onlyErrors"
              type="checkbox"
              class="h-4 w-4 rounded text-gala-crimson"
              @change="toggleOnlyErrors"
            />
            <span>仅显示异常行</span>
          </label>

          <button
            v-if="currentBatch.can_commit"
            type="button"
            :disabled="committing"
            class="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-emerald-700 px-5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
            @click="handleCommit"
          >
            <CheckCircle2 class="h-4 w-4" />
            <span>{{ committing ? '正在随机分票并生成凭证…' : `确认发票（共 ${currentBatch.valid_count} 张）` }}</span>
          </button>

          <RouterLink
            v-if="currentBatch.state === 'COMMITTED'"
            to="/admin/mail"
            class="inline-flex min-h-[40px] items-center rounded-lg bg-gala-crimson px-4 text-xs font-semibold text-white"
          >
            前往确认发送凭证邮件
          </RouterLink>
        </div>
      </div>

      <!-- 全局容量或空文件错误 -->
      <div
        v-if="currentBatch.error_summary?.global_errors?.length"
        class="rounded-lg border border-red-200 bg-[#FFF5F4] p-3.5 text-xs text-red-900 space-y-1"
      >
        <p
          v-for="(ge, i) in currentBatch.error_summary.global_errors"
          :key="i"
          class="flex items-center gap-1.5 font-medium"
        >
          <AlertCircle class="h-4 w-4 shrink-0" />
          <span>{{ ge }}</span>
        </p>
      </div>

      <!-- 行预览明细表 -->
      <div class="overflow-x-auto">
        <table class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-gala-border bg-gala-paper text-gala-inkMuted">
              <th class="px-3 py-2.5 font-semibold">Excel行号</th>
              <th class="px-3 py-2.5 font-semibold">姓名</th>
              <th class="px-3 py-2.5 font-semibold">学号</th>
              <th class="px-3 py-2.5 font-semibold">邮箱</th>
              <th class="px-3 py-2.5 font-semibold">校验结果</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/60">
            <tr v-for="r in currentBatch.rows" :key="r.row_number">
              <td class="px-3 py-2 font-mono text-gala-inkMuted">第 {{ r.row_number }} 行</td>
              <td class="px-3 py-2 font-medium">{{ r.name || '—' }}</td>
              <td class="px-3 py-2 font-mono">{{ r.student_id || '—' }}</td>
              <td class="px-3 py-2 font-mono">{{ r.email || '—' }}</td>
              <td class="px-3 py-2">
                <span v-if="r.is_valid" class="text-emerald-700 font-medium">通过</span>
                <span v-else class="text-red-700 font-medium">{{ r.validation_error }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 历史导入批次列表 -->
    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel">
      <h3 class="text-sm font-bold text-gala-ink">最近导入批次记录</h3>
      <div v-if="historyBatches.length === 0" class="py-6 text-center text-xs text-gala-inkMuted">
        暂无历史导入记录
      </div>
      <div v-else class="mt-3 overflow-x-auto">
        <table class="w-full border-collapse text-left text-xs">
          <thead>
            <tr class="border-b border-gala-border text-gala-inkMuted">
              <th class="px-3 py-2">文件名</th>
              <th class="px-3 py-2">总行数</th>
              <th class="px-3 py-2">合法/错误</th>
              <th class="px-3 py-2">状态</th>
              <th class="px-3 py-2">上传时间</th>
              <th class="px-3 py-2">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-for="b in historyBatches" :key="b.id">
              <td class="px-3 py-2.5 font-medium">{{ b.filename }}</td>
              <td class="px-3 py-2.5 font-mono">{{ b.row_count }}</td>
              <td class="px-3 py-2.5 font-mono">{{ b.valid_count }} / {{ b.error_count }}</td>
              <td class="px-3 py-2.5">{{ b.state }}</td>
              <td class="px-3 py-2.5 font-mono text-gala-inkMuted">{{ formatShanghaiDateTime(b.created_at) }}</td>
              <td class="px-3 py-2.5">
                <button
                  type="button"
                  class="font-semibold text-gala-crimson hover:underline"
                  @click="inspectBatch(b.id)"
                >
                  查看明细
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
