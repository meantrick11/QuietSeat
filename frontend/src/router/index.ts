import { createRouter, createWebHistory } from 'vue-router'
import { bootstrapAuth } from '../stores/auth'
import { roleHome } from '../lib/sessionGuard'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/home' },
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/Login.vue'),
      meta: { public: true },
    },
    {
      path: '/home',
      name: 'home',
      component: () => import('../views/student/Home.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    {
      path: '/explore',
      name: 'explore',
      component: () => import('../views/student/Explore.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    {
      path: '/rooms/:id',
      name: 'room',
      component: () => import('../views/student/SeatMapView.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    {
      path: '/reservations',
      name: 'reservations',
      component: () => import('../views/student/ReservationsView.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    {
      path: '/statistics',
      name: 'statistics',
      component: () => import('../views/student/StudyStatistics.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    {
      path: '/reservations/:id',
      name: 'reservation-detail',
      component: () => import('../views/student/ReservationDetailView.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    { path: '/pending', redirect: '/admin' },
    {
      path: '/admin',
      component: () => import('../layouts/AdminLayout.vue'),
      meta: { requiresAuth: true, roles: ['ADMIN'] },
      children: [
        { path: '', name: 'admin-workbench', component: () => import('../views/admin/AdminWorkbench.vue') },
        { path: 'rooms', name: 'admin-rooms', component: () => import('../views/admin/AdminRooms.vue') },
        { path: 'rooms/:id', name: 'admin-room-detail', component: () => import('../views/admin/AdminRoomDetail.vue') },
        { path: 'reservations', name: 'admin-reservations', component: () => import('../views/admin/AdminReservations.vue') },
        { path: 'statistics', name: 'admin-statistics', component: () => import('../views/admin/AdminStatistics.vue') },
        { path: 'users', name: 'admin-users', component: () => import('../views/admin/AdminUsers.vue') },
        { path: 'violations', name: 'admin-violations', component: () => import('../views/admin/AdminViolations.vue') },
        { path: 'audit-logs', name: 'admin-audit-logs', component: () => import('../views/admin/AdminAuditLogs.vue') },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/home' },
  ],
  scrollBehavior(_to, _from, savedPosition) {
    return savedPosition ?? { top: 0 }
  },
})

router.beforeEach(async (to) => {
  const state = await bootstrapAuth()
  if (to.meta.public) {
    if (state.status === 'authenticated' && state.user) return roleHome(state.user.role)
    return true
  }
  if (!to.meta.requiresAuth) return true
  if (state.status !== 'authenticated' || !state.user) {
    const query: Record<string, string> = {}
    if (to.fullPath && to.fullPath !== '/' && !to.fullPath.startsWith('/login')) {
      query.redirect = to.fullPath
    }
    return { name: 'login', query }
  }
  const roles = to.meta.roles as string[] | undefined
  if (roles && !roles.includes(state.user.role)) return roleHome(state.user.role)
  return true
})

export { router }
