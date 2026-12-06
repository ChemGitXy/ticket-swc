import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { configureApiAuthHooks } from './api/client'
import { useAuthStore } from './stores/auth'
import { useAdminAuthStore } from './stores/adminAuth'
import './styles/main.css'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(router)

const authStore = useAuthStore(pinia)
const adminStore = useAdminAuthStore(pinia)

configureApiAuthHooks({
  getUserCsrf: () => authStore.csrfToken,
  getAdminCsrf: () => adminStore.csrfToken,
  onUnauthorized: (scope) => {
    if (scope === 'admin') {
      adminStore.clearSession()
      if (router.currentRoute.value.path !== '/admin/login') {
        router.push('/admin/login')
      }
    } else {
      authStore.clearSession()
      const curPath = router.currentRoute.value.path
      if (curPath !== '/login' && curPath !== '/invite') {
        router.push('/login')
      }
    }
  },
})

app.mount('#app')
