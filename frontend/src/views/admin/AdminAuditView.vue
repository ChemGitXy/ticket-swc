<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { formatShanghaiDateTime } from '@/utils/format'

interface AuditEntry {
  id: string
  actor_type: string
  actor_id: string | null
  action: string
  entity_type: string
  entity_id: string | null
  request_id: string | null
  metadata: Record<string, unknown>
  created_at: string
}

const toast = useToastStore()
const loading = ref(true)
const page = ref(1)
const pageSize = 10
const actorType = ref('')
const actionFilter = ref('')
const items = ref<AuditEntry[]>([])
const total = ref(0)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

async function loadLogs() {
  loading.value = true
  try {
    const res = await apiRequest<{
      items: AuditEntry[]
      total: number
    }>('/admin/audit', {
      scope: 'admin',
      params: {
        page: page.value,
        page_size: pageSize,
        actor_type: actorType.value || undefined,
        action: actionFilter.value.trim() || undefined,
      },
    })
    items.value = res.items
    total.value = res.total
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '加载审计日志失败')
  } finally {
    loading.value = false
  }
}

function applySearch() {
  page.value = 1
  loadLogs()
}

onMounted(loadLogs)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h2 class="text-2xl font-bold tracking-tight text-gala-ink">关键业务与安全操作审计日志</h2>
      <p class="mt-1 text-sm text-gala-inkMuted">
        追加记录导入、发票、批量发信、登录、转票、重置凭证、撤销异常票及导出操作；所有敏感密钥与令牌均已自动脱敏。
      </p>
    </div>

    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4">
      <form class="flex flex-wrap items-center gap-3" @submit.prevent="applySearch">
        <select
          v-model="actorType"
          class="min-h-[38px] rounded-lg border border-gala-border bg-white px-3 text-xs"
          @change="applySearch"
        >
          <option value="">全部操作主体</option>
          <option value="ADMIN">管理员 (ADMIN)</option>
          <option value="USER">持票学生 (USER)</option>
          <option value="SYSTEM">系统命令 (SYSTEM)</option>
        </select>

        <input
          v-model="actionFilter"
          type="text"
          placeholder="按动作编码筛选（如 IMPORT_BATCH_COMMITTED、TICKET_REVOKED）"
          class="min-h-[38px] flex-1 min-w-[240px] rounded-lg border border-gala-border bg-white px-3 font-mono text-xs"
        />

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
              <th class="whitespace-nowrap px-3 py-2.5">时间</th>
              <th class="whitespace-nowrap px-3 py-2.5">主体类型</th>
              <th class="whitespace-nowrap px-3 py-2.5">操作动作</th>
              <th class="whitespace-nowrap px-3 py-2.5">目标实体</th>
              <th class="whitespace-nowrap px-3 py-2.5">脱敏摘要元数据</th>
              <th class="whitespace-nowrap px-3 py-2.5">请求追踪ID</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-if="!loading && items.length === 0">
              <td colspan="6" class="py-8 text-center text-gala-inkMuted">暂无审计记录</td>
            </tr>
            <tr v-for="log in items" :key="log.id">
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ formatShanghaiDateTime(log.created_at) }}
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono font-semibold">{{ log.actor_type }}</td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-gala-crimson font-semibold">{{ log.action }}</td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ log.entity_type }}{{ log.entity_id ? `:${log.entity_id.slice(0, 8)}` : '' }}
              </td>
              <td class="max-w-md break-all px-3 py-2.5 font-mono text-[11px] text-gala-ink">
                {{ JSON.stringify(log.metadata) }}
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-gala-inkMuted">
                {{ log.request_id?.slice(0, 12) || '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="total > 0" class="flex flex-wrap items-center justify-between gap-2 pt-2 text-xs">
        <span class="text-gala-inkMuted">
          共 {{ total }} 条审计日志，每页 {{ pageSize }} 条，当前第 {{ page }} / {{ totalPages }} 页
        </span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1 || loading"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page--; loadLogs()"
          >
            上一页
          </button>
          <button
            type="button"
            :disabled="page >= totalPages || loading"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page++; loadLogs()"
          >
            下一页
          </button>
        </div>
      </div>
    </section>
  </div>
</template>
