<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import MobileFrame from '@/components/MobileFrame.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import type { TransferHistoryItem } from '@/types/api'
import { formatShanghaiDateTime } from '@/utils/format'

const toast = useToastStore()
const activeTab = ref<'OUTGOING' | 'INCOMING'>('OUTGOING')
const loading = ref(true)
const outgoing = ref<TransferHistoryItem[]>([])
const incoming = ref<TransferHistoryItem[]>([])
const cancellingId = ref<string | null>(null)

const currentList = computed(() =>
  activeTab.value === 'OUTGOING' ? outgoing.value : incoming.value
)

async function loadHistory() {
  loading.value = true
  try {
    const res = await apiRequest<{
      outgoing: TransferHistoryItem[]
      incoming: TransferHistoryItem[]
    }>('/transfers', { scope: 'user' })
    outgoing.value = res.outgoing
    incoming.value = res.incoming
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '读取转票历史失败')
  } finally {
    loading.value = false
  }
}

async function handleCancel(item: TransferHistoryItem) {
  cancellingId.value = item.id
  try {
    await apiRequest(`/transfers/${item.id}/cancel`, {
      method: 'POST',
      scope: 'user',
    })
    toast.success(`已取消票号 NO.${item.ticket_no} 的转让请求`)
    await loadHistory()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '取消失败')
    await loadHistory()
  } finally {
    cancellingId.value = null
  }
}

onMounted(loadHistory)
</script>

<template>
  <MobileFrame title="票据转让记录" back-to="/tickets" show-user-nav>
    <!-- 分组切换 -->
    <div class="grid grid-cols-2 rounded-xl border border-gala-border bg-[#FFFDF9] p-1">
      <button
        type="button"
        class="min-h-[40px] rounded-lg text-xs font-semibold transition"
        :class="
          activeTab === 'OUTGOING'
            ? 'bg-gala-crimson text-white'
            : 'text-gala-inkMuted hover:text-gala-ink'
        "
        @click="activeTab = 'OUTGOING'"
      >
        我发出的转票 ({{ outgoing.length }})
      </button>
      <button
        type="button"
        class="min-h-[40px] rounded-lg text-xs font-semibold transition"
        :class="
          activeTab === 'INCOMING'
            ? 'bg-gala-crimson text-white'
            : 'text-gala-inkMuted hover:text-gala-ink'
        "
        @click="activeTab = 'INCOMING'"
      >
        我收到的转票 ({{ incoming.length }})
      </button>
    </div>

    <div v-if="loading" class="mt-4 space-y-3">
      <div
        v-for="i in 2"
        :key="i"
        class="h-28 animate-pulse rounded-xl border border-gala-border bg-[#FFFDF9]"
      />
    </div>

    <div
      v-else-if="currentList.length === 0"
      class="mt-4 rounded-xl border border-gala-border bg-[#FFFDF9] px-5 py-10 text-center text-xs text-gala-inkMuted"
    >
      {{ activeTab === 'OUTGOING' ? '暂无您发出的票据转让记录' : '暂无您接收或处理的转票记录' }}
    </div>

    <div v-else class="mt-4 space-y-3">
      <article
        v-for="item in currentList"
        :key="item.id"
        class="rounded-xl border border-gala-border bg-[#FFFDF9] p-4 shadow-panel space-y-2"
      >
        <div class="flex items-center justify-between">
          <span class="font-mono text-lg font-bold text-gala-crimson tabular-nums">
            NO.{{ item.ticket_no }}
          </span>
          <StatusBadge kind="transfer" :value="item.state" />
        </div>

        <p v-if="item.direction === 'OUTGOING'" class="text-xs text-gala-ink">
          目标接收人：<strong>{{ item.target_name }}</strong>
          <span class="ml-1 font-mono text-gala-inkMuted">({{ item.target_student_id }})</span>
        </p>
        <p v-else class="text-xs text-gala-ink">
          转出方：<strong>{{ item.sender_name_masked }}</strong>
          <span class="ml-1 font-mono text-gala-inkMuted">({{ item.sender_student_id_masked }})</span>
        </p>

        <div class="space-y-0.5 text-[11px] text-gala-inkMuted">
          <p>发起时间：{{ formatShanghaiDateTime(item.created_at) }}</p>
          <p v-if="item.finished_at">结束时间：{{ formatShanghaiDateTime(item.finished_at) }}</p>
          <p v-else>有效截止：{{ formatShanghaiDateTime(item.expires_at) }}</p>
          <p v-if="item.reason" class="text-amber-900">说明：{{ item.reason }}</p>
        </div>

        <div v-if="item.can_cancel" class="pt-2">
          <button
            type="button"
            :disabled="cancellingId === item.id"
            class="min-h-[38px] w-full rounded-lg border border-gala-crimson/60 bg-white text-xs font-semibold text-gala-crimson hover:bg-gala-crimson/5 disabled:opacity-60"
            @click="handleCancel(item)"
          >
            {{ cancellingId === item.id ? '正在取消…' : '取消该笔待处理转让' }}
          </button>
        </div>
      </article>
    </div>
  </MobileFrame>
</template>
