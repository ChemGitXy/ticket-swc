<script setup lang="ts">
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useAdminAuthStore } from '@/stores/adminAuth'
import { useToastStore } from '@/stores/toast'
import { triggerBrowserDownload } from '@/utils/format'
import {
  LayoutDashboard,
  Settings2,
  Palette,
  FileSpreadsheet,
  Mail,
  Users,
  Ticket,
  ArrowLeftRight,
  ScrollText,
  ClipboardCheck,
  LogOut,
  Download,
} from 'lucide-vue-next'

const route = useRoute()
const router = useRouter()
const adminStore = useAdminAuthStore()
const toast = useToastStore()

const navItems = [
  { to: '/admin/dashboard', label: '运行概览', icon: LayoutDashboard },
  { to: '/admin/event', label: '晚会基础配置', icon: Settings2 },
  { to: '/admin/ticket-design', label: '票面视觉设计', icon: Palette },
  { to: '/admin/imports', label: '名单导入与分票', icon: FileSpreadsheet },
  { to: '/admin/mail', label: '凭证邮件分发', icon: Mail },
  { to: '/admin/tickets', label: '票据与名单导出', icon: Ticket },
  { to: '/admin/checkin', label: '检票名单管理', icon: ClipboardCheck },
  { to: '/admin/users', label: '学生与凭证重置', icon: Users },
  { to: '/admin/transfers', label: '转票记录查询', icon: ArrowLeftRight },
  { to: '/admin/audit', label: '安全审计日志', icon: ScrollText },
]

async function handleLogout() {
  await adminStore.logout()
  toast.info('已退出管理员后台')
  router.push('/admin/login')
}

function triggerExport() {
  triggerBrowserDownload('/api/v1/admin/export/tickets')
}
</script>

<template>
  <div class="min-h-dvh bg-[#F6F1E9] text-gala-ink lg:flex">
    <!-- 左侧固定导航栏 -->
    <aside class="border-b border-gala-border bg-[#261714] text-[#FAF4EB] lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-r lg:border-stone-800">
      <div class="flex items-center justify-between px-5 py-4 lg:block lg:py-6">
        <div>
          <span class="inline-block rounded bg-gala-crimson px-2 py-0.5 text-[11px] font-semibold text-white">
            吉羊献瑞 · 码绘华章
          </span>
          <h1 class="mt-1.5 text-base font-bold tracking-tight text-white">
            晚会电子票务管理端
          </h1>
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-lg border border-stone-700 px-2.5 py-1.5 text-xs text-stone-300 hover:text-white lg:hidden"
          @click="handleLogout"
        >
          <LogOut class="h-3.5 w-3.5" />
          <span>退出</span>
        </button>
      </div>

      <nav class="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-1 lg:flex-col lg:space-y-1 lg:px-3 lg:py-2">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="flex shrink-0 items-center gap-2.5 rounded-lg px-3 py-2.5 text-xs font-medium transition lg:text-sm"
          :class="
            route.path.startsWith(item.to)
              ? 'bg-gala-crimson text-white font-semibold'
              : 'text-stone-300 hover:bg-white/10 hover:text-white'
          "
        >
          <component :is="item.icon" class="h-4 w-4 shrink-0" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div class="hidden border-t border-stone-800 p-4 lg:block space-y-2.5">
        <button
          type="button"
          class="flex min-h-[38px] w-full items-center justify-center gap-1.5 rounded-lg bg-gala-amber/20 px-3 text-xs font-semibold text-[#F6E6C2] transition hover:bg-gala-amber/30"
          @click="triggerExport"
        >
          <Download class="h-3.5 w-3.5" />
          <span>导出有效持票名单</span>
        </button>
        <div class="flex items-center justify-between pt-1 text-xs text-stone-400">
          <span>管理员：{{ adminStore.admin?.username }}</span>
          <button
            type="button"
            class="inline-flex items-center gap-1 text-stone-300 hover:text-white"
            @click="handleLogout"
          >
            <LogOut class="h-3.5 w-3.5" />
            <span>退出</span>
          </button>
        </div>
      </div>
    </aside>

    <!-- 主内容区 -->
    <main class="flex-1 overflow-x-hidden p-4 sm:p-6 lg:p-8">
      <div class="mx-auto max-w-6xl">
        <RouterView />
      </div>
    </main>
  </div>
</template>
