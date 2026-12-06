<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiRequest, HttpApiError } from '@/api/client'
import { useToastStore } from '@/stores/toast'
import { formatShanghaiDateTime } from '@/utils/format'
import { KeyRound, Search } from 'lucide-vue-next'

interface AdminUserItem {
  id: string
  name: string
  student_id: string
  email: string
  credential_version: number
  status: string
  valid_ticket_count: number
  created_at: string
}

const toast = useToastStore()
const loading = ref(true)
const page = ref(1)
const pageSize = 20
const keyword = ref('')
const items = ref<AdminUserItem[]>([])
const total = ref(0)

const resetTarget = ref<AdminUserItem | null>(null)
const resetReason = ref('')
const resetEmail = ref('')
const resetConfirm = ref(false)
const resetting = ref(false)

async function loadUsers() {
  loading.value = true
  try {
    const res = await apiRequest<{
      items: AdminUserItem[]
      total: number
    }>('/admin/users', {
      scope: 'admin',
      params: {
        page: page.value,
        page_size: pageSize,
        keyword: keyword.value.trim() || undefined,
      },
    })
    items.value = res.items
    total.value = res.total
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '加载学生列表失败')
  } finally {
    loading.value = false
  }
}

function openResetModal(user: AdminUserItem) {
  resetTarget.value = user
  resetReason.value = ''
  resetEmail.value = user.email
  resetConfirm.value = false
}

async function handleResetSubmit() {
  if (!resetTarget.value) return
  if (resetReason.value.trim().length < 2 || !resetConfirm.value) {
    toast.error('请填写身份核实说明并勾选确认框')
    return
  }
  resetting.value = true
  try {
    await apiRequest(`/admin/users/${resetTarget.value.id}/reset-credential`, {
      method: 'POST',
      scope: 'admin',
      body: {
        reason: resetReason.value.trim(),
        confirm: true,
        email: resetEmail.value.trim() || undefined,
      },
    })
    toast.success(`已重置 ${resetTarget.value.name} 的登录凭证并加入发信队列，旧会话已作废`)
    resetTarget.value = null
    await loadUsers()
  } catch (err) {
    toast.error(err instanceof HttpApiError ? err.message : '重置凭证失败')
  } finally {
    resetting.value = false
  }
}

function applySearch() {
  page.value = 1
  loadUsers()
}

onMounted(loadUsers)
</script>

<template>
  <div class="space-y-6">
    <div>
      <h2 class="text-2xl font-bold tracking-tight text-gala-ink">学生账号管理与凭证重置</h2>
      <p class="mt-1 text-sm text-gala-inkMuted">
        系统不保存明文登录凭证。若学生遗失凭证或原邮箱填写错误退信，请在核实学生证后在此修正邮箱并重置发放。
      </p>
    </div>

    <section class="rounded-xl border border-gala-border bg-[#FFFDF9] p-5 shadow-panel space-y-4">
      <form class="flex flex-wrap items-center gap-3" @submit.prevent="applySearch">
        <div class="relative flex-1 min-w-[240px]">
          <input
            v-model="keyword"
            type="text"
            placeholder="按学生姓名、学号或邮箱搜索"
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
              <th class="px-3 py-2.5">姓名</th>
              <th class="px-3 py-2.5">学号</th>
              <th class="px-3 py-2.5">登记邮箱</th>
              <th class="px-3 py-2.5">当前有效持票</th>
              <th class="px-3 py-2.5">凭证版本</th>
              <th class="px-3 py-2.5">建号时间</th>
              <th class="px-3 py-2.5">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gala-border/50">
            <tr v-if="!loading && items.length === 0">
              <td colspan="7" class="py-8 text-center text-gala-inkMuted">暂无匹配学生账号</td>
            </tr>
            <tr v-for="u in items" :key="u.id">
              <td class="px-3 py-2.5 font-semibold">{{ u.name }}</td>
              <td class="px-3 py-2.5 font-mono">{{ u.student_id }}</td>
              <td class="px-3 py-2.5 font-mono">{{ u.email }}</td>
              <td class="px-3 py-2.5 font-mono font-semibold text-gala-crimson">
                {{ u.valid_ticket_count }} 张
              </td>
              <td class="px-3 py-2.5 font-mono">v{{ u.credential_version }}</td>
              <td class="px-3 py-2.5 font-mono text-gala-inkMuted">
                {{ formatShanghaiDateTime(u.created_at) }}
              </td>
              <td class="px-3 py-2.5">
                <button
                  type="button"
                  class="inline-flex items-center gap-1 font-semibold text-gala-crimson hover:underline"
                  @click="openResetModal(u)"
                >
                  <KeyRound class="h-3.5 w-3.5" />
                  <span>核实后重置凭证</span>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="total > pageSize" class="flex items-center justify-between pt-2 text-xs">
        <span class="text-gala-inkMuted">共 {{ total }} 名学生，当前第 {{ page }} 页</span>
        <div class="flex gap-2">
          <button
            type="button"
            :disabled="page <= 1"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page--; loadUsers()"
          >
            上一页
          </button>
          <button
            type="button"
            :disabled="page * pageSize >= total"
            class="rounded border border-gala-border px-3 py-1.5 disabled:opacity-40"
            @click="page++; loadUsers()"
          >
            下一页
          </button>
        </div>
      </div>
    </section>

    <!-- 重置学生凭证弹窗 -->
    <div
      v-if="resetTarget"
      class="fixed inset-0 z-40 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div class="w-full max-w-md rounded-2xl border border-gala-border bg-[#FFFDF9] p-6 shadow-ticket space-y-4">
        <h3 class="text-lg font-bold text-gala-ink">
          重置 {{ resetTarget.name }}（{{ resetTarget.student_id }}）登录凭证
        </h3>
        <p class="text-xs leading-relaxed text-gala-inkMuted">
          重置后旧登录凭证与已登录会话立即失效，系统将生成全新凭证并发送至下方邮箱。所持票据归属与票号不受影响。
        </p>

        <div>
          <label class="block text-xs font-medium text-gala-ink">接收新凭证邮箱（如有拼写错误可在此修正）</label>
          <input
            v-model="resetEmail"
            type="email"
            class="mt-1.5 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 font-mono text-xs"
          />
        </div>

        <div>
          <label class="block text-xs font-medium text-gala-ink">身份核实情况与重置原因（必填）</label>
          <input
            v-model="resetReason"
            type="text"
            placeholder="例如：已核对本人学生证与教务学籍信息"
            class="mt-1.5 block min-h-[40px] w-full rounded-lg border border-gala-border bg-white px-3 text-xs"
          />
        </div>

        <label class="flex items-start gap-2 text-xs text-gala-ink">
          <input v-model="resetConfirm" type="checkbox" class="mt-0.5 h-4 w-4 rounded text-gala-crimson" />
          <span>我已人工核实该同学真实身份与收件邮箱，确认作废旧凭证并发送新凭证。</span>
        </label>

        <div class="flex justify-end gap-3 pt-2">
          <button
            type="button"
            class="min-h-[40px] rounded-lg border border-gala-border px-4 text-xs font-semibold"
            @click="resetTarget = null"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="resetting"
            class="min-h-[40px] rounded-lg bg-gala-crimson px-5 text-xs font-semibold text-white disabled:opacity-60"
            @click="handleResetSubmit"
          >
            {{ resetting ? '正在重置并入队发信…' : '确认重置并重发邮件' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
