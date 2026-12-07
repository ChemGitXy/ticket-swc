import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useAdminAuthStore } from '@/stores/adminAuth'

import StudentLoginView from '@/views/StudentLoginView.vue'
import MyTicketsView from '@/views/MyTicketsView.vue'
import TicketDetailView from '@/views/TicketDetailView.vue'
import TransferCreateView from '@/views/TransferCreateView.vue'
import InviteAcceptView from '@/views/InviteAcceptView.vue'
import TransferHistoryView from '@/views/TransferHistoryView.vue'
import CheckinView from '@/views/CheckinView.vue'

import AdminLoginView from '@/views/admin/AdminLoginView.vue'
import AdminLayout from '@/views/admin/AdminLayout.vue'
import AdminDashboardView from '@/views/admin/AdminDashboardView.vue'
import AdminEventConfigView from '@/views/admin/AdminEventConfigView.vue'
import AdminTicketDesignView from '@/views/admin/AdminTicketDesignView.vue'
import AdminImportsView from '@/views/admin/AdminImportsView.vue'
import AdminMailView from '@/views/admin/AdminMailView.vue'
import AdminTicketsView from '@/views/admin/AdminTicketsView.vue'
import AdminCheckinView from '@/views/admin/AdminCheckinView.vue'
import AdminUsersView from '@/views/admin/AdminUsersView.vue'
import AdminTransfersView from '@/views/admin/AdminTransfersView.vue'
import AdminAuditView from '@/views/admin/AdminAuditView.vue'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior() {
    return { top: 0 }
  },
  routes: [
    {
      path: '/',
      redirect: '/tickets',
    },
    {
      path: '/login',
      name: 'student-login',
      component: StudentLoginView,
      meta: { guestUserOnly: true },
    },
    {
      path: '/tickets',
      name: 'my-tickets',
      component: MyTicketsView,
      meta: { requiresUser: true },
    },
    {
      path: '/tickets/:id',
      name: 'ticket-detail',
      component: TicketDetailView,
      meta: { requiresUser: true },
    },
    {
      path: '/tickets/:id/transfer',
      name: 'ticket-transfer',
      component: TransferCreateView,
      meta: { requiresUser: true },
    },
    {
      path: '/transfers',
      name: 'transfer-history',
      component: TransferHistoryView,
      meta: { requiresUser: true },
    },
    {
      path: '/invite',
      name: 'invite-accept',
      component: InviteAcceptView,
    },
    {
      path: '/checkin',
      name: 'online-checkin',
      component: CheckinView,
    },
    {
      path: '/admin/login',
      name: 'admin-login',
      component: AdminLoginView,
      meta: { guestAdminOnly: true },
    },
    {
      path: '/admin',
      component: AdminLayout,
      meta: { requiresAdmin: true },
      children: [
        {
          path: '',
          redirect: '/admin/dashboard',
        },
        {
          path: 'dashboard',
          name: 'admin-dashboard',
          component: AdminDashboardView,
        },
        {
          path: 'event',
          name: 'admin-event',
          component: AdminEventConfigView,
        },
        {
          path: 'ticket-design',
          name: 'admin-ticket-design',
          component: AdminTicketDesignView,
        },
        {
          path: 'imports',
          name: 'admin-imports',
          component: AdminImportsView,
        },
        {
          path: 'mail',
          name: 'admin-mail',
          component: AdminMailView,
        },
        {
          path: 'tickets',
          name: 'admin-tickets',
          component: AdminTicketsView,
        },
        {
          path: 'checkin',
          name: 'admin-checkin',
          component: AdminCheckinView,
        },
        {
          path: 'users',
          name: 'admin-users',
          component: AdminUsersView,
        },
        {
          path: 'transfers',
          name: 'admin-transfers',
          component: AdminTransfersView,
        },
        {
          path: 'audit',
          name: 'admin-audit',
          component: AdminAuditView,
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/tickets',
    },
  ],
})

router.beforeEach(async (to) => {
  if (to.meta.requiresAdmin || to.meta.guestAdminOnly) {
    const adminStore = useAdminAuthStore()
    if (!adminStore.initialized) {
      await adminStore.fetchMe()
    }
    if (to.meta.requiresAdmin && !adminStore.isAuthenticated) {
      return { path: '/admin/login' }
    }
    if (to.meta.guestAdminOnly && adminStore.isAuthenticated) {
      return { path: '/admin/dashboard' }
    }
    return true
  }

  if (to.meta.requiresUser || to.meta.guestUserOnly) {
    const authStore = useAuthStore()
    if (!authStore.initialized) {
      await authStore.fetchMe()
    }
    if (to.meta.requiresUser && !authStore.isAuthenticated) {
      return { path: '/login', query: { redirect: to.fullPath } }
    }
    if (to.meta.guestUserOnly && authStore.isAuthenticated) {
      return { path: '/tickets' }
    }
  }
  return true
})

export default router
