<script setup lang="ts">
import { onMounted, ref } from 'vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { formatShanghaiDateTime } from '@/utils/format'
import { Search } from 'lucide-vue-next'

interface AdminTransferRecord {
  id: string
  ticket_no: string
  sender: { id: string; name: string; student_id: string }
  target_name: string
  target_student_id: string
  receiver: { id: string; name: string; student_id: string } | null
  state: string
  reason: string | null
  expires_at: string
  finished_at: string | null
  created_at: string
}

const toast = useToastStore()
const loading = ref(true)
const page = ref(1)
const pageSize = 20
const stateFilter = ref('')
const keyword = ref('')
const items = ref<AdminTransferRecord[]>([])
const total = ref(0)

async function loadRecords() {
  loading.value = true
  try {
    const res = await apiRequest<{
      items: AdminTransferRecord[]
      total: number
    }>('/admin/transfers', {
      scope: 'admin',
      params: {
        page: page.value,
        page_size: pageSize,
        state: stateFilter.value || undefined,
        keyword: keyword.value.trim() || undefined,
      },
    })
    items.value = res.items
    total.value = res.total
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '加载转票记录失败')
  } finally {
    loading.value = false
  }
}

function applySearch() {
  page.value = 1
  loadRecords()
}

onMounted(loadRecords)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h2 class="text-2xl font-bold tracking-tight text-gala-ink">全量转票流转记录</h2>
      <p class="mt-1 text-sm text-gala-inkMuted">
        完整追溯每一笔单张转票的发起人、目标接收人、确认结果及终态时间。
      </p>
    </div>

    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4">
      <form class="flex flex-wrap items-center gap-3" @submit.prevent="applySearch">
        <select
          v-model="stateFilter"
          class="min-h-[38px] rounded-lg border border-gala-border bg-white px-3 text-xs"
          @change="applySearch"
        >
          <option value="">全部流转状态</option>
          <option value="PENDING">待接收确认</option>
          <option value="ACCEPTED">已完成接收</option>
          <option value="REJECTED">接收方拒绝</option>
          <option value="CANCELLED">已取消转让</option>
          <option value="EXPIRED">已超时过期</option>
        </select>

        <div class="relative flex-1 min-w-[220px]">
          <input
            v-model="keyword"
            type="text"
            placeholder="搜索票号、转出方或目标接收人姓名/学号"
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
              <th class="px-3 py-2.5">票号</th>
              <th class="px-3 py-2.5">转出人</th>
              <th class="px-3 py-2.5">目标接收人</th>
              <th class="px-3 py-2.5">状态</th>
              <th class="px-3 py-2.5">发起时间</th>
              <th class="px-3 py-2.5">结束/过期时间</th>
              <th class="px-3 py-2.5">备注原因</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-if="!loading && items.length === 0">
              <td colspan="7" class="py-8 text-center text-gala-inkMuted">暂无转票记录</td>
            </tr>
            <tr v-for="tr in items" :key="tr.id">
              <td class="px-3 py-2.5 font-mono font-bold text-gala-crimson">
                NO.{{ tr.ticket_no }}
              </td>
              <td class="px-3 py-2.5">
                {{ tr.sender.name }}
                <span class="font-mono text-gala-inkMuted">({{ tr.sender.student_id }})</span>
              </td>
              <td class="px-3 py-2.5">
                {{ tr.target_name }}
                <span class="font-mono text-gala-inkMuted">({{ tr.target_student_id }})</span>
              </td>
              <td class="px-3 py-2.5">
                <StatusBadge kind="transfer" :value="tr.state" />
              </td>
              <td class="px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ formatShanghaiDateTime(tr.created_at) }}
              </td>
              <td class="px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ formatShanghaiDateTime(tr.finished_at || tr.expires_at) }}
              </td>
              <td class="px-3 py-2.5 text-gala-inkMuted">{{ tr.reason || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="total > pageSize" class="flex items-center justify-between pt-2 text-xs">
        <span class="text-gala-inkMuted">共 {{ total }} 条流转记录，当前第 {{ page }} 页</span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page--; loadRecords()"
          >
            上一页
          </button>
          <button
            type="button"
            :disabled="page * pageSize >= total"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page++; loadRecords()"
          >
            下一页
          </button>
        </div>
      </div>
    </section>
  </div>
</template>
