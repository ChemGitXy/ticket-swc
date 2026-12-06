import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { apiRequest } from '@/api/client'
import type { AdminSessionInfo } from '@/types/api'

export const useAdminAuthStore = defineStore('adminAuth', () => {
  const admin = ref<AdminSessionInfo | null>(null)
  const initialized = ref(false)
  const loading = ref(false)

  const isAuthenticated = computed(() => Boolean(admin.value))
  const csrfToken = computed(() => admin.value?.csrf_token ?? null)

  async function fetchMe(): Promise<AdminSessionInfo | null> {
    try {
      const data = await apiRequest<AdminSessionInfo>('/admin/auth/me', {
        scope: 'admin',
        skipAutoRedirectOn401: true,
      })
      admin.value = data
      initialized.value = true
      return data
    } catch {
      admin.value = null
      initialized.value = true
      return null
    }
  }

  async function login(payload: {
    username: string
    password: string
  }): Promise<AdminSessionInfo> {
    loading.value = true
    try {
      const data = await apiRequest<AdminSessionInfo>('/admin/auth/login', {
        method: 'POST',
        body: payload,
        scope: 'public',
        skipAutoRedirectOn401: true,
      })
      admin.value = data
      initialized.value = true
      return data
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {
    try {
      await apiRequest('/admin/auth/logout', {
        method: 'POST',
        scope: 'admin',
        skipAutoRedirectOn401: true,
      })
    } catch {
      // 忽略过期会话
    } finally {
      admin.value = null
    }
  }

  function clearSession() {
    admin.value = null
  }

  return {
    admin,
    initialized,
    loading,
    isAuthenticated,
    csrfToken,
    fetchMe,
    login,
    logout,
    clearSession,
  }
})
