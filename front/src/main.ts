import { i18n } from './i18n'
import { useLocale } from './stores/locale'
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { onUnauthorized } from './api'
import { router } from './router'
import { useAuth } from './stores/auth'
import { useTheme } from './stores/theme'
import './style.css'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
app.use(i18n)
useLocale(pinia)
useTheme(pinia)
onUnauthorized(() => {
  useAuth(pinia).clear()
  if (router.currentRoute.value.name !== 'login') void router.replace('/login')
})
app.use(router)
app.mount('#app')
