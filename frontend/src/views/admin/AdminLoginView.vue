<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { HttpApiError } from '@/api/client'
import { useAdminAuthStore } from '@/stores/adminAuth'
import { useToastStore } from '@/stores/toast'
import { ShieldCheck } from 'lucide-vue-next'

const router = useRouter()
const adminStore = useAdminAuthStore()
const toast = useToastStore()

const username = ref('')
const password = ref('')
const errorMsg = ref('')

async function handleSubmit() {
  errorMsg.value = ''
  if (!username.value.trim() || !password.value) {
    errorMsg.value = '请输入管理员账号与密码'
    return
  }
  try {
    await adminStore.login({
      username: username.value.trim(),
      password: password.value,
    })
    toast.success('管理员登录成功')
    router.replace('/admin/dashboard')
  } catch (err) {
    errorMsg.value = err instanceof HttpApiError ? err.message : '管理员登录失败'
  }
}
</script>

<template>
  <div class="flex min-h-dvh items-center justify-center bg-gala-paper px-4 py-12">
    <div class="w-full max-w-md rounded-2xl border border-gala-border bg-[#FFFDF9] p-8 shadow-ticket">
      <div class="flex items-center gap-2.5">
        <div class="flex h-10 w-10 items-center justify-center rounded-xl bg-gala-crimson text-white">
          <ShieldCheck class="h-5 w-5" />
        </div>
        <div>
          <p class="text-xs font-medium text-gala-inkMuted">东北大学软件学院 2027 元旦晚会</p>
          <h1 class="text-lg font-bold text-gala-ink">电子票务管理后台</h1>
        </div>
      </div>

      <div
        v-if="errorMsg"
        role="alert"
        class="mt-5 rounded-lg border border-red-200 bg-[#FFF5F4] px-3.5 py-2.5 text-xs text-red-800"
      >
        {{ errorMsg }}
      </div>

      <form class="mt-5 space-y-4" novalidate @submit.prevent="handleSubmit">
        <div>
          <label for="admin-user" class="block text-xs font-medium text-gala-ink">
            唯一管理员账号
          </label>
          <input
            id="admin-user"
            v-model="username"
            type="text"
            autocomplete="username"
            placeholder="admin"
            class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 text-sm focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
          />
        </div>

        <div>
          <label for="admin-pass" class="block text-xs font-medium text-gala-ink">
            管理员密码
          </label>
          <input
            id="admin-pass"
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入管理员密码"
            class="mt-1.5 block min-h-[44px] w-full rounded-lg border border-gala-border bg-white px-3.5 text-sm focus:border-gala-crimson focus:outline-none focus:ring-2 focus:ring-gala-crimson/15"
          />
        </div>

        <button
          type="submit"
          :disabled="adminStore.loading"
          class="flex min-h-[46px] w-full items-center justify-center rounded-lg bg-gala-crimson px-4 text-sm font-semibold text-white transition hover:bg-gala-crimsonDark disabled:opacity-60"
        >
          {{ adminStore.loading ? '正在验证…' : '进入管理后台' }}
        </button>
      </form>
    </div>
  </div>
</template>
