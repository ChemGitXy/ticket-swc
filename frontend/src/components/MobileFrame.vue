<script setup lang="ts">
import { RouterLink, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import { ChevronLeft, History, LogOut } from 'lucide-vue-next'

defineProps<{
  title?: string
  backTo?: string
  showUserNav?: boolean
}>()

const router = useRouter()
const authStore = useAuthStore()
const toast = useToastStore()

async function handleLogout() {
  await authStore.logout()
  toast.info('已安全退出登录')
  router.push('/login')
}
</script>

<template>
  <div class="min-h-dvh bg-gala-paper">
    <div class="mx-auto flex min-h-dvh w-full max-w-[468px] flex-col bg-gala-paper sm:border-x sm:border-gala-border/70">
      <header
        v-if="title || backTo || showUserNav"
        class="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-gala-border bg-gala-paper/95 px-4 backdrop-blur-sm"
      >
        <div class="flex items-center gap-2">
          <RouterLink
            v-if="backTo"
            :to="backTo"
            class="inline-flex h-10 w-10 -ml-2 items-center justify-center rounded-lg text-gala-ink transition hover:bg-gala-paperWarm"
            aria-label="返回上一页"
          >
            <ChevronLeft class="h-5 w-5" />
          </RouterLink>
          <span v-if="title" class="text-base font-semibold tracking-tight text-gala-ink">
            {{ title }}
          </span>
        </div>

        <div v-if="showUserNav && authStore.user" class="flex items-center gap-1">
          <RouterLink
            to="/transfers"
            class="inline-flex min-h-[40px] items-center gap-1 rounded-lg px-2.5 text-xs font-medium text-gala-inkMuted transition hover:bg-gala-paperWarm hover:text-gala-ink"
          >
            <History class="h-3.5 w-3.5" />
            <span>转票记录</span>
          </RouterLink>
          <button
            type="button"
            class="inline-flex min-h-[40px] items-center gap-1 rounded-lg px-2.5 text-xs font-medium text-gala-inkMuted transition hover:bg-gala-paperWarm hover:text-gala-crimson"
            @click="handleLogout"
          >
            <LogOut class="h-3.5 w-3.5" />
            <span>退出</span>
          </button>
        </div>
      </header>

      <main class="flex-1 px-4 py-5 safe-bottom">
        <slot />
      </main>
    </div>
  </div>
</template>
