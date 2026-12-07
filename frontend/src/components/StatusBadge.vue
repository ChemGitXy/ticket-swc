<script setup lang="ts">
import { computed } from 'vue'
import { ticketStatusLabel, transferStateLabel, mailStateLabel } from '@/utils/format'

const props = defineProps<{
  kind: 'ticket' | 'transfer' | 'mail'
  value: string
}>()

const label = computed(() => {
  if (props.kind === 'ticket') return ticketStatusLabel(props.value)
  if (props.kind === 'transfer') return transferStateLabel(props.value)
  return mailStateLabel(props.value)
})

const badgeClass = computed(() => {
  const v = props.value
  if (v === 'CHECKED_IN') {
    return 'bg-emerald-600 text-white border-emerald-600 font-semibold'
  }
  if (v === 'ACTIVE' || v === 'ACCEPTED' || v === 'SENT') {
    return 'bg-emerald-50 text-emerald-800 border-emerald-200'
  }
  if (v === 'PENDING_TRANSFER' || v === 'PENDING' || v === 'QUEUED' || v === 'SENDING' || v === 'RETRY_WAIT') {
    return 'bg-amber-50 text-amber-900 border-amber-200'
  }
  if (v === 'REVOKED' || v === 'FAILED' || v === 'REJECTED') {
    return 'bg-red-50 text-red-800 border-red-200'
  }
  return 'bg-stone-100 text-stone-700 border-stone-200'
})
</script>

<template>
  <span
    class="inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium"
    :class="badgeClass"
  >
    {{ label }}
  </span>
</template>
