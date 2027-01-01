import { createApp } from 'vue'
import App from './App.vue'
import { setUnauthorizedHandler } from './api/client'
import { router } from './router'
import { handleUnauthorized } from './stores/auth'
import './styles/tokens.css'
import './styles/base.css'
import './styles/components.css'
import './styles/admin.css'
import './styles/statistics.css'

setUnauthorizedHandler(() => {
  const expired = handleUnauthorized()
  const current = router.currentRoute.value
  if (current.name === 'login') return
  const query: Record<string, string> = {}
  if (current.fullPath && current.fullPath !== '/' && !current.fullPath.startsWith('/login')) {
    query.redirect = current.fullPath
  }
  if (expired) query.reason = 'expired'
  router.replace({ name: 'login', query }).catch(() => {})
})

const app = createApp(App)
app.use(router)
app.mount('#app')
