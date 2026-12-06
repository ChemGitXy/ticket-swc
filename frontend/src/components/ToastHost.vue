<script setup lang="ts">
import { useToastStore } from '@/stores/toast'
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-vue-next'

const toastStore = useToastStore()
</script>

<template>
  <div
    class="pointer-events-none fixed inset-x-0 top-4 z-50 flex flex-col items-center gap-2 px-4"
    aria-live="polite"
  >
    <TransitionGroup
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="-translate-y-2 opacity-0"
      enter-to-class="translate-y-0 opacity-100"
      leave-active-class="transition duration-150 ease-in"
      leave-from-class="opacity-100"
      leave-to-class="opacity-0"
    >
      <div
        v-for="item in toastStore.items"
        :key="item.id"
        class="pointer-events-auto flex w-full max-w-md items-start gap-2.5 rounded-lg border px-4 py-3 text-sm shadow-panel"
        :class="{
          'border-emerald-200 bg-[#F4FBF6] text-emerald-950': item.type === 'success',
          'border-red-200 bg-[#FFF5F4] text-red-950': item.type === 'error',
          'border-gala-border bg-[#FFFDF9] text-gala-ink': item.type === 'info',
        }"
      >
        <CheckCircle2
          v-if="item.type === 'success'"
          class="mt-0.5 h-4 w-4 shrink-0 text-emerald-700"
        />
        <AlertCircle
          v-else-if="item.type === 'error'"
          class="mt-0.5 h-4 w-4 shrink-0 text-gala-crimson"
        />
        <Info v-else class="mt-0.5 h-4 w-4 shrink-0 text-gala-amber" />
        <span class="flex-1 leading-relaxed">{{ item.message }}</span>
        <button
          type="button"
          class="rounded p-0.5 text-gala-inkMuted hover:text-gala-ink"
          aria-label="关闭提示"
          @click="toastStore.remove(item.id)"
        >
          <X class="h-4 w-4" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>
