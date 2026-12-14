import { createRouter, createWebHistory } from 'vue-router'
import { ApiError } from './api'
import { useAuth } from './stores/auth'
import Layout from './components/Layout.vue'
import AuthView from './views/AuthView.vue'
import Dashboard from './views/Dashboard.vue'
import SubmissionView from './views/SubmissionView.vue'
import AccountsView from './views/AccountsView.vue'
import EmailView from './views/EmailView.vue'
import SettingsView from './views/SettingsView.vue'

export const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/setup', name: 'setup', component: AuthView, props: { setup: true } },
    { path: '/login', name: 'login', component: AuthView, props: { setup: false } },
    {
      path: '/', component: Layout, children: [
        { path: '', name: 'dashboard', component: Dashboard },
        { path: 'submissions/:id(\\d+)', name: 'submission', component: SubmissionView, props: true },
        { path: 'accounts', name: 'accounts', component: AccountsView },
        { path: 'email', name: 'email', component: EmailView },
        { path: 'settings', name: 'settings', component: SettingsView },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuth()
  if (auth.initialized === null) {
    try {
      await auth.setupStatus()
    } catch {
      return to.name === 'login' ? true : { name: 'login' }
    }
  }
  if (!auth.initialized) return to.name === 'setup' ? true : { name: 'setup' }
  if (auth.token) {
    try {
      await auth.restore()
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) auth.clear()
      else return to.name === 'login' ? true : { name: 'login' }
    }
  }
  if (!auth.token) return to.name === 'login' ? true : { name: 'login' }
  if (to.name === 'setup' || to.name === 'login') return { name: 'dashboard' }
  return true
})
