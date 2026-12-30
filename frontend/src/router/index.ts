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
      path: '/reservations/:id',
      name: 'reservation-detail',
      component: () => import('../views/student/ReservationDetailView.vue'),
      meta: { requiresAuth: true, roles: ['STUDENT'] },
    },
    {
      path: '/pending',
      name: 'pending',
      component: () => import('../views/Pending.vue'),
      meta: { requiresAuth: true, roles: ['ADMIN'] },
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
