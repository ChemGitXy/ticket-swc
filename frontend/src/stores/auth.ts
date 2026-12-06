import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { apiRequest } from '@/api/client'
import type { UserSessionInfo } from '@/types/api'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<UserSessionInfo | null>(null)
  const initialized = ref(false)
  const loading = ref(false)

  const isAuthenticated = computed(() => Boolean(user.value))
  const csrfToken = computed(() => user.value?.csrf_token ?? null)

  async function fetchMe(): Promise<UserSessionInfo | null> {
    try {
      const data = await apiRequest<UserSessionInfo>('/auth/me', {
        scope: 'user',
        skipAutoRedirectOn401: true,
      })
      user.value = data
      initialized.value = true
      return data
    } catch {
      user.value = null
      initialized.value = true
      return null
    }
  }

  async function login(payload: {
    name: string
    student_id: string
    credential: string
  }): Promise<UserSessionInfo> {
    loading.value = true
    try {
      const data = await apiRequest<UserSessionInfo>('/auth/login', {
        method: 'POST',
        body: payload,
        scope: 'public',
        skipAutoRedirectOn401: true,
      })
      user.value = data
      initialized.value = true
      return data
    } finally {
      loading.value = false
    }
  }

  function applySession(session: UserSessionInfo) {
    user.value = session
    initialized.value = true
  }

  async function logout(): Promise<void> {
    try {
      await apiRequest('/auth/logout', {
        method: 'POST',
        scope: 'user',
        skipAutoRedirectOn401: true,
      })
    } catch {
      // 忽略已过期会话错误
    } finally {
      user.value = null
    }
  }

  function clearSession() {
    user.value = null
  }

  return {
    user,
    initialized,
    loading,
    isAuthenticated,
    csrfToken,
    fetchMe,
    login,
    applySession,
    logout,
    clearSession,
  }
})
